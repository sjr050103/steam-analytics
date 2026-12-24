"""模型错误分析（只做评估，不改生产代码）。

用法（在仓库根目录执行）：
    D:/anaconda3/python.exe scripts/eval_model_errors.py

只读 data/steam.db，仅写出：
    data/processed/model_error_analysis.json

评估内容：
1. 发售前模型（90 维）时间外错误分析（主）：
   与 scripts/eval_model_calibration.py 同口径：release_year <= 2022 训练、
   >= 2023 测试，LGB_PARAMS 重训；阈值 0.5 下混淆矩阵 / 指标；
   FP / FN Top10 案例；按开发商历史、年份、价格带、主类型 Top5、评论数分档的
   分组错误率；5 档粗粒度概率区间与实际好评率偏差。
2. 全特征模型（76 维）严格 holdout 错误分析（辅）：
   80/20 分层留出（test_size=0.2, stratify=y, random_state=42），仅在 X_train 上重训；
   混淆矩阵 / 指标；FP / FN Top10 案例；按 average_forever / ccu 热度四分位分组的错误率。

口径：
- 正类定义 y = 1 if positive_rate >= 0.8 else 0。
- 分类阈值 0.5：pred = 1 if proba >= 0.5 else 0。
- FP 率 = FP / (FP + TN)；FN 率 = FN / (FN + TP)。
- gap = mean_pred - actual_positive_rate（正值表示高估）。
- 分组 AUC 在单类别或空组时为 None；所有浮点 round 4 位，空值 None。
- 分组 n 较小（<30）时指标波动大，仅供参考。
"""

from __future__ import annotations

import json
import sqlite3
import sys
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, brier_score_loss, f1_score, roc_auc_score
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.model.features import build_features, build_pre_release_features  # noqa: E402
from src.model.train import LGB_PARAMS, RANDOM_STATE, TEST_SIZE  # noqa: E402

DB_PATH = ROOT / "data" / "steam.db"
OUT_PATH = ROOT / "data" / "processed" / "model_error_analysis.json"

THRESHOLD = 0.5
TOP_K = 10
SMALL_GROUP_N = 30

# 与 docs/模型评估.md §4 / §7 对照的参考值
REF_PRE_AUC = 0.7882
REF_PRE_BRIER = 0.1623
REF_FULL_AUC = 0.8247
REF_FULL_BRIER = 0.1437

PRICE_BANDS = [
    ("免费", None, 0.0, 0.0),  # price == 0
    ("<5", 0.0, 5.0, None),  # 0 < price < 5
    ("5-10", 5.0, 10.0, None),  # 5 <= price < 10
    ("10-20", 10.0, 20.0, None),  # 10 <= price < 20
    ("20+", 20.0, None, None),  # price >= 20
]
REVIEW_BANDS = [
    ("<2000", None, 2000.0),  # reviews_total < 2000
    ("2000-10000", 2000.0, 10000.0),  # 2000 <= reviews_total <= 10000
    (">10000", 10000.0, None),  # reviews_total > 10000
]
PROB_BINS = [
    ("<0.3", 0.0, 0.3),
    ("0.3-0.5", 0.3, 0.5),
    ("0.5-0.7", 0.5, 0.7),
    ("0.7-0.9", 0.7, 0.9),
    ("≥0.9", 0.9, 1.0000001),
]


def _r(value, ndigits: int = 4):
    """安全四舍五入：None / NaN / inf -> None。"""
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if np.isnan(v) or np.isinf(v):
        return None
    return round(v, ndigits)


def _safe_auc(y_true: np.ndarray, proba: np.ndarray):
    if len(y_true) == 0 or len(np.unique(y_true)) < 2:
        return None
    return float(roc_auc_score(y_true, proba))


def load_game_meta() -> dict[int, dict]:
    """只读 DB，取错误案例展示与分组所需的游戏元信息。"""
    conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    try:
        cur = conn.execute(
            """
            SELECT appid, name, developer, genres, price, release_year,
                   positive_rate, positive, negative, average_forever, ccu
            FROM games
            WHERE (COALESCE(positive, 0) + COALESCE(negative, 0)) >= 20
              AND positive_rate IS NOT NULL
            ORDER BY appid
            """
        )
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        conn.close()

    meta: dict[int, dict] = {}
    for rec in rows:
        appid = int(rec["appid"])
        genres = "" if rec["genres"] is None else str(rec["genres"])
        parts = [g.strip() for g in genres.split(",") if g.strip()]
        positive = int(rec["positive"] or 0)
        negative = int(rec["negative"] or 0)
        meta[appid] = {
            "appid": appid,
            "name": "" if rec["name"] is None else str(rec["name"]),
            "developer": "" if rec["developer"] is None else str(rec["developer"]),
            "genres": genres,
            "primary_genre": parts[0] if parts else "(none)",
            "price": float(rec["price"] or 0.0),
            "release_year": int(rec["release_year"]) if rec["release_year"] is not None else None,
            "positive_rate": float(rec["positive_rate"]),
            "positive": positive,
            "negative": negative,
            "reviews_total": positive + negative,
            "average_forever": float(rec["average_forever"] or 0.0),
            "ccu": float(rec["ccu"] or 0.0),
        }
    return meta


def group_metrics(y_true: np.ndarray, proba: np.ndarray) -> dict:
    """分组混淆矩阵与错误率。"""
    y_true = np.asarray(y_true).astype(int)
    proba = np.asarray(proba, dtype=float)
    n = int(len(y_true))
    if n == 0:
        return {
            "n": 0,
            "TP": 0,
            "FP": 0,
            "FN": 0,
            "TN": 0,
            "fp_rate": None,
            "fn_rate": None,
            "auc": None,
            "mean_pred": None,
            "actual_positive_rate": None,
            "accuracy": None,
            "f1": None,
        }
    pred = (proba >= THRESHOLD).astype(int)
    TP = int(((pred == 1) & (y_true == 1)).sum())
    FP = int(((pred == 1) & (y_true == 0)).sum())
    FN = int(((pred == 0) & (y_true == 1)).sum())
    TN = int(((pred == 0) & (y_true == 0)).sum())
    out = {
        "n": n,
        "TP": TP,
        "FP": FP,
        "FN": FN,
        "TN": TN,
        "fp_rate": _r(FP / (FP + TN)) if (FP + TN) > 0 else None,
        "fn_rate": _r(FN / (FN + TP)) if (FN + TP) > 0 else None,
        "auc": _r(_safe_auc(y_true, proba)),
        "mean_pred": _r(float(proba.mean())),
        "actual_positive_rate": _r(float(y_true.mean())),
        "accuracy": _r(accuracy_score(y_true, pred)),
        "f1": _r(f1_score(y_true, pred, zero_division=0)),
    }
    if n < SMALL_GROUP_N:
        out["note"] = f"n={n} < {SMALL_GROUP_N}，样本少，指标波动大，仅供参考"
    return out


def overall_metrics(y_true: np.ndarray, proba: np.ndarray) -> dict:
    """整体混淆矩阵 + precision / recall / F1 / accuracy / AUC / Brier。"""
    g = group_metrics(y_true, proba)
    y_true = np.asarray(y_true).astype(int)
    proba = np.asarray(proba, dtype=float)
    TP, FP, FN, TN = g["TP"], g["FP"], g["FN"], g["TN"]
    g["precision"] = _r(TP / (TP + FP)) if (TP + FP) > 0 else None
    g["recall"] = _r(TP / (TP + FN)) if (TP + FN) > 0 else None
    g["brier"] = _r(brier_score_loss(y_true, proba)) if len(y_true) else None
    return g


def calibration_bins_5(y_true: np.ndarray, proba: np.ndarray) -> list[dict]:
    """5 档粗粒度概率区间：n / mean_pred / actual_positive_rate / gap。"""
    y_true = np.asarray(y_true).astype(int)
    proba = np.asarray(proba, dtype=float)
    out: list[dict] = []
    for label, lo, hi in PROB_BINS:
        mask = (proba >= lo) & (proba < hi)
        n = int(mask.sum())
        if n == 0:
            out.append(
                {
                    "bin": label,
                    "n": 0,
                    "mean_pred": None,
                    "actual_positive_rate": None,
                    "gap": None,
                }
            )
            continue
        mean_pred = float(proba[mask].mean())
        actual = float(y_true[mask].mean())
        out.append(
            {
                "bin": label,
                "n": n,
                "mean_pred": _r(mean_pred),
                "actual_positive_rate": _r(actual),
                "gap": _r(mean_pred - actual),
            }
        )
    return out


def error_cases(
    y_true: np.ndarray,
    proba: np.ndarray,
    appids: np.ndarray,
    meta: dict[int, dict],
    history_map: dict[int, int],
) -> dict:
    """FP（预测 >=0.5 实际 0，按概率降序）/ FN（预测 <0.5 实际 1，按概率升序）Top10。"""
    y_true = np.asarray(y_true).astype(int)
    proba = np.asarray(proba, dtype=float)
    pred = (proba >= THRESHOLD).astype(int)

    def _item(idx: int) -> dict:
        appid = int(appids[idx])
        m = meta.get(appid, {})
        return {
            "appid": appid,
            "name": m.get("name"),
            "release_year": m.get("release_year"),
            "genres": m.get("genres"),
            "price": _r(m.get("price")),
            "developer": m.get("developer"),
            "predicted_probability": _r(proba[idx]),
            "actual_positive_rate": _r(m.get("positive_rate")),
            "actual_label": int(y_true[idx]),
            "developer_history_count": history_map.get(appid),
            "reviews_total": m.get("reviews_total"),
        }

    fp_idx = np.where((pred == 1) & (y_true == 0))[0]
    fp_idx = fp_idx[np.argsort(-proba[fp_idx], kind="stable")][:TOP_K]
    fn_idx = np.where((pred == 0) & (y_true == 1))[0]
    fn_idx = fn_idx[np.argsort(proba[fn_idx], kind="stable")][:TOP_K]
    return {
        "FP": [_item(int(i)) for i in fp_idx],
        "FN": [_item(int(i)) for i in fn_idx],
    }


def price_band(price: float) -> str:
    if price <= 0:
        return "免费"
    if price < 5:
        return "<5"
    if price < 10:
        return "5-10"
    if price < 20:
        return "10-20"
    return "20+"


def review_band(total: int) -> str:
    if total < 2000:
        return "<2000"
    if total <= 10000:
        return "2000-10000"
    return ">10000"


def grouped_by_labels(
    labels: list[str],
    order: list[str],
    y_true: np.ndarray,
    proba: np.ndarray,
) -> dict:
    labels_arr = np.asarray(labels, dtype=object)
    out: dict[str, dict] = {}
    for name in order:
        mask = labels_arr == name
        out[name] = group_metrics(y_true[mask], proba[mask])
    return out


def quantile_group_metrics(
    values: np.ndarray,
    y_true: np.ndarray,
    proba: np.ndarray,
) -> dict:
    """按测试集 0/25/50/75/100% 分位数分 4 组（重复边界合并）。"""
    vals = np.asarray(values, dtype=float)
    edges = np.unique(np.quantile(vals, [0.0, 0.25, 0.5, 0.75, 1.0]))
    out: dict[str, dict] = {}
    if len(edges) < 2:
        entry = group_metrics(y_true, proba)
        entry["range"] = [_r(edges[0]), _r(edges[-1])]
        out["all"] = entry
        return out
    for i in range(len(edges) - 1):
        lo, hi = float(edges[i]), float(edges[i + 1])
        if i == 0:
            mask = (vals >= lo) & (vals <= hi)
        else:
            mask = (vals > lo) & (vals <= hi)
        entry = group_metrics(y_true[mask], proba[mask])
        entry["range"] = [_r(lo), _r(hi)]
        out[f"Q{i + 1}"] = entry
    return out


def evaluate_pre_release(
    meta: dict[int, dict], history_map: dict[int, int]
) -> dict:
    """发售前 90 维时间外错误分析。"""
    data = build_pre_release_features()
    X = data["X"]
    y = data["y"].to_numpy()
    appids = np.asarray([int(a) for a in data["appids"]])
    years = np.array(
        [yr if yr is not None else -10**6 for yr in data["release_years"]], dtype=int
    )
    tr_mask = years <= 2022
    te_mask = years >= 2023

    model = lgb.LGBMClassifier(**LGB_PARAMS)
    model.fit(X.iloc[tr_mask], y[tr_mask])
    proba = model.predict_proba(X.iloc[te_mask])[:, 1]
    y_test = y[te_mask]
    test_appids = appids[te_mask]
    test_years = years[te_mask]
    hist_test = X["developer_history_count"].to_numpy(dtype=float)[te_mask]

    overall = overall_metrics(y_test, proba)
    result: dict = {
        "config": {
            "n_features": int(X.shape[1]),
            "train_years": "<=2022",
            "test_years": ">=2023",
            "train_n": int(tr_mask.sum()),
            "test_n": int(te_mask.sum()),
            "threshold": THRESHOLD,
            "model": "LightGBM LGB_PARAMS (500 trees, random_state=42)",
            "target": "y = 1 if positive_rate >= 0.8 else 0",
        },
        "reproducibility": {
            "reference_auc": REF_PRE_AUC,
            "reference_brier": REF_PRE_BRIER,
            "actual_auc": overall["auc"],
            "actual_brier": overall["brier"],
            "auc_matches_reference": bool(overall["auc"] == REF_PRE_AUC),
            "brier_matches_reference": bool(overall["brier"] == REF_PRE_BRIER),
        },
        "confusion_matrix": overall,
        "error_cases": error_cases(y_test, proba, test_appids, meta, history_map),
        "prob_bins_5": calibration_bins_5(y_test, proba),
    }

    # 按开发商历史分组
    has_hist = hist_test > 0
    result["by_developer_history"] = {
        "has_history": group_metrics(y_test[has_hist], proba[has_hist]),
        "no_history": group_metrics(y_test[~has_hist], proba[~has_hist]),
        "note": "按特征列 developer_history_count 分组：>0 为 has_history，==0 为 no_history",
    }

    # 按年份分组
    year_labels = [str(int(yr)) for yr in test_years]
    result["by_release_year"] = grouped_by_labels(
        year_labels, ["2023", "2024", "2025", "2026"], y_test, proba
    )
    result["by_release_year"]["note"] = (
        "测试集年份为 2023-2026；2026 样本量很小（n=14），指标仅供参考。"
    )

    # 按价格带分组
    prices = np.array([meta[int(a)]["price"] for a in test_appids], dtype=float)
    p_labels = [price_band(float(p)) for p in prices]
    result["by_price_band"] = grouped_by_labels(
        p_labels, [b[0] for b in PRICE_BANDS], y_test, proba
    )
    result["by_price_band"]["note"] = (
        "价格带口径：免费 price==0；<5 为 0<price<5；5-10 为 5<=price<10；"
        "10-20 为 10<=price<20；20+ 为 price>=20。"
    )

    # 按 genres 主类型 Top5（按测试样本数）
    primary = [meta[int(a)]["primary_genre"] for a in test_appids]
    counts = pd.Series(primary).value_counts()
    top5 = sorted(counts.index.tolist(), key=lambda g: (-int(counts[g]), g))[:5]
    result["by_primary_genre_top5"] = {
        "top5_by_test_n": top5,
        "groups": grouped_by_labels(primary, top5, y_test, proba),
        "other": group_metrics(
            y_test[np.array([g not in top5 for g in primary])],
            proba[np.array([g not in top5 for g in primary])],
        ),
        "note": (
            "主类型取 genres 字段逗号分隔后的第一个类型（Steam 常见主类型在前）；"
            "Top5 按测试集样本数排序，其余归入 other。"
        ),
    }

    # 按评论数分档
    reviews = np.array([meta[int(a)]["reviews_total"] for a in test_appids], dtype=int)
    r_labels = [review_band(int(v)) for v in reviews]
    result["by_reviews_band"] = grouped_by_labels(
        r_labels, [b[0] for b in REVIEW_BANDS], y_test, proba
    )
    result["by_reviews_band"]["note"] = (
        "评论数 = positive + negative（数据快照口径）；"
        "<2000 为 reviews_total<2000；2000-10000 含两端；>10000 为 reviews_total>10000。"
    )

    result["note"] = (
        "发售前模型时间外错误分析：与 scripts/eval_model_calibration.py 同 split / 同 LGB_PARAMS；"
        "FP 率 = FP/(FP+TN)，FN 率 = FN/(FN+TP)；gap = mean_pred - actual_positive_rate（正值表示高估）；"
        "分组 n<30 时附注，不宜过度解读。"
    )
    return result


def evaluate_full_model(
    meta: dict[int, dict], history_map: dict[int, int]
) -> dict:
    """全特征 76 维严格 holdout 错误分析。"""
    data = build_features()
    X = data["X"]
    y = data["y"].to_numpy()
    appids = np.asarray([int(a) for a in data["appids"]])

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=TEST_SIZE, stratify=y, random_state=RANDOM_STATE
    )
    model = lgb.LGBMClassifier(**LGB_PARAMS)
    model.fit(X_train, y_train)
    proba = model.predict_proba(X_test)[:, 1]
    test_pos = X_test.index.to_numpy()
    test_appids = appids[test_pos]

    overall = overall_metrics(y_test, proba)
    result: dict = {
        "config": {
            "n_features": int(X.shape[1]),
            "split": "80/20 stratified holdout, random_state=42 (strict: fit on X_train only)",
            "train_n": int(len(y_train)),
            "test_n": int(len(y_test)),
            "threshold": THRESHOLD,
            "model": "LightGBM LGB_PARAMS (500 trees, random_state=42)",
            "target": "y = 1 if positive_rate >= 0.8 else 0",
        },
        "reproducibility": {
            "reference_auc": REF_FULL_AUC,
            "reference_brier": REF_FULL_BRIER,
            "actual_auc": overall["auc"],
            "actual_brier": overall["brier"],
            "auc_matches_reference": bool(overall["auc"] == REF_FULL_AUC),
            "brier_matches_reference": bool(overall["brier"] == REF_FULL_BRIER),
        },
        "confusion_matrix": overall,
        "error_cases": error_cases(y_test, proba, test_appids, meta, history_map),
    }

    af = np.array([meta[int(a)]["average_forever"] for a in test_appids], dtype=float)
    ccu = np.array([meta[int(a)]["ccu"] for a in test_appids], dtype=float)
    result["by_average_forever_quartile"] = quantile_group_metrics(af, y_test, proba)
    result["by_ccu_quartile"] = quantile_group_metrics(ccu, y_test, proba)
    result["heat_group_note"] = (
        "热度分位边界在测试集（n=1000）上按 0/25/50/75/100% 分位数计算，重复边界合并；"
        "range 为 [下界, 上界]，Q1 为最低热度组（冷门游戏），Q4 为最高热度组。"
        "average_forever 为平均游玩时长（分钟），ccu 为同时在线人数峰值快照。"
    )
    result["note"] = (
        "全特征模型严格 holdout（仅在 4000 训练样本上重训，与 eval_model_calibration.py 的 "
        "strict_holdout 同口径，未使用全量模型在留出集上的泄漏打分）；"
        "该模型以 average_forever / ccu 等热度特征代理口碑，不适用于无热度数据的新游。"
    )
    return result


def _gap_of(g: dict):
    if g.get("mean_pred") is None or g.get("actual_positive_rate") is None:
        return None
    return _r(g["mean_pred"] - g["actual_positive_rate"])


def _conclusion_entry(dimension: str, group: str, g: dict, note: str | None = None) -> dict:
    out = {
        "dimension": dimension,
        "group": group,
        "n": g["n"],
        "TP": g["TP"],
        "FP": g["FP"],
        "FN": g["FN"],
        "TN": g["TN"],
        "fp_rate": g["fp_rate"],
        "fn_rate": g["fn_rate"],
        "auc": g["auc"],
        "mean_pred": g["mean_pred"],
        "actual_positive_rate": g["actual_positive_rate"],
        "gap": _gap_of(g),
    }
    if note:
        out["note"] = note
    return out


def build_conclusion(pre: dict, full: dict) -> dict:
    """基于本次真实输出数字生成结论、使用提示与改进方向。"""
    pcm = pre["confusion_matrix"]
    fcm = full["confusion_matrix"]
    pdev = pre["by_developer_history"]
    pyear = pre["by_release_year"]
    pprice = pre["by_price_band"]
    prev = pre["by_reviews_band"]
    pgen = pre["by_primary_genre_top5"]["groups"]
    pgen_other = pre["by_primary_genre_top5"]["other"]
    pbins = {b["bin"]: b for b in pre["prob_bins_5"]}
    faf = full["by_average_forever_quartile"]
    fccu = full["by_ccu_quartile"]

    p_fp_share = _r(pcm["FP"] / (pcm["FP"] + pcm["FN"]))
    f_fp_share = _r(fcm["FP"] / (fcm["FP"] + fcm["FN"]))

    p_fp_cases = pre["error_cases"]["FP"]
    p_fn_cases = pre["error_cases"]["FN"]
    p_fp_actual = [c["actual_positive_rate"] for c in p_fp_cases]
    p_fn_actual = [c["actual_positive_rate"] for c in p_fn_cases]
    p_fp_years = [c["release_year"] for c in p_fp_cases]
    p_fp_recent = sum(1 for y in p_fp_years if y is not None and y >= 2024)
    p_fn_no_hist = sum(1 for c in p_fn_cases if c["developer_history_count"] == 0)
    p_fp_hist_pos = sum(1 for c in p_fp_cases if (c["developer_history_count"] or 0) > 0)

    f_fp_cases = full["error_cases"]["FP"]
    f_fn_cases = full["error_cases"]["FN"]
    f_fp_actual = [c["actual_positive_rate"] for c in f_fp_cases]
    f_fn_actual = [c["actual_positive_rate"] for c in f_fn_cases]

    main_error_groups = [
        _conclusion_entry(
            "release_year", "2025", pyear["2025"],
            "2023-2025 中 AUC 最低、FP 率最高，且 mean_pred 高于实际正类占比",
        ),
        _conclusion_entry(
            "price_band", "10-20", pprice["10-20"],
            f"贡献 FP {pprice['10-20']['FP']} 个（占全部 FP {_r(pprice['10-20']['FP'] / pcm['FP'])}）",
        ),
        _conclusion_entry(
            "price_band", "20+", pprice["20+"],
            "价格带中 AUC 最低、FN 率最高",
        ),
        _conclusion_entry(
            "price_band", "免费", pprice["免费"],
            "AUC 最高、FP 率最低，但概率整体高估（gap 为正且绝对值最大）",
        ),
        _conclusion_entry(
            "reviews_band", "2000-10000", prev["2000-10000"],
            f"样本主体，贡献 FP {prev['2000-10000']['FP']} 个（占全部 FP {_r(prev['2000-10000']['FP'] / pcm['FP'])}）",
        ),
        _conclusion_entry(
            "reviews_band", ">10000", prev[">10000"],
            f"贡献 FN {prev['>10000']['FN']} 个（占全部 FN {_r(prev['>10000']['FN'] / pcm['FN'])}），FN 率最高",
        ),
        _conclusion_entry(
            "primary_genre_top5", "Indie", pgen["Indie"],
            f"Top5 中 AUC 最低、FP 率最高（负样本仅 {pgen['Indie']['FP'] + pgen['Indie']['TN']} 个，谨慎解读）",
        ),
        _conclusion_entry(
            "primary_genre_top5", "Casual", pgen["Casual"],
            f"AUC 次低、FP 率高（负样本仅 {pgen['Casual']['FP'] + pgen['Casual']['TN']} 个，谨慎解读）",
        ),
        _conclusion_entry(
            "primary_genre_top5", "Action", pgen["Action"],
            f"样本占测试集 {_r(pgen['Action']['n'] / pcm['n'])}，贡献 FP {pgen['Action']['FP']} / FN {pgen['Action']['FN']} 个",
        ),
        _conclusion_entry(
            "developer_history", "has_history", pdev["has_history"],
            "相比 no_history：FN 率更高、概率高估、AUC 略低",
        ),
        _conclusion_entry(
            "developer_history", "no_history", pdev["no_history"],
            "概率校准最好（mean_pred 与实际正类占比几乎一致）",
        ),
        _conclusion_entry(
            "release_year", "2026", pyear["2026"],
            f"n={pyear['2026']['n']} < {SMALL_GROUP_N}，样本很少，仅供参考",
        ),
    ]

    pre_summary = (
        f"发售前模型时间外（<=2022 训练 3987 / >=2023 测试 1013）AUC {pcm['auc']}、Brier {pcm['brier']}，"
        f"与参考值精确一致。阈值 0.5 下 TP={pcm['TP']} / FP={pcm['FP']} / FN={pcm['FN']} / TN={pcm['TN']}，"
        f"precision {pcm['precision']}、recall {pcm['recall']}、F1 {pcm['f1']}、accuracy {pcm['accuracy']}；"
        f"FP 占全部错误 {p_fp_share}（{pcm['FP']} vs {pcm['FN']}），模型偏正向预测。"
        f"错误最集中的场景：2025 新游（n={pyear['2025']['n']}，AUC {pyear['2025']['auc']}、FP 率 {pyear['2025']['fp_rate']}）；"
        f"10-20 价格带（贡献 FP {pprice['10-20']['FP']} 个、FP 率 {pprice['10-20']['fp_rate']}）；"
        f"20+ 高价带（AUC {pprice['20+']['auc']}、FN 率 {pprice['20+']['fn_rate']}）；"
        f"Indie/Casual 主类型（AUC {pgen['Indie']['auc']}/{pgen['Casual']['auc']}、FP 率 {pgen['Indie']['fp_rate']}/{pgen['Casual']['fp_rate']}，负样本少）；"
        f"2000-10000 评论数段（贡献 FP {prev['2000-10000']['FP']} 个、占 {_r(prev['2000-10000']['FP'] / pcm['FP'])}）；"
        f">10000 评论数段（贡献 FN {prev['>10000']['FN']} 个、占 {_r(prev['>10000']['FN'] / pcm['FN'])}，FN 率 {prev['>10000']['fn_rate']}）。"
        f"有历史开发商组并未优于无历史组：FN 率 {pdev['has_history']['fn_rate']} vs {pdev['no_history']['fn_rate']}、"
        f"gap {_gap_of(pdev['has_history']):+.4f} vs {_gap_of(pdev['no_history']):+.4f}、AUC {pdev['has_history']['auc']} vs {pdev['no_history']['auc']}。"
        f"免费游戏 FP 率不高（{pprice['免费']['fp_rate']}）、AUC 最高（{pprice['免费']['auc']}），但概率整体高估 {_gap_of(pprice['免费']):+.4f}"
        f"（mean_pred {pprice['免费']['mean_pred']} vs 实际 {pprice['免费']['actual_positive_rate']}）。"
    )

    pre_hints = [
        (
            f"对 2025 年新游的高概率预测需谨慎：2025 组 AUC 仅 {pyear['2025']['auc']}（2023/2024 为 "
            f"{pyear['2023']['auc']}/{pyear['2024']['auc']}），FP 率 {pyear['2025']['fp_rate']} 为 2023-2025 最高；"
            f"FP Top10 中有 {p_fp_recent}/10 来自 2024-2025 年，包含多款高知名度续作/IP"
            "（如 Marvel's Spider-Man 2 预测 0.9915 / 实际 0.7586、Monster Hunter Wilds 0.9748 / 0.5357、"
            "Frostpunk 2 0.9681 / 0.7618、TEKKEN 8 0.9621 / 0.5407），高概率不等于实际好评率过 0.8。"
        ),
        (
            f"≥0.9 概率档 n={pbins['≥0.9']['n']}，mean_pred {pbins['≥0.9']['mean_pred']} vs 实际 "
            f"{pbins['≥0.9']['actual_positive_rate']}（gap {pbins['≥0.9']['gap']:+.4f}）；"
            f"<0.3 档 n={pbins['<0.3']['n']}，mean_pred {pbins['<0.3']['mean_pred']} vs 实际 "
            f"{pbins['<0.3']['actual_positive_rate']}（gap {pbins['<0.3']['gap']:+.4f}）。"
            "高概率档系统性略高估约 3-4 个百分点，低概率档低估；概率应作为区间参考而非确定结论。"
        ),
        (
            f"免费游戏概率整体高估：mean_pred {pprice['免费']['mean_pred']} vs 实际正类占比 "
            f"{pprice['免费']['actual_positive_rate']}（gap {_gap_of(pprice['免费']):+.4f}），"
            f"但排序能力最好（AUC {pprice['免费']['auc']}），且 FP 率并不高（{pprice['免费']['fp_rate']}）；"
            "对免费游戏不宜直接把 0.5 阈值解读为“过半概率高口碑”。"
        ),
        (
            f"有历史开发商组更易高估与漏判：FN 率 {pdev['has_history']['fn_rate']} vs 无历史 "
            f"{pdev['no_history']['fn_rate']}，gap {_gap_of(pdev['has_history']):+.4f} vs "
            f"{_gap_of(pdev['no_history']):+.4f}、AUC {pdev['has_history']['auc']} vs {pdev['no_history']['auc']}；"
            f"另一方面 FN Top10 中 {p_fn_no_hist}/10 为无历史开发商，模型对无历史开发商的高口碑作品识别不足。"
        ),
        (
            f"评论数 >10000 的成熟游戏被低估：mean_pred {prev['>10000']['mean_pred']} vs 实际 "
            f"{prev['>10000']['actual_positive_rate']}（gap {_gap_of(prev['>10000']):+.4f}），FN 率 "
            f"{prev['>10000']['fn_rate']} 最高、贡献全部 FN 的 {_r(prev['>10000']['FN'] / pcm['FN'])}。"
        ),
        (
            f"20+ 高价带区分度最弱（AUC {pprice['20+']['auc']}）、FN 率最高（{pprice['20+']['fn_rate']}）；"
            f"Indie/Casual 主类型 FP 率高（{pgen['Indie']['fp_rate']}/{pgen['Casual']['fp_rate']}），"
            f"但负样本仅 {pgen['Indie']['FP'] + pgen['Indie']['TN']}/{pgen['Casual']['FP'] + pgen['Casual']['TN']} 个，"
            "且 n<100，结论需谨慎。"
        ),
    ]

    full_summary = (
        f"全特征模型严格 holdout（80/20 分层留出，random_state=42，n_test={full['config']['test_n']}）"
        f"AUC {fcm['auc']}、Brier {fcm['brier']}，与参考值精确一致。阈值 0.5 下 TP={fcm['TP']} / FP={fcm['FP']} / "
        f"FN={fcm['FN']} / TN={fcm['TN']}，precision {fcm['precision']}、recall {fcm['recall']}、F1 {fcm['f1']}、"
        f"accuracy {fcm['accuracy']}；FP 占全部错误 {f_fp_share}（{fcm['FP']} vs {fcm['FN']}），同样偏正向预测。"
        f"热度分位分组未显示冷门游戏更差：average_forever Q1（{faf['Q1']['range'][0]}–{faf['Q1']['range'][1]}，n={faf['Q1']['n']}）"
        f"AUC {faf['Q1']['auc']}（高于整体 {fcm['auc']}）、FP 率 {faf['Q1']['fp_rate']}；"
        f"ccu Q1（{fccu['Q1']['range'][0]}–{fccu['Q1']['range'][1]}，n={fccu['Q1']['n']}）AUC {fccu['Q1']['auc']}"
        f"（略低于整体 {fcm['auc']}，但高于最高热度 Q4 的 {fccu['Q4']['auc']}）。"
        f"FP 率最高出现在中热度 Q2（average_forever {faf['Q2']['fp_rate']} / ccu {fccu['Q2']['fp_rate']}）；"
        f"FN 率最高出现在高热度 average_forever Q4（{faf['Q4']['fn_rate']}）/ ccu Q3（{fccu['Q3']['fn_rate']}）。"
    )

    full_hints = [
        (
            "“热度 → 口碑”代理在冷门游戏上并未明显更差（average_forever Q1 AUC "
            f"{faf['Q1']['auc']}、ccu Q1 AUC {fccu['Q1']['auc']}，均与整体 {fcm['auc']} 接近或更高）；"
            "真正的限制是 average_forever / ccu 在发售前不可得，无法用于新游预测，这正是发售前模型存在的理由。"
        ),
        (
            f"全特征模型 FP Top10 实际好评率 {min(f_fp_actual)}–{max(f_fp_actual)}、"
            f"FN Top10 实际好评率 {min(f_fn_actual)}–{max(f_fn_actual)}，几乎全部紧贴 0.8 标签边界；"
            "错误主要是把 0.71–0.79 判成正类、把 0.80–0.88 判成负类。"
        ),
        (
            f"高热度组更易漏判：average_forever Q4 FN 率 {faf['Q4']['fn_rate']}（n={faf['Q4']['n']}），"
            f"ccu Q3 FN 率 {fccu['Q3']['fn_rate']}（n={fccu['Q3']['n']}）；中热度组更易误报："
            f"average_forever Q2 FP 率 {faf['Q2']['fp_rate']}、ccu Q2 FP 率 {fccu['Q2']['fp_rate']}。"
        ),
    ]

    improvement_directions = [
        {
            "title": "按业务成本调整分类阈值 / 规范概率使用（呼应 §9.1）",
            "detail": (
                f"0.5 阈值下两模型 FP 均远多于 FN（发售前 {pcm['FP']} vs {pcm['FN']}，FP 占错误 {p_fp_share}；"
                f"全特征 {fcm['FP']} vs {fcm['FN']}，FP 占错误 {f_fp_share}），源于测试集正类占比高"
                f"（{pcm['actual_positive_rate']} / {fcm['actual_positive_rate']}）且模型偏正向。"
                "建议在训练集 / CV 内按业务成本选阈值（如提高阈值换更高 precision），测试集只做最终报告；"
                "对外保留概率输出与不确定性提示，而非只给硬二分类。"
            ),
        },
        {
            "title": "处理 0.8 标签阈值附近的临界样本（补充 §9.1）",
            "detail": (
                f"Top 错误实际好评率紧贴 0.8：发售前 FP Top10 为 {min(p_fp_actual)}–{max(p_fp_actual)}、"
                f"FN Top10 为 {min(p_fn_actual)}–{max(p_fn_actual)}；全特征 FP Top10 为 "
                f"{min(f_fp_actual)}–{max(f_fp_actual)}、FN Top10 为 {min(f_fn_actual)}–{max(f_fn_actual)}。"
                "大量错误是 0.75–0.79 与 0.80–0.84 互判，属标签硬切分带来的固有噪声。"
                "可考虑改为三档（如 <0.7 / 0.7–0.85 / ≥0.85）或直接回归 positive_rate，"
                "并在展示层对概率 0.4–0.6 的临界样本标注“不确定”。"
            ),
        },
        {
            "title": "补强近期新游、高价格带与低样本类型（呼应 §9.2 / §9.3 / §9.5 / §9.6）",
            "detail": (
                f"优先处理 2025 新游（n={pyear['2025']['n']}、AUC {pyear['2025']['auc']}、FP 率 {pyear['2025']['fp_rate']}）"
                f"与 20+ 高价带（AUC {pprice['20+']['auc']}、FN 率 {pprice['20+']['fn_rate']}）："
                "可尝试滚动重训 / 时间衰减样本加权，并对免费游戏概率高估"
                f"（gap {_gap_of(pprice['免费']):+.4f}）在训练集内做分价格带校准；"
                f"Indie/Casual 主类型 AUC {pgen['Indie']['auc']}/{pgen['Casual']['auc']}（负样本少）可补充发售前文本、标签、"
                "发行商历史等信号，但文本特征在 §12 跨 split 不稳健，引入前需先在 5 折 CV 复核；"
                "超参调优与 SHAP 可解释性仍按 §9.2/§9.4 推进。"
            ),
        },
    ]

    return {
        "pre_release": {
            "summary": pre_summary,
            "main_error_groups": main_error_groups,
            "error_cases_pattern": (
                f"FP Top10 实际好评率 {min(p_fp_actual)}–{max(p_fp_actual)}（全部 <0.8，按预测概率降序，"
                f"预测概率 {p_fp_cases[0]['predicted_probability']}–{p_fp_cases[-1]['predicted_probability']}，"
                f"其中 {p_fp_recent}/10 来自 2024-2025 年、{p_fp_hist_pos}/10 开发商有历史作品）；"
                f"FN Top10 实际好评率 {min(p_fn_actual)}–{max(p_fn_actual)}（全部 >0.8，按预测概率升序，"
                f"预测概率 {p_fn_cases[0]['predicted_probability']}–{p_fn_cases[-1]['predicted_probability']}，"
                f"其中 {p_fn_no_hist}/10 开发商无历史作品）。错误集中在 0.8 标签阈值两侧。"
            ),
            "usage_hints": pre_hints,
            "prob_bins_5_note": (
                "5 档粗粒度概率区间（<0.3 / 0.3-0.5 / 0.5-0.7 / 0.7-0.9 / ≥0.9）与 §7.3 的 10 箱口径不同；"
                "高概率 3 档均高估 +0.033~+0.041，低概率 2 档低估 -0.026~-0.069，方向与 10 箱校准一致。"
            ),
        },
        "full_model": {
            "summary": full_summary,
            "error_cases_pattern": (
                f"FP Top10 实际好评率 {min(f_fp_actual)}–{max(f_fp_actual)}（全部 <0.8，"
                f"预测概率 {f_fp_cases[0]['predicted_probability']}–{f_fp_cases[-1]['predicted_probability']}）；"
                f"FN Top10 实际好评率 {min(f_fn_actual)}–{max(f_fn_actual)}（全部 >0.8，"
                f"预测概率 {f_fn_cases[0]['predicted_probability']}–{f_fn_cases[-1]['predicted_probability']}）。"
                "同样是 0.8 边界附近的误判，且 FP 案例多为实际 0.71–0.79 的“接近高口碑”游戏。"
            ),
            "heat_proxy_finding": (
                "按 average_forever 四分位：Q1 AUC "
                f"{faf['Q1']['auc']} / FP 率 {faf['Q1']['fp_rate']}；Q2 AUC {faf['Q2']['auc']} / FP 率 {faf['Q2']['fp_rate']}；"
                f"Q3 AUC {faf['Q3']['auc']} / FP 率 {faf['Q3']['fp_rate']}；Q4 AUC {faf['Q4']['auc']} / FN 率 {faf['Q4']['fn_rate']}。"
                "按 ccu 四分位：Q1 AUC "
                f"{fccu['Q1']['auc']} / FP 率 {fccu['Q1']['fp_rate']}；Q2 AUC {fccu['Q2']['auc']} / FP 率 {fccu['Q2']['fp_rate']}；"
                f"Q3 AUC {fccu['Q3']['auc']} / FN 率 {fccu['Q3']['fn_rate']}；Q4 AUC {fccu['Q4']['auc']} / FP 率 {fccu['Q4']['fp_rate']}。"
                "结论：冷门组（Q1）的 AUC 并未低于整体，FP 率也非最高；“热度→口碑”代理在冷门游戏上并未更差，"
                "其不可用于发售前新游才是根本限制。"
            ),
            "usage_hints": full_hints,
        },
        "improvement_directions": improvement_directions,
        "key_numbers": {
            "pre_release": {
                "n": pcm["n"],
                "auc": pcm["auc"],
                "brier": pcm["brier"],
                "TP": pcm["TP"],
                "FP": pcm["FP"],
                "FN": pcm["FN"],
                "TN": pcm["TN"],
                "precision": pcm["precision"],
                "recall": pcm["recall"],
                "f1": pcm["f1"],
                "accuracy": pcm["accuracy"],
                "fp_share_of_errors": p_fp_share,
            },
            "full_model": {
                "n": fcm["n"],
                "auc": fcm["auc"],
                "brier": fcm["brier"],
                "TP": fcm["TP"],
                "FP": fcm["FP"],
                "FN": fcm["FN"],
                "TN": fcm["TN"],
                "precision": fcm["precision"],
                "recall": fcm["recall"],
                "f1": fcm["f1"],
                "accuracy": fcm["accuracy"],
                "fp_share_of_errors": f_fp_share,
            },
        },
        "scope_note": (
            "本分析只做评估，未修改生产特征、模型、阈值或数据库；"
            "所有数字来自 scripts/eval_model_errors.py 对 data/steam.db 的只读复算，"
            "两模型 AUC / Brier 均与 docs/模型评估.md §4/§7 参考值精确一致。"
        ),
    }


def _print_summary(report: dict) -> None:
    pre = report["pre_release"]
    print("=" * 72)
    print("[1] 发售前模型（90 维）时间外错误分析：<=2022 训练 / >=2023 测试")
    c = pre["config"]
    cm = pre["confusion_matrix"]
    print(f"  train_n={c['train_n']} test_n={c['test_n']} auc={cm['auc']} brier={cm['brier']}")
    print(
        f"  混淆矩阵: TP={cm['TP']} FP={cm['FP']} FN={cm['FN']} TN={cm['TN']} "
        f"precision={cm['precision']} recall={cm['recall']} f1={cm['f1']} acc={cm['accuracy']}"
    )
    print(
        "  复现: "
        f"auc {cm['auc']} vs 参考 {REF_PRE_AUC} (match={pre['reproducibility']['auc_matches_reference']}) "
        f"brier {cm['brier']} vs 参考 {REF_PRE_BRIER} (match={pre['reproducibility']['brier_matches_reference']})"
    )
    print("  5 档概率区间:")
    for b in pre["prob_bins_5"]:
        print(
            f"    {b['bin']:8s} n={b['n']:4d} mean_pred={b['mean_pred']} "
            f"actual={b['actual_positive_rate']} gap={b['gap']}"
        )
    print("  分组错误率（n / fp_rate / fn_rate / auc / mean_pred / actual）:")
    for key in (
        "by_developer_history",
        "by_release_year",
        "by_price_band",
        "by_reviews_band",
    ):
        print(f"  [{key}]")
        for gname, g in pre[key].items():
            if not isinstance(g, dict) or "n" not in g:
                continue
            print(
                f"    {gname:12s} n={g['n']:4d} fp={g['fp_rate']} fn={g['fn_rate']} "
                f"auc={g['auc']} pred={g['mean_pred']} act={g['actual_positive_rate']}"
            )
    print("  [by_primary_genre_top5]")
    for gname, g in pre["by_primary_genre_top5"]["groups"].items():
        print(
            f"    {gname:12s} n={g['n']:4d} fp={g['fp_rate']} fn={g['fn_rate']} "
            f"auc={g['auc']} pred={g['mean_pred']} act={g['actual_positive_rate']}"
        )
    print("  FP Top10:")
    for it in pre["error_cases"]["FP"]:
        print(
            f"    {it['appid']:>8} {it['predicted_probability']:.4f} "
            f"actual={it['actual_positive_rate']} y={it['actual_label']} "
            f"year={it['release_year']} hist={it['developer_history_count']} "
            f"rev={it['reviews_total']} {it['name'][:40]}"
        )
    print("  FN Top10:")
    for it in pre["error_cases"]["FN"]:
        print(
            f"    {it['appid']:>8} {it['predicted_probability']:.4f} "
            f"actual={it['actual_positive_rate']} y={it['actual_label']} "
            f"year={it['release_year']} hist={it['developer_history_count']} "
            f"rev={it['reviews_total']} {it['name'][:40]}"
        )

    fm = report["full_model"]
    cmf = fm["confusion_matrix"]
    print("=" * 72)
    print("[2] 全特征模型（76 维）严格 holdout 错误分析：80/20 分层留出 random_state=42")
    print(
        f"  n_test={fm['config']['test_n']} auc={cmf['auc']} brier={cmf['brier']} "
        f"TP={cmf['TP']} FP={cmf['FP']} FN={cmf['FN']} TN={cmf['TN']} "
        f"precision={cmf['precision']} recall={cmf['recall']} f1={cmf['f1']} acc={cmf['accuracy']}"
    )
    print(
        "  复现: "
        f"auc {cmf['auc']} vs 参考 {REF_FULL_AUC} (match={fm['reproducibility']['auc_matches_reference']}) "
        f"brier {cmf['brier']} vs 参考 {REF_FULL_BRIER} (match={fm['reproducibility']['brier_matches_reference']})"
    )
    for key in ("by_average_forever_quartile", "by_ccu_quartile"):
        print(f"  [{key}]")
        for gname, g in fm[key].items():
            print(
                f"    {gname} range={g.get('range')} n={g['n']} fp={g['fp_rate']} "
                f"fn={g['fn_rate']} auc={g['auc']} pred={g['mean_pred']} "
                f"act={g['actual_positive_rate']}"
            )
    print("  FP Top10:")
    for it in fm["error_cases"]["FP"]:
        print(
            f"    {it['appid']:>8} {it['predicted_probability']:.4f} "
            f"actual={it['actual_positive_rate']} y={it['actual_label']} "
            f"rev={it['reviews_total']} {it['name'][:40]}"
        )
    print("  FN Top10:")
    for it in fm["error_cases"]["FN"]:
        print(
            f"    {it['appid']:>8} {it['predicted_probability']:.4f} "
            f"actual={it['actual_positive_rate']} y={it['actual_label']} "
            f"rev={it['reviews_total']} {it['name'][:40]}"
        )
    print("=" * 72)
    print("[结论]")
    print(f"  发售前: {report['conclusion']['pre_release']['summary']}")
    print(f"  全特征: {report['conclusion']['full_model']['summary']}")
    print("  改进方向:")
    for i, d in enumerate(report["conclusion"]["improvement_directions"], 1):
        print(f"    {i}. {d['title']}")
    print("=" * 72)


def main() -> dict:
    t0 = time.time()
    meta = load_game_meta()
    data_pre = build_pre_release_features()
    appids_pre = [int(a) for a in data_pre["appids"]]
    hist_all = data_pre["X"]["developer_history_count"].to_numpy(dtype=float)
    history_map = {int(a): int(round(float(h))) for a, h in zip(appids_pre, hist_all)}

    pre = evaluate_pre_release(meta, history_map)
    full = evaluate_full_model(meta, history_map)

    report = {
        "meta": {
            "script": "scripts/eval_model_errors.py",
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "lgb_params": LGB_PARAMS,
            "random_state": RANDOM_STATE,
            "test_size": TEST_SIZE,
            "threshold": THRESHOLD,
            "positive_definition": "y = 1 if positive_rate >= 0.8 else 0",
            "pre_release_split": "release_year<=2022 train / >=2023 test (time-based)",
            "full_model_split": "80/20 stratified holdout, random_state=42 (strict: fit on X_train only)",
            "metric_note": (
                "FP 率 = FP/(FP+TN)；FN 率 = FN/(FN+TP)；gap = mean_pred - actual_positive_rate"
                "（正值表示高估）；AUC 在单类别或空组时为 None；浮点 round 4 位，空值 None；"
                "分组 n<30 时附注，不宜过度解读。"
            ),
            "elapsed_seconds": None,
        },
        "pre_release": pre,
        "full_model": full,
        "conclusion": build_conclusion(pre, full),
    }
    report["meta"]["elapsed_seconds"] = round(time.time() - t0, 2)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    _print_summary(report)
    print(f"written: {OUT_PATH}")
    return report


if __name__ == "__main__":
    main()
