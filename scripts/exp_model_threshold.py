"""模型分类阈值与误判成本实验（只做实验，不改生产代码 / 模型 / 阈值）。

用法（在仓库根目录执行）：
    D:/anaconda3/python.exe scripts/exp_model_threshold.py

只读 data/steam.db，仅写出：
    data/processed/exp_model_threshold.json

实验内容：
1. 复现两个模型在对应 split 上的概率与真实标签（与 scripts/eval_model_errors.py 同口径）：
   - 发售前模型（90 维）时间外 split：release_year <= 2022 训练 / >= 2023 测试；
   - 全特征模型（76 维）严格 holdout：80/20 分层留出 random_state=42，仅在 X_train 重训。
   确认 AUC / Brier / 阈值 0.5 下混淆矩阵与 data/processed/model_error_analysis.json 一致。
2. 阈值扫描 0.30–0.70（步长 0.05，含 0.50）：Precision / Recall / F1 / Accuracy /
   TP / FP / FN / TN / FP 占错误比例；给出 F1 最优阈值及相对 0.50 的变化。
3. 误判成本分析：cost = c_fp * FP + c_fn * FN，FP:FN 成本比 1:1、1:2、1:3、1:0.5，
   在 0.30–0.70 上以步长 0.01 细扫找最优阈值（并列取更接近 0.50 的阈值）。
   成本比仅为假设情景，不代表真实业务成本。
4. 分组阈值：按价格带与是否 2024–2025 新游分组，各自在 0.30–0.70（步长 0.01）
   找 F1 最优阈值；样本量 n < 30 的组标注“仅供参考”。
"""

from __future__ import annotations

import json
import sqlite3
import sys
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
from sklearn.metrics import accuracy_score, brier_score_loss, f1_score, roc_auc_score
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.model.features import build_features, build_pre_release_features  # noqa: E402
from src.model.train import LGB_PARAMS, RANDOM_STATE, TEST_SIZE  # noqa: E402

DB_PATH = ROOT / "data" / "steam.db"
OUT_PATH = ROOT / "data" / "processed" / "exp_model_threshold.json"
REF_ERROR_PATH = ROOT / "data" / "processed" / "model_error_analysis.json"

BASELINE_THRESHOLD = 0.5
SWEEP_THRESHOLDS = [round(0.30 + 0.05 * i, 2) for i in range(9)]  # 0.30 .. 0.70
FINE_THRESHOLDS = [round(0.30 + 0.01 * i, 2) for i in range(41)]  # 0.30 .. 0.70
SMALL_GROUP_N = 30
PRICE_BANDS = ["免费", "<5", "5-10", "10-20", "20+"]
YEAR_GROUPS = ["2024-2025", "其他年份"]
COST_RATIOS = [
    ("1:1", 1.0, 1.0),
    ("1:2", 1.0, 2.0),
    ("1:3", 1.0, 3.0),
    ("1:0.5", 1.0, 0.5),
]


def _r(value, ndigits: int = 4):
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if np.isnan(v) or np.isinf(v):
        return None
    return round(v, ndigits)


def load_release_year_map() -> dict[int, int | None]:
    """只读 DB 取 appid -> release_year，用于分组分析。"""
    conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT appid, release_year FROM games").fetchall()
    finally:
        conn.close()
    out: dict[int, int | None] = {}
    for appid, yr in rows:
        out[int(appid)] = int(yr) if yr is not None else None
    return out


def load_price_map() -> dict[int, float]:
    """只读 DB 取 appid -> price，与 eval_model_errors.py 同口径（price 空值记 0）。"""
    conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT appid, price FROM games").fetchall()
    finally:
        conn.close()
    return {int(a): float(p or 0.0) for a, p in rows}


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


def confusion_at(y_true: np.ndarray, proba: np.ndarray, threshold: float) -> dict:
    y_true = np.asarray(y_true).astype(int)
    proba = np.asarray(proba, dtype=float)
    pred = (proba >= threshold).astype(int)
    TP = int(((pred == 1) & (y_true == 1)).sum())
    FP = int(((pred == 1) & (y_true == 0)).sum())
    FN = int(((pred == 0) & (y_true == 1)).sum())
    TN = int(((pred == 0) & (y_true == 0)).sum())
    errors = FP + FN
    precision = TP / (TP + FP) if (TP + FP) > 0 else None
    recall = TP / (TP + FN) if (TP + FN) > 0 else None
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision is not None and recall is not None and (precision + recall) > 0
        else 0.0
    )
    return {
        "threshold": round(float(threshold), 4),
        "n": int(len(y_true)),
        "TP": TP,
        "FP": FP,
        "FN": FN,
        "TN": TN,
        "precision": _r(precision),
        "recall": _r(recall),
        "f1": _r(f1),
        "accuracy": _r(accuracy_score(y_true, pred)) if len(y_true) else None,
        "fp_share_of_errors": _r(FP / errors) if errors > 0 else None,
        "cost_1_1": int(FP + FN),
    }


def base_metrics(y_true: np.ndarray, proba: np.ndarray) -> dict:
    auc = None
    if len(y_true) and len(np.unique(y_true)) >= 2:
        auc = float(roc_auc_score(y_true, proba))
    cm = confusion_at(y_true, proba, BASELINE_THRESHOLD)
    return {
        "n": int(len(y_true)),
        "positive_rate": _r(float(np.mean(y_true))) if len(y_true) else None,
        "auc": _r(auc),
        "brier": _r(brier_score_loss(y_true, proba)) if len(y_true) else None,
        "threshold_0_5": cm,
    }


def get_split_probas() -> dict:
    """按与 eval_model_errors.py 相同方式重训两个模型，返回测试集概率 / 标签 / appid。"""
    # 发售前 90 维时间外
    data_pre = build_pre_release_features()
    X_pre = data_pre["X"]
    y_pre = data_pre["y"].to_numpy()
    appids_pre = np.asarray([int(a) for a in data_pre["appids"]])
    years_pre = np.array(
        [yr if yr is not None else -10**6 for yr in data_pre["release_years"]], dtype=int
    )
    tr_mask = years_pre <= 2022
    te_mask = years_pre >= 2023
    model_pre = lgb.LGBMClassifier(**LGB_PARAMS)
    model_pre.fit(X_pre.iloc[tr_mask], y_pre[tr_mask])
    proba_pre = model_pre.predict_proba(X_pre.iloc[te_mask])[:, 1]
    y_pre_test = y_pre[te_mask]
    appids_pre_test = appids_pre[te_mask]

    # 全特征 76 维严格 holdout
    data_full = build_features()
    X_full = data_full["X"]
    y_full = data_full["y"].to_numpy()
    appids_full = np.asarray([int(a) for a in data_full["appids"]])
    X_train, X_test, y_train, y_test = train_test_split(
        X_full, y_full, test_size=TEST_SIZE, stratify=y_full, random_state=RANDOM_STATE
    )
    model_full = lgb.LGBMClassifier(**LGB_PARAMS)
    model_full.fit(X_train, y_train)
    proba_full = model_full.predict_proba(X_test)[:, 1]
    appids_full_test = appids_full[X_test.index.to_numpy()]

    return {
        "pre_release": {
            "proba": proba_pre,
            "y_true": y_pre_test,
            "appids": appids_pre_test,
            "n_features": int(X_pre.shape[1]),
            "train_n": int(tr_mask.sum()),
            "test_n": int(te_mask.sum()),
        },
        "full_model": {
            "proba": proba_full,
            "y_true": y_test,
            "appids": appids_full_test,
            "n_features": int(X_full.shape[1]),
            "train_n": int(len(y_train)),
            "test_n": int(len(y_test)),
        },
    }


def load_reference() -> dict:
    if not REF_ERROR_PATH.is_file():
        return {}
    with open(REF_ERROR_PATH, "r", encoding="utf-8") as f:
        ref = json.load(f)
    out = {}
    for key in ("pre_release", "full_model"):
        cm = ref.get(key, {}).get("confusion_matrix", {})
        out[key] = {
            "auc": cm.get("auc"),
            "brier": cm.get("brier"),
            "TP": cm.get("TP"),
            "FP": cm.get("FP"),
            "FN": cm.get("FN"),
            "TN": cm.get("TN"),
            "precision": cm.get("precision"),
            "recall": cm.get("recall"),
            "f1": cm.get("f1"),
            "accuracy": cm.get("accuracy"),
        }
    return out


def reproduce_check(actual: dict, ref: dict) -> dict:
    keys = ["auc", "brier", "TP", "FP", "FN", "TN", "precision", "recall", "f1", "accuracy"]
    a = actual["threshold_0_5"]
    mismatches = []
    for k in keys:
        av = actual.get(k) if k in ("auc", "brier") else a.get(k)
        rv = ref.get(k) if ref else None
        if rv is not None and av != rv:
            mismatches.append({"metric": k, "actual": av, "reference": rv})
    return {
        "reference_source": "data/processed/model_error_analysis.json",
        "reference": ref or None,
        "actual": {
            "auc": actual.get("auc"),
            "brier": actual.get("brier"),
            **{k: a.get(k) for k in keys[2:]},
        },
        "all_match": bool(ref) and len(mismatches) == 0,
        "mismatches": mismatches,
    }


def sweep(y_true: np.ndarray, proba: np.ndarray, thresholds: list[float]) -> list[dict]:
    return [confusion_at(y_true, proba, t) for t in thresholds]


def best_f1(rows: list[dict]) -> dict:
    """F1 最优阈值；并列时优先更接近 0.5 的阈值，再取更小阈值。"""
    max_f1 = max(r["f1"] for r in rows)
    cands = [r for r in rows if r["f1"] == max_f1]
    best = sorted(cands, key=lambda r: (abs(r["threshold"] - 0.5), r["threshold"]))[0]
    return best


def cost_analysis(y_true: np.ndarray, proba: np.ndarray) -> dict:
    fine = sweep(y_true, proba, FINE_THRESHOLDS)
    out: dict = {
        "formula": "cost = c_fp * FP + c_fn * FN",
        "scan_range": [0.30, 0.70],
        "scan_step": 0.01,
        "tie_break": "并列最优时取更接近 0.50 的阈值（再取更小阈值）",
        "assumption_note": (
            "各成本比为假设情景，仅用于观察阈值随 FP/FN 相对代价变化的敏感性，"
            "不代表真实业务成本；c_fp 为把低口碑游戏判成高口碑的代价，"
            "c_fn 为漏掉真正高口碑游戏的代价。"
        ),
        "ratios": {},
    }
    for label, c_fp, c_fn in COST_RATIOS:
        costs = [c_fp * r["FP"] + c_fn * r["FN"] for r in fine]
        min_cost = min(costs)
        idxs = [i for i, c in enumerate(costs) if c == min_cost]
        best_i = sorted(
            idxs, key=lambda i: (abs(fine[i]["threshold"] - 0.5), fine[i]["threshold"])
        )[0]
        r = fine[best_i]
        base = next(x for x in fine if abs(x["threshold"] - 0.5) < 1e-9)
        base_cost = c_fp * base["FP"] + c_fn * base["FN"]
        out["ratios"][label] = {
            "c_fp": c_fp,
            "c_fn": c_fn,
            "best_threshold": r["threshold"],
            "min_cost": int(round(min_cost)),
            "cost_at_0_5": int(round(base_cost)),
            "cost_reduction_vs_0_5": _r((base_cost - min_cost) / base_cost) if base_cost > 0 else None,
            "best_threshold_metrics": {
                "TP": r["TP"],
                "FP": r["FP"],
                "FN": r["FN"],
                "TN": r["TN"],
                "precision": r["precision"],
                "recall": r["recall"],
                "f1": r["f1"],
                "accuracy": r["accuracy"],
                "fp_share_of_errors": r["fp_share_of_errors"],
            },
            "cost_curve": [
                {"threshold": fr["threshold"], "cost": int(round(c))}
                for fr, c in zip(fine, costs)
            ],
        }
    return out


def group_thresholds(
    y_true: np.ndarray,
    proba: np.ndarray,
    labels: list[str],
    order: list[str],
) -> dict:
    arr = np.asarray(labels, dtype=object)
    out: dict = {}
    for name in order:
        mask = arr == name
        n = int(mask.sum())
        entry: dict = {"n": n}
        if n == 0:
            entry.update(
                {
                    "positive_rate": None,
                    "best_f1_threshold": None,
                    "best_f1": None,
                    "metrics_at_best": None,
                    "metrics_at_0_5": None,
                }
            )
        else:
            yt = y_true[mask]
            pr = proba[mask]
            entry["positive_rate"] = _r(float(yt.mean()))
            rows = sweep(yt, pr, FINE_THRESHOLDS)
            b = best_f1(rows)
            m05 = next(x for x in rows if abs(x["threshold"] - 0.5) < 1e-9)
            entry["best_f1_threshold"] = b["threshold"]
            entry["best_f1"] = b["f1"]
            entry["f1_gain_vs_0_5"] = _r((b["f1"] or 0) - (m05["f1"] or 0))
            entry["metrics_at_best"] = {
                k: b[k]
                for k in (
                    "TP", "FP", "FN", "TN", "precision", "recall",
                    "f1", "accuracy", "fp_share_of_errors",
                )
            }
            entry["metrics_at_0_5"] = {
                k: m05[k]
                for k in (
                    "TP", "FP", "FN", "TN", "precision", "recall",
                    "f1", "accuracy", "fp_share_of_errors",
                )
            }
        if n < SMALL_GROUP_N:
            entry["note"] = f"n={n} < {SMALL_GROUP_N}，样本少，结果仅供参考"
        out[name] = entry
    return out


def _fmt_sweep_table(rows: list[dict]) -> str:
    lines = [
        "| 阈值 | TP | FP | FN | TN | Precision | Recall | F1 | Accuracy | FP 占错误 |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        lines.append(
            f"| {r['threshold']:.2f} | {r['TP']} | {r['FP']} | {r['FN']} | {r['TN']} | "
            f"{r['precision']} | {r['recall']} | {r['f1']} | {r['accuracy']} | {r['fp_share_of_errors']} |"
        )
    return "\n".join(lines)


def build_conclusion(
    pre_meta: dict,
    full_meta: dict,
    pre_sweep: list[dict],
    full_sweep: list[dict],
    pre_cost: dict,
    full_cost: dict,
    pre_groups: dict,
    full_groups: dict,
) -> dict:
    p_best = best_f1(pre_sweep)
    f_best = best_f1(full_sweep)
    p_05 = next(r for r in pre_sweep if r["threshold"] == 0.5)
    f_05 = next(r for r in full_sweep if r["threshold"] == 0.5)

    def _delta(best: dict, base: dict) -> dict:
        return {
            "f1_delta": _r((best["f1"] or 0) - (base["f1"] or 0)),
            "precision_delta": _r((best["precision"] or 0) - (base["precision"] or 0)),
            "recall_delta": _r((best["recall"] or 0) - (base["recall"] or 0)),
            "accuracy_delta": _r((best["accuracy"] or 0) - (base["accuracy"] or 0)),
        }

    p_cost_best = {k: v["best_threshold"] for k, v in pre_cost["ratios"].items()}
    f_cost_best = {k: v["best_threshold"] for k, v in full_cost["ratios"].items()}
    is_05_optimal_pre = p_best["threshold"] == 0.5
    is_05_optimal_full = f_best["threshold"] == 0.5

    def _ratio_summary(cost: dict) -> str:
        return "，".join(
            f"{k}→{v['best_threshold']:.2f}（成本 {v['min_cost']} vs 0.5 时 {v['cost_at_0_5']}）"
            for k, v in cost["ratios"].items()
        )

    return {
        "pre_release": {
            "f1_best_threshold": p_best["threshold"],
            "f1_best": p_best["f1"],
            "f1_at_0_5": p_05["f1"],
            "is_0_5_f1_optimal": is_05_optimal_pre,
            "delta_vs_0_5": _delta(p_best, p_05),
            "cost_optimal_thresholds": p_cost_best,
            "summary": (
                f"发售前模型时间外 split：F1 最优阈值 {p_best['threshold']:.2f}，F1={p_best['f1']}"
                f"（0.50 时 F1={p_05['f1']}，变化 {_delta(p_best, p_05)['f1_delta']:+.4f}；"
                f"Precision {p_05['precision']}→{p_best['precision']}，Recall {p_05['recall']}→{p_best['recall']}）。"
                f"0.50 {'即' if is_05_optimal_pre else '并非'} F1 最优。"
                f"成本比最优阈值：{_ratio_summary(pre_cost)}。"
            ),
        },
        "full_model": {
            "f1_best_threshold": f_best["threshold"],
            "f1_best": f_best["f1"],
            "f1_at_0_5": f_05["f1"],
            "is_0_5_f1_optimal": is_05_optimal_full,
            "delta_vs_0_5": _delta(f_best, f_05),
            "cost_optimal_thresholds": f_cost_best,
            "summary": (
                f"全特征模型 holdout：F1 最优阈值 {f_best['threshold']:.2f}，F1={f_best['f1']}"
                f"（0.50 时 F1={f_05['f1']}，变化 {_delta(f_best, f_05)['f1_delta']:+.4f}；"
                f"Precision {f_05['precision']}→{f_best['precision']}，Recall {f_05['recall']}→{f_best['recall']}）。"
                f"0.50 {'即' if is_05_optimal_full else '并非'} F1 最优。"
                f"成本比最优阈值：{_ratio_summary(full_cost)}。"
            ),
        },
        "group_findings": {
            "pre_release_price": {
                k: {
                    "n": v["n"],
                    "best_f1_threshold": v["best_f1_threshold"],
                    "best_f1": v["best_f1"],
                    "f1_gain_vs_0_5": v["f1_gain_vs_0_5"],
                    **({"note": v["note"]} if "note" in v else {}),
                }
                for k, v in pre_groups["by_price_band"].items()
            },
            "pre_release_year": {
                k: {
                    "n": v["n"],
                    "best_f1_threshold": v["best_f1_threshold"],
                    "best_f1": v["best_f1"],
                    "f1_gain_vs_0_5": v["f1_gain_vs_0_5"],
                    **({"note": v["note"]} if "note" in v else {}),
                }
                for k, v in pre_groups["by_year_group"].items()
            },
            "full_model_price": {
                k: {
                    "n": v["n"],
                    "best_f1_threshold": v["best_f1_threshold"],
                    "best_f1": v["best_f1"],
                    "f1_gain_vs_0_5": v["f1_gain_vs_0_5"],
                    **({"note": v["note"]} if "note" in v else {}),
                }
                for k, v in full_groups["by_price_band"].items()
            },
            "full_model_year": {
                k: {
                    "n": v["n"],
                    "best_f1_threshold": v["best_f1_threshold"],
                    "best_f1": v["best_f1"],
                    "f1_gain_vs_0_5": v["f1_gain_vs_0_5"],
                    **({"note": v["note"]} if "note" in v else {}),
                }
                for k, v in full_groups["by_year_group"].items()
            },
            "note": (
                "分组最优阈值是在测试集上按 F1 直接挑选，存在样本内乐观偏差；"
                "样本 n<30 的组已标注仅供参考，不宜据此单独设阈值。"
            ),
        },
        "production_recommendation": {
            "change_threshold_now": False,
            "reason": (
                "两个 split 的 F1 最优阈值与 0.50 差距很小，且阈值是在测试集上扫描得到、"
                "未经训练集/CV 内独立选择与验证；成本比最优阈值随假设成本比变化较大，"
                "缺乏真实业务成本依据。建议保持生产 API 的 0.5 硬分类阈值不变，"
                "仅在文档中提示“概率可调阈值、可按业务成本在验证集内重新选择”。"
            ),
            "if_changed_impact": (
                "当前 src/model/predict.py 中 predict_positive_rate / predict_pre_release 均固定 "
                "predicted_class = 1 if proba >= 0.5；若未来调整阈值，需在模型 bundle 或配置中"
                "引入可调阈值并同步 label 输出、API 文档、模型评估文档中的 F1/Accuracy/混淆矩阵"
                "（现均按 0.5 口径）。"
            ),
        },
        "scope_note": (
            "本实验只读 data/steam.db，未修改生产特征、模型、阈值、API 或数据库；"
            "所有数字来自 scripts/exp_model_threshold.py 的真实运行输出。"
        ),
    }


def main() -> dict:
    t0 = time.time()
    ref = load_reference()
    year_map = load_release_year_map()
    price_map = load_price_map()

    split_data = get_split_probas()
    pre = split_data["pre_release"]
    full = split_data["full_model"]

    pre_base = base_metrics(pre["y_true"], pre["proba"])
    full_base = base_metrics(full["y_true"], full["proba"])
    pre_check = reproduce_check(pre_base, ref.get("pre_release", {}))
    full_check = reproduce_check(full_base, ref.get("full_model", {}))

    pre_sweep = sweep(pre["y_true"], pre["proba"], SWEEP_THRESHOLDS)
    full_sweep = sweep(full["y_true"], full["proba"], SWEEP_THRESHOLDS)

    pre_cost = cost_analysis(pre["y_true"], pre["proba"])
    full_cost = cost_analysis(full["y_true"], full["proba"])

    pre_prices = [price_band(price_map.get(int(a), 0.0)) for a in pre["appids"]]
    full_prices = [price_band(price_map.get(int(a), 0.0)) for a in full["appids"]]

    def _year_label(a) -> str:
        yr = year_map.get(int(a))
        return "2024-2025" if (yr is not None and 2024 <= yr <= 2025) else "其他年份"

    pre_years = [_year_label(a) for a in pre["appids"]]
    full_years = [_year_label(a) for a in full["appids"]]

    pre_groups = {
        "by_price_band": group_thresholds(pre["y_true"], pre["proba"], pre_prices, PRICE_BANDS),
        "by_year_group": group_thresholds(pre["y_true"], pre["proba"], pre_years, YEAR_GROUPS),
        "note": (
            "价格带口径同 eval_model_errors.py：免费 price==0；<5 为 0<price<5；"
            "5-10 为 5<=price<10；10-20 为 10<=price<20；20+ 为 price>=20。"
            "年份分组按 games.release_year：2024–2025 为“新游”，其余（发售前 split 为 2023/2026，"
            "全特征 split 为其他年份）归入“其他年份”。每组在 0.30–0.70（步长 0.01）上取 F1 最优阈值。"
        ),
    }
    full_groups = {
        "by_price_band": group_thresholds(full["y_true"], full["proba"], full_prices, PRICE_BANDS),
        "by_year_group": group_thresholds(full["y_true"], full["proba"], full_years, YEAR_GROUPS),
        "note": pre_groups["note"],
    }

    conclusion = build_conclusion(
        pre, full, pre_sweep, full_sweep, pre_cost, full_cost, pre_groups, full_groups
    )

    report = {
        "meta": {
            "script": "scripts/exp_model_threshold.py",
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "lgb_params": LGB_PARAMS,
            "random_state": RANDOM_STATE,
            "test_size": TEST_SIZE,
            "baseline_threshold": BASELINE_THRESHOLD,
            "sweep_thresholds": SWEEP_THRESHOLDS,
            "fine_sweep_range": [0.30, 0.70],
            "fine_sweep_step": 0.01,
            "positive_definition": "y = 1 if positive_rate >= 0.8 else 0",
            "pre_release_split": "release_year<=2022 train (3987) / >=2023 test (1013), time-based",
            "full_model_split": "80/20 stratified holdout, random_state=42 (strict: fit on X_train only)",
            "fp_share_definition": "FP / (FP + FN)，即 FP 占全部错误的比例",
            "cost_definition": "cost = c_fp * FP + c_fn * FN（各成本比仅为假设情景）",
            "small_group_n": SMALL_GROUP_N,
            "elapsed_seconds": None,
        },
        "splits": {
            "pre_release": {
                "config": {
                    "n_features": pre["n_features"],
                    "train_years": "<=2022",
                    "test_years": ">=2023",
                    "train_n": pre["train_n"],
                    "test_n": pre["test_n"],
                    "model": "LightGBM LGB_PARAMS (500 trees, random_state=42)",
                },
                "baseline_0_5": pre_base,
                "reproducibility": pre_check,
            },
            "full_model": {
                "config": {
                    "n_features": full["n_features"],
                    "train_n": full["train_n"],
                    "test_n": full["test_n"],
                    "model": "LightGBM LGB_PARAMS (500 trees, random_state=42)",
                },
                "baseline_0_5": full_base,
                "reproducibility": full_check,
            },
        },
        "threshold_sweep": {
            "pre_release": {
                "rows": pre_sweep,
                "best_f1": best_f1(pre_sweep),
                "at_0_5": next(r for r in pre_sweep if r["threshold"] == 0.5),
            },
            "full_model": {
                "rows": full_sweep,
                "best_f1": best_f1(full_sweep),
                "at_0_5": next(r for r in full_sweep if r["threshold"] == 0.5),
            },
        },
        "cost_analysis": {
            "pre_release": pre_cost,
            "full_model": full_cost,
        },
        "group_analysis": {
            "pre_release": pre_groups,
            "full_model": full_groups,
        },
        "conclusion": conclusion,
    }
    report["meta"]["elapsed_seconds"] = round(time.time() - t0, 2)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    # ---- 控制台摘要 ----
    print("=" * 72)
    for name, base, chk, sw, cost in [
        ("发售前 90 维 时间外", pre_base, pre_check, pre_sweep, pre_cost),
        ("全特征 76 维 holdout", full_base, full_check, full_sweep, full_cost),
    ]:
        cm = base["threshold_0_5"]
        print(f"[{name}] n={base['n']} auc={base['auc']} brier={base['brier']}")
        print(
            f"  0.50: TP={cm['TP']} FP={cm['FP']} FN={cm['FN']} TN={cm['TN']} "
            f"P={cm['precision']} R={cm['recall']} F1={cm['f1']} Acc={cm['accuracy']} "
            f"FP占错误={cm['fp_share_of_errors']}"
        )
        print(f"  与 model_error_analysis.json 一致: {chk['all_match']} mismatches={chk['mismatches']}")
        b = best_f1(sw)
        print(f"  F1 最优阈值: {b['threshold']:.2f} F1={b['f1']} (0.50 F1={cm['f1']})")
        print("  成本比最优阈值:")
        for k, v in cost["ratios"].items():
            print(
                f"    FP:FN={k:5s} -> t={v['best_threshold']:.2f} cost={v['min_cost']} "
                f"(0.5 时 {v['cost_at_0_5']}) FP={v['best_threshold_metrics']['FP']} "
                f"FN={v['best_threshold_metrics']['FN']} P={v['best_threshold_metrics']['precision']} "
                f"R={v['best_threshold_metrics']['recall']}"
            )
        print("  分组 F1 最优阈值:")
        for gname, g in (pre_groups if name.startswith("发售前") else full_groups).items():
            if gname == "note":
                continue
            for k, v in g.items():
                print(
                    f"    {gname}/{k}: n={v['n']} t*={v['best_f1_threshold']} "
                    f"F1={v['best_f1']} gain={v['f1_gain_vs_0_5']} "
                    f"{v.get('note', '')}"
                )
    print("=" * 72)
    print(f"elapsed={report['meta']['elapsed_seconds']}s")
    print(f"written: {OUT_PATH}")
    return report


if __name__ == "__main__":
    main()
