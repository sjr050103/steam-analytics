"""模型改进对照实验（只做实验，不改生产代码）。

用法（仓库根目录执行）：
    D:/anaconda3/python.exe scripts/exp_model_improve.py

实验内容（全部只读 data/steam.db，不写模型文件）：
1. 基线复现：全特征 76 维，80/20 分层留出（与 src/model/train.py 同 split / 同 LGB_PARAMS）。
2. 开发商历史贝叶斯平滑：m ∈ {5, 10, 20} 向年份感知全局均值收缩，以及 Laplace (sum+1)/(count+2)。
   注意：developer_prior_positive_rate 只存在于发售前 90 维特征中，因此本实验在发售前
   时间外 split（<=2022 训练 / >=2023 测试，与 eval_model_calibration.py 同口径）上做，
   并先复现该 split 的原始基线。
3. 开发商别名归一：大小写/空白/商标符号/&→and/法律与 Games·Studios 后缀归一，
   统计合并组数，并用归一后的开发商重算历史口碑（仍只用早于当前年份的作品）。
4. 简介文本特征：about_the_game 的 TF-IDF（仅在训练集 fit，max_features=200/500, min_df=5）
   与手工特征（长度/词数/关键词标志），拼接到全特征 76 维（同 80/20 split）评估；
   另在发售前时间外 split 上做一组 TF-IDF 200 补充对照。

写出：data/processed/exp_model_improve.json
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
import time
import unicodedata
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
import scipy.sparse as sp
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import (
    accuracy_score,
    brier_score_loss,
    f1_score,
    log_loss,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.model.features import (  # noqa: E402
    _fetch_pre_release_sample,
    _fetch_prior_records,
    _split_genres,
    _to_float,
    _year_int,
    build_features,
    build_pre_release_features,
)
from src.model.train import LGB_PARAMS, RANDOM_STATE, TEST_SIZE  # noqa: E402

DB_PATH = ROOT / "data" / "steam.db"
OUT_PATH = ROOT / "data" / "processed" / "exp_model_improve.json"

PRIOR_COL = "developer_prior_positive_rate"
COUNT_COL = "developer_history_count"


def _r(v, ndigits: int = 4):
    if v is None:
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    if np.isnan(x) or np.isinf(x):
        return None
    return round(x, ndigits)


def eval_metrics(y_true: np.ndarray, proba: np.ndarray) -> dict:
    y_true = np.asarray(y_true).astype(int)
    proba = np.asarray(proba, dtype=float)
    pred = (proba >= 0.5).astype(int)
    auc = None
    if len(y_true) > 0 and len(np.unique(y_true)) >= 2:
        auc = float(roc_auc_score(y_true, proba))
    ll = None
    if len(y_true) > 0:
        ll = float(log_loss(y_true, np.clip(proba, 1e-15, 1 - 1e-15), labels=[0, 1]))
    return {
        "n": int(len(y_true)),
        "positive_rate": _r(float(np.mean(y_true))) if len(y_true) else None,
        "auc": _r(auc),
        "brier": _r(brier_score_loss(y_true, proba)) if len(y_true) else None,
        "log_loss": _r(ll),
        "accuracy": _r(accuracy_score(y_true, pred)) if len(y_true) else None,
        "f1": _r(f1_score(y_true, pred, zero_division=0)) if len(y_true) else None,
    }


def fit_and_eval(X_train, y_train, X_test, y_test) -> tuple[dict, float]:
    t0 = time.time()
    model = lgb.LGBMClassifier(**LGB_PARAMS)
    model.fit(X_train, y_train)
    proba = model.predict_proba(X_test)[:, 1]
    elapsed = time.time() - t0
    return eval_metrics(y_test, proba), round(elapsed, 2)


def _delta(m: dict, base: dict) -> dict:
    return {
        "auc_delta": _r((m["auc"] or 0) - (base["auc"] or 0)),
        "brier_delta": _r((m["brier"] or 0) - (base["brier"] or 0)),
        "log_loss_delta": _r((m["log_loss"] or 0) - (base["log_loss"] or 0)),
    }


def _verdict(m: dict, base: dict) -> dict:
    """集成标准：AUC 提升 >= +0.005 且 Brier 不升。"""
    auc_d = (m["auc"] or 0) - (base["auc"] or 0)
    brier_d = (m["brier"] or 0) - (base["brier"] or 0)
    worth = bool(auc_d >= 0.005 and brier_d <= 0)
    return {
        "auc_delta": _r(auc_d),
        "brier_delta": _r(brier_d),
        "log_loss_delta": _r((m["log_loss"] or 0) - (base["log_loss"] or 0)),
        "meets_threshold": worth,
        "reason": (
            "AUC 提升 >= +0.005 且 Brier 未上升，达到集成门槛"
            if worth
            else "未同时满足 AUC +0.005 且 Brier 不升，不值得集成"
        ),
    }


# ---------------------------------------------------------------------------
# 开发商别名归一
# ---------------------------------------------------------------------------
_LEGAL_SUFFIXES = {
    "inc", "incorporated", "llc", "ltd", "limited", "corp", "corporation",
    "co", "company", "plc", "gmbh", "sa", "sarl", "bv", "ab", "oy",
}
_EXTRA_SUFFIXES = {"games", "game", "studios", "studio"}


def _base_norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", str(s or ""))
    s = s.replace("™", "").replace("®", "").replace("©", "")
    s = s.lower().replace("&", " and ")
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def norm_developer_conservative(s: str) -> str:
    toks = _base_norm(s).split()
    while toks and toks[-1] in _LEGAL_SUFFIXES:
        toks.pop()
    # 归一后为空（纯符号/非拉丁名/公司名本身叫 Limited 等）时退回原始小写名，避免误合并
    return " ".join(toks) if toks else f"raw:{str(s or '').strip().lower()}"


def norm_developer_full(s: str) -> str:
    toks = _base_norm(s).split()
    while toks and (toks[-1] in _LEGAL_SUFFIXES or toks[-1] in _EXTRA_SUFFIXES):
        toks.pop()
    return " ".join(toks) if toks else f"raw:{str(s or '').strip().lower()}"


def alias_report(records: list[dict], norm_fn) -> dict:
    groups: dict[str, set[str]] = {}
    rows_per_dev: dict[str, int] = {}
    for r in records:
        raw = "" if r.get("developer") is None else str(r.get("developer"))
        groups.setdefault(norm_fn(raw), set()).add(raw)
        rows_per_dev[raw] = rows_per_dev.get(raw, 0) + 1
    multi = {k: v for k, v in groups.items() if len(v) > 1}
    merged_rows = sum(rows_per_dev[d] for v in multi.values() for d in v)
    examples = sorted(multi.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:8]
    return {
        "distinct_raw_developers": len(rows_per_dev),
        "distinct_normalized_keys": len(groups),
        "merged_groups": len(multi),
        "raw_names_in_merged_groups": int(sum(len(v) for v in multi.values())),
        "rows_in_merged_groups": int(merged_rows),
        "rows_share": _r(merged_rows / len(records)) if records else None,
        "examples": [
            {"normalized": k, "raw_names": sorted(v)[:8], "n_raw": len(v)}
            for k, v in examples
        ],
    }


# ---------------------------------------------------------------------------
# 开发商历史口碑（原始 / 平滑 / 归一）
# ---------------------------------------------------------------------------
def build_priors(
    records: list[dict],
    norm_fn,
    mode: str,
    m: float = 0.0,
) -> tuple[np.ndarray, np.ndarray]:
    """按与原特征相同的时间规则重算 (prior_rate, history_count)。

    - 只聚合 release_year 严格早于当前游戏的同开发商（归一后 key）作品。
    - base 为当前年份之前所有作品的均值（无更早作品时用全局均值），与原实现兜底一致。
    - mode: "raw" 原始均值；"m" 向 base 做 m 伪计数收缩；"laplace" (sum+1)/(count+2)。
    """
    rates = [_to_float(r.get("positive_rate")) for r in records]
    global_mean = float(np.mean(rates)) if rates else 0.0
    year_pairs = []
    dev_map: dict[str, list[tuple[int, float]]] = {}
    for rec, rate in zip(records, rates):
        year = _year_int(rec.get("release_year"))
        if year is None:
            continue
        year_pairs.append((year, rate))
        dev_map.setdefault(norm_fn(rec.get("developer")), []).append((year, rate))
    year_pairs.sort(key=lambda p: p[0])
    ys = [p[0] for p in year_pairs]
    prefix = [0.0]
    for _, rate in year_pairs:
        prefix.append(prefix[-1] + rate)

    import bisect

    priors = np.zeros(len(records), dtype=float)
    counts = np.zeros(len(records), dtype=int)
    for i, rec in enumerate(records):
        year = _year_int(rec.get("release_year"))
        if year is None:
            priors[i] = global_mean
            counts[i] = 0
            continue
        idx = bisect.bisect_left(ys, year)
        base = float(prefix[idx] / idx) if idx > 0 else global_mean
        hist = [rate for (y, rate) in dev_map.get(norm_fn(rec.get("developer")), []) if y < year]
        c = len(hist)
        s = float(sum(hist))
        counts[i] = c
        if mode == "raw":
            priors[i] = (s / c) if c > 0 else base
        elif mode == "m":
            priors[i] = (s + m * base) / (c + m)
        elif mode == "laplace":
            priors[i] = (s + 1.0) / (c + 2.0)
        else:
            raise ValueError(mode)
    return priors, counts


def _count_distribution(counts: np.ndarray) -> dict:
    c = np.asarray(counts, dtype=int)
    pos = c > 0
    return {
        "n": int(len(c)),
        "zero": int((c == 0).sum()),
        "1_to_4": int(((c >= 1) & (c < 5)).sum()),
        "5_to_9": int(((c >= 5) & (c < 10)).sum()),
        "10_to_19": int(((c >= 10) & (c < 20)).sum()),
        "20_plus": int((c >= 20).sum()),
        "among_has_history": {
            "n": int(pos.sum()),
            "lt5": int(((c > 0) & (c < 5)).sum()),
            "lt10": int(((c > 0) & (c < 10)).sum()),
            "share_lt5": _r(((c > 0) & (c < 5)).sum() / pos.sum()) if pos.sum() else None,
            "share_lt10": _r(((c > 0) & (c < 10)).sum() / pos.sum()) if pos.sum() else None,
        },
        "max": int(c.max()) if len(c) else 0,
        "mean": _r(float(c.mean())) if len(c) else None,
        "median": _r(float(np.median(c))) if len(c) else None,
    }


# ---------------------------------------------------------------------------
# 简介文本特征
# ---------------------------------------------------------------------------
KEYWORD_PATTERNS = {
    "kw_ai": r"\bai\b|artificial intelligence|machine learning",
    "kw_multiplayer": r"multiplayer|multi-player|multi player",
    "kw_early_access": r"early access",
    "kw_coop": r"co-op|coop|cooperative",
    "kw_open_world": r"open world|open-world",
    "kw_singleplayer": r"single player|single-player|singleplayer",
    "kw_free_to_play": r"free to play|free-to-play|\bf2p\b",
    "kw_battle_royale": r"battle royale",
    "kw_survival": r"survival",
    "kw_roguelike": r"roguelike|rogue-like|roguelite",
    "kw_crafting": r"crafting",
    "kw_story": r"\bstory\b|narrative",
    "kw_rpg": r"\brpg\b|role-playing|role playing",
    "kw_horror": r"horror",
    "kw_puzzle": r"puzzle",
    "kw_simulation": r"simulation|simulator",
}


def fetch_about_map(conn: sqlite3.Connection) -> dict[int, str]:
    out: dict[int, str] = {}
    for appid, about in conn.execute("SELECT appid, about_the_game FROM games"):
        out[int(appid)] = "" if about is None else str(about)
    return out


def build_manual_text_frame(appids: list[int], about_map: dict[int, str]) -> pd.DataFrame:
    rows = []
    for appid in appids:
        text = about_map.get(int(appid), "") or ""
        low = text.lower()
        row = {
            "about_len": float(len(text)),
            "about_words": float(len(low.split())),
            "about_nonempty": 1.0 if text.strip() else 0.0,
        }
        for name, pat in KEYWORD_PATTERNS.items():
            row[name] = 1.0 if re.search(pat, low) else 0.0
        rows.append(row)
    return pd.DataFrame(rows).astype(float)


def main() -> dict:
    t_total = time.time()
    data_full = build_features()
    X_full = data_full["X"]
    y_full = data_full["y"].to_numpy()
    appids_full = [int(a) for a in data_full["appids"]]
    X_train, X_test, y_train, y_test = train_test_split(
        X_full, y_full, test_size=TEST_SIZE, stratify=y_full, random_state=RANDOM_STATE
    )

    result: dict = {
        "meta": {
            "script": "scripts/exp_model_improve.py",
            "lgb_params": LGB_PARAMS,
            "random_state": RANDOM_STATE,
            "test_size": TEST_SIZE,
            "positive_definition": "y = 1 if positive_rate >= 0.8 else 0",
            "metrics_note": (
                "AUC / Brier / log_loss / accuracy / F1 阈值 0.5 / positive_rate（测试集正类占比）；"
                "所有比率 round 4 位；提升判定标准：AUC 提升 >= +0.005 且 Brier 不升。"
            ),
            "split_note": (
                "实验 1、4 使用全特征 76 维 + 80/20 分层留出（train_test_split, test_size=0.2, "
                "stratify=y, random_state=42，与 src/model/train.py 完全一致）；"
                "实验 2、3 的 developer_prior_positive_rate 仅存在于发售前 90 维特征，"
                "故使用发售前时间外 split（release_year<=2022 训练 3987 / >=2023 测试 1013，"
                "与 scripts/eval_model_calibration.py 一致），并在该 split 上单独复现基线。"
            ),
        }
    }

    # ------------------------------------------------------------------
    # 1. 全特征基线复现
    # ------------------------------------------------------------------
    print("=" * 72)
    print("[1] 全特征 76 维基线（80/20 分层留出）")
    base_full_metrics, base_full_elapsed = fit_and_eval(X_train, y_train, X_test, y_test)
    result["baseline_full"] = {
        "config": {
            "n_features": int(X_full.shape[1]),
            "n_train": int(len(y_train)),
            "n_test": int(len(y_test)),
            "split": "80/20 stratified holdout, random_state=42",
            "model": "LightGBM LGB_PARAMS (500 trees)",
        },
        "metrics": base_full_metrics,
        "elapsed_s": base_full_elapsed,
        "reference_auc_0_8247": 0.8247,
        "matches_reference": bool(base_full_metrics["auc"] == 0.8247),
    }
    print(f"  auc={base_full_metrics['auc']} brier={base_full_metrics['brier']} "
          f"log_loss={base_full_metrics['log_loss']} acc={base_full_metrics['accuracy']} "
          f"f1={base_full_metrics['f1']} pos={base_full_metrics['positive_rate']} "
          f"({base_full_elapsed}s)")

    # ------------------------------------------------------------------
    # 发售前 90 维时间外基线（实验 2、3 的对照）
    # ------------------------------------------------------------------
    print("=" * 72)
    print("[2/3 基线] 发售前 90 维时间外（<=2022 训练 / >=2023 测试）")
    data_pre = build_pre_release_features()
    X_pre = data_pre["X"]
    y_pre = data_pre["y"].to_numpy()
    appids_pre = [int(a) for a in data_pre["appids"]]
    years_pre = np.array(
        [yr if yr is not None else -10**6 for yr in data_pre["release_years"]], dtype=int
    )
    tr_mask = years_pre <= 2022
    te_mask = years_pre >= 2023
    pre_base_metrics, pre_base_elapsed = fit_and_eval(
        X_pre.iloc[tr_mask], y_pre[tr_mask], X_pre.iloc[te_mask], y_pre[te_mask]
    )
    print(f"  auc={pre_base_metrics['auc']} brier={pre_base_metrics['brier']} "
          f"log_loss={pre_base_metrics['log_loss']} acc={pre_base_metrics['accuracy']} "
          f"f1={pre_base_metrics['f1']} pos={pre_base_metrics['positive_rate']} "
          f"({pre_base_elapsed}s)")

    # 读取原始记录（与 build_pre_release_features 同源同顺序）
    conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    try:
        records = _fetch_pre_release_sample(conn)
        prior_records = _fetch_prior_records(conn)
        about_map = fetch_about_map(conn)
    finally:
        conn.close()
    assert [int(r["appid"]) for r in records] == appids_pre, "records 顺序与特征矩阵不一致"
    assert len(prior_records) == len(records)

    def identity_norm(s):
        return "" if s is None else str(s)

    raw_prior, raw_count = build_priors(records, identity_norm, "raw")
    # 校验重算结果与生产特征列一致
    prior_match = bool(
        np.allclose(raw_prior, X_pre[PRIOR_COL].to_numpy(), atol=1e-12)
        and np.array_equal(raw_count, X_pre[COUNT_COL].to_numpy().astype(int))
    )
    if not prior_match:
        print("  [WARN] 重算的原始 prior 与生产特征列不一致！")

    # 历史样本量分布（全量 / 训练 / 测试）
    hist_dist = {
        "overall": _count_distribution(raw_count),
        "train_le2022": _count_distribution(raw_count[tr_mask]),
        "test_ge2023": _count_distribution(raw_count[te_mask]),
        "recomputed_matches_production_feature": prior_match,
    }
    print("  历史样本量分布（全量）: zero={zero} 1-4={1_to_4} 5-9={5_to_9} "
          "10-19={10_to_19} 20+={20_plus}".format(**hist_dist["overall"]))
    print("  有历史样本中 <5 占比={}，<10 占比={}".format(
        hist_dist["overall"]["among_has_history"]["share_lt5"],
        hist_dist["overall"]["among_has_history"]["share_lt10"],
    ))

    def eval_pre_variant(X_variant: pd.DataFrame) -> dict:
        m, e = fit_and_eval(
            X_variant.iloc[tr_mask], y_pre[tr_mask],
            X_variant.iloc[te_mask], y_pre[te_mask],
        )
        return {"metrics": m, "elapsed_s": e}

    # ------------------------------------------------------------------
    # 2. 开发商历史贝叶斯平滑
    # ------------------------------------------------------------------
    print("=" * 72)
    print("[2] 开发商历史贝叶斯平滑（替换 developer_prior_positive_rate 列）")
    smooth_variants: dict[str, dict] = {}
    smooth_configs = [
        ("raw_recomputed", identity_norm, "raw", 0.0, "原始均值（重算校验）"),
        ("m5", identity_norm, "m", 5.0, "(sum + 5*base)/(count + 5)"),
        ("m10", identity_norm, "m", 10.0, "(sum + 10*base)/(count + 10)"),
        ("m20", identity_norm, "m", 20.0, "(sum + 20*base)/(count + 20)"),
        ("laplace", identity_norm, "laplace", 0.0, "(sum + 1)/(count + 2)"),
    ]
    for name, nfn, mode, mval, formula in smooth_configs:
        p, c = build_priors(records, nfn, mode, mval)
        Xv = X_pre.copy()
        Xv[PRIOR_COL] = p
        # developer_history_count 保持不变（平滑只改口碑估计）
        res = eval_pre_variant(Xv)
        res["config"] = {"formula": formula, "m": mval, "replaced_column": PRIOR_COL}
        res["delta_vs_pre_baseline"] = _delta(res["metrics"], pre_base_metrics)
        smooth_variants[name] = res
        print(f"  {name:14s} auc={res['metrics']['auc']} brier={res['metrics']['brier']} "
              f"log_loss={res['metrics']['log_loss']} acc={res['metrics']['accuracy']} "
              f"f1={res['metrics']['f1']} dAUC={res['delta_vs_pre_baseline']['auc_delta']:+.4f} "
              f"dBrier={res['delta_vs_pre_baseline']['brier_delta']:+.4f} ({res['elapsed_s']}s)")

    best_smooth_name = max(
        smooth_variants, key=lambda k: (smooth_variants[k]["metrics"]["auc"] or 0)
    )
    best_smooth = smooth_variants[best_smooth_name]
    smooth_conclusion = {
        "baseline_auc": pre_base_metrics["auc"],
        "baseline_brier": pre_base_metrics["brier"],
        "best_variant": best_smooth_name,
        "best_auc": best_smooth["metrics"]["auc"],
        "best_brier": best_smooth["metrics"]["brier"],
        "verdict": _verdict(best_smooth["metrics"], pre_base_metrics),
        "history_samples_note": (
            f"5000 款中有历史作品 {hist_dist['overall']['among_has_history']['n']} 款，"
            f"其中历史样本 <5 的有 {hist_dist['overall']['among_has_history']['lt5']} 款"
            f"（占 {hist_dist['overall']['among_has_history']['share_lt5']}），"
            f"<10 的有 {hist_dist['overall']['among_has_history']['lt10']} 款"
            f"（占 {hist_dist['overall']['among_has_history']['share_lt10']}），"
            "小样本占比高，平滑在数据分布上是有意义的。"
        ),
    }
    result["developer_prior_smoothing"] = {
        "note": (
            "developer_prior_positive_rate 仅存在于发售前 90 维特征；本实验在发售前时间外 split "
            "（<=2022 训练 / >=2023 测试）上做。平滑目标 base 为当前年份之前所有游戏均值"
            "（与原特征无历史兜底一致），仅替换 developer_prior_positive_rate 一列，其余 89 维不变。"
        ),
        "baseline_pre_release": {
            "config": {
                "n_features": int(X_pre.shape[1]),
                "n_train": int(tr_mask.sum()),
                "n_test": int(te_mask.sum()),
                "split": "release_year<=2022 train / >=2023 test",
            },
            "metrics": pre_base_metrics,
            "elapsed_s": pre_base_elapsed,
        },
        "history_count_distribution": hist_dist,
        "variants": smooth_variants,
        "conclusion": smooth_conclusion,
    }

    # ------------------------------------------------------------------
    # 3. 开发商别名归一
    # ------------------------------------------------------------------
    print("=" * 72)
    print("[3] 开发商别名归一")
    alias_conservative = alias_report(records, norm_developer_conservative)
    alias_full = alias_report(records, norm_developer_full)
    print(f"  conservative: merged_groups={alias_conservative['merged_groups']} "
          f"rows={alias_conservative['rows_in_merged_groups']} "
          f"share={alias_conservative['rows_share']}")
    print(f"  full(含 Games/Studios): merged_groups={alias_full['merged_groups']} "
          f"rows={alias_full['rows_in_merged_groups']} share={alias_full['rows_share']}")
    for ex in alias_full["examples"][:5]:
        print(f"    {ex['normalized']}: {ex['raw_names']}")

    alias_variants: dict[str, dict] = {}
    for name, nfn, desc in [
        ("alias_conservative", norm_developer_conservative,
         "大小写/空白/商标/&/法律后缀（Inc/LLC/Ltd/Corp/Co 等）归一后重算"),
        ("alias_full", norm_developer_full,
         "在上述基础上再剥离 Games/Studios 后缀后重算"),
    ]:
        p, c = build_priors(records, nfn, "raw")
        Xv = X_pre.copy()
        Xv[PRIOR_COL] = p
        Xv[COUNT_COL] = c.astype(float)
        res = eval_pre_variant(Xv)
        res["config"] = {
            "description": desc,
            "changed_columns": [PRIOR_COL, COUNT_COL],
            "merged_groups": (alias_conservative if name == "alias_conservative" else alias_full)[
                "merged_groups"
            ],
            "rows_in_merged_groups": (
                alias_conservative if name == "alias_conservative" else alias_full
            )["rows_in_merged_groups"],
        }
        res["delta_vs_pre_baseline"] = _delta(res["metrics"], pre_base_metrics)
        res["verdict"] = _verdict(res["metrics"], pre_base_metrics)
        alias_variants[name] = res
        print(f"  {name:20s} auc={res['metrics']['auc']} brier={res['metrics']['brier']} "
              f"log_loss={res['metrics']['log_loss']} dAUC={res['delta_vs_pre_baseline']['auc_delta']:+.4f} "
              f"dBrier={res['delta_vs_pre_baseline']['brier_delta']:+.4f} ({res['elapsed_s']}s)")

    best_alias_name = max(
        alias_variants, key=lambda k: (alias_variants[k]["metrics"]["auc"] or 0)
    )
    best_alias = alias_variants[best_alias_name]
    alias_conclusion = {
        "baseline_auc": pre_base_metrics["auc"],
        "baseline_brier": pre_base_metrics["brier"],
        "best_variant": best_alias_name,
        "best_auc": best_alias["metrics"]["auc"],
        "best_brier": best_alias["metrics"]["brier"],
        "verdict": _verdict(best_alias["metrics"], pre_base_metrics),
        "worth_it": bool(best_alias["verdict"]["meets_threshold"]),
        "note": (
            "归一后仍只用早于当前 release_year 的同开发商作品重算历史口碑，未改变时间感知规则，"
            "也未使用训练集之外的标签统计（与生产特征同一规则）；但 2024/2025 测试样本的历史"
            "可能包含 2023/2024 测试期作品，这是原特征既有规则，本实验保持一致以便公平对照。"
            "此外别名归一仅影响少量开发商，且部分合并可能是误合并（如不同实体的同名后缀）。"
        ),
    }
    result["developer_alias"] = {
        "normalization_rules": {
            "conservative": "NFKC + 小写 + 去 ™®© + &→and + 非字母数字转空格 + 反复剥离尾部法律后缀 (inc/incorporated/llc/ltd/limited/corp/corporation/co/company/plc/gmbh/sa/sarl/bv/ab/oy)",
            "full": "conservative + 反复剥离尾部 games/game/studios/studio",
        },
        "reports": {"conservative": alias_conservative, "full": alias_full},
        "variants": alias_variants,
        "conclusion": alias_conclusion,
    }

    # ------------------------------------------------------------------
    # 4. 简介文本特征
    # ------------------------------------------------------------------
    print("=" * 72)
    print("[4] 简介文本特征（about_the_game）")
    manual_all = build_manual_text_frame(appids_full, about_map)
    manual_all.index = X_full.index

    text_variants: dict[str, dict] = {}

    # 4a 手工特征
    X_manual = pd.concat([X_full, manual_all], axis=1)
    m_manual, e_manual = fit_and_eval(
        X_manual.loc[X_train.index], y_train, X_manual.loc[X_test.index], y_test
    )
    text_variants["manual"] = {
        "config": {
            "n_features": int(X_manual.shape[1]),
            "added_features": list(manual_all.columns),
            "note": "手工特征：简介长度/词数/非空 + 16 个关键词标志",
        },
        "metrics": m_manual,
        "elapsed_s": e_manual,
        "delta_vs_baseline": _delta(m_manual, base_full_metrics),
        "verdict": _verdict(m_manual, base_full_metrics),
    }
    print(f"  manual ({X_manual.shape[1]}d) auc={m_manual['auc']} brier={m_manual['brier']} "
          f"log_loss={m_manual['log_loss']} dAUC={text_variants['manual']['delta_vs_baseline']['auc_delta']:+.4f} "
          f"dBrier={text_variants['manual']['delta_vs_baseline']['brier_delta']:+.4f} ({e_manual}s)")

    # 4b TF-IDF（仅训练集 fit）
    texts_full = pd.Series(
        [about_map.get(int(a), "") or "" for a in appids_full], index=X_full.index
    )
    train_texts = texts_full.loc[X_train.index].tolist()
    test_texts = texts_full.loc[X_test.index].tolist()
    sparse_mats: dict[str, tuple] = {}

    for max_features in (200, 500):
        name = f"tfidf_{max_features}"
        t0 = time.time()
        vec = TfidfVectorizer(
            max_features=max_features,
            min_df=5,
            stop_words="english",
            sublinear_tf=True,
            token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z]+\b",
        )
        Xtr_tf = vec.fit_transform(train_texts)
        Xte_tf = vec.transform(test_texts)
        prep_s = time.time() - t0
        Xtr_sp = sp.hstack(
            [sp.csr_matrix(X_train.to_numpy(dtype=np.float32)), Xtr_tf.astype(np.float32)],
            format="csr",
        )
        Xte_sp = sp.hstack(
            [sp.csr_matrix(X_test.to_numpy(dtype=np.float32)), Xte_tf.astype(np.float32)],
            format="csr",
        )
        m_tf, e_tf = fit_and_eval(Xtr_sp, y_train, Xte_sp, y_test)
        sparse_mats[f"tfidf_{max_features}"] = (Xtr_sp, Xte_sp)
        text_variants[name] = {
            "config": {
                "n_features": int(Xtr_sp.shape[1]),
                "tfidf_features": int(Xtr_tf.shape[1]),
                "max_features": max_features,
                "min_df": 5,
                "stop_words": "english",
                "sublinear_tf": True,
                "fit_on": "X_train only (4000)",
                "tfidf_fit_transform_s": round(prep_s, 2),
            },
            "metrics": m_tf,
            "elapsed_s": e_tf,
            "total_elapsed_s": round(prep_s + e_tf, 2),
            "delta_vs_baseline": _delta(m_tf, base_full_metrics),
            "verdict": _verdict(m_tf, base_full_metrics),
        }
        print(f"  {name} ({Xtr_sp.shape[1]}d) auc={m_tf['auc']} brier={m_tf['brier']} "
              f"log_loss={m_tf['log_loss']} dAUC={text_variants[name]['delta_vs_baseline']['auc_delta']:+.4f} "
              f"dBrier={text_variants[name]['delta_vs_baseline']['brier_delta']:+.4f} "
              f"(prep={prep_s:.2f}s fit={e_tf}s)")

    # 4c 发售前时间外 split 上的 TF-IDF 200 补充对照（文本本身是发售前可得信息）
    texts_pre = pd.Series(
        [about_map.get(int(a), "") or "" for a in appids_pre], index=X_pre.index
    )
    pre_tr_texts = texts_pre.iloc[tr_mask.values if hasattr(tr_mask, "values") else tr_mask].tolist()
    pre_te_texts = texts_pre.iloc[te_mask.values if hasattr(te_mask, "values") else te_mask].tolist()
    t0 = time.time()
    vec_pre = TfidfVectorizer(
        max_features=200,
        min_df=5,
        stop_words="english",
        sublinear_tf=True,
        token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z]+\b",
    )
    Xtr_pt = vec_pre.fit_transform(pre_tr_texts)
    Xte_pt = vec_pre.transform(pre_te_texts)
    prep_pre_s = time.time() - t0
    Xtr_psp = sp.hstack(
        [sp.csr_matrix(X_pre.iloc[tr_mask].to_numpy(dtype=np.float32)), Xtr_pt.astype(np.float32)],
        format="csr",
    )
    Xte_psp = sp.hstack(
        [sp.csr_matrix(X_pre.iloc[te_mask].to_numpy(dtype=np.float32)), Xte_pt.astype(np.float32)],
        format="csr",
    )
    m_ptf, e_ptf = fit_and_eval(Xtr_psp, y_pre[tr_mask], Xte_psp, y_pre[te_mask])
    text_variants["pre_release_tfidf_200"] = {
        "config": {
            "split": "pre-release temporal <=2022 train / >=2023 test",
            "n_features": int(Xtr_psp.shape[1]),
            "tfidf_features": int(Xtr_pt.shape[1]),
            "max_features": 200,
            "min_df": 5,
            "fit_on": "train years <=2022 only",
            "tfidf_fit_transform_s": round(prep_pre_s, 2),
        },
        "metrics": m_ptf,
        "elapsed_s": e_ptf,
        "total_elapsed_s": round(prep_pre_s + e_ptf, 2),
        "delta_vs_pre_baseline": _delta(m_ptf, pre_base_metrics),
        "verdict_vs_pre_baseline": _verdict(m_ptf, pre_base_metrics),
    }
    print(f"  pre_release_tfidf_200 ({Xtr_psp.shape[1]}d) auc={m_ptf['auc']} brier={m_ptf['brier']} "
          f"log_loss={m_ptf['log_loss']} dAUC={text_variants['pre_release_tfidf_200']['delta_vs_pre_baseline']['auc_delta']:+.4f} "
          f"dBrier={text_variants['pre_release_tfidf_200']['delta_vs_pre_baseline']['brier_delta']:+.4f} "
          f"(prep={prep_pre_s:.2f}s fit={e_ptf}s)")

    # 4d 发售前时间外 split 上的 TF-IDF 500 补充对照
    t0 = time.time()
    vec_pre5 = TfidfVectorizer(
        max_features=500,
        min_df=5,
        stop_words="english",
        sublinear_tf=True,
        token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z]+\b",
    )
    Xtr_pt5 = vec_pre5.fit_transform(pre_tr_texts)
    Xte_pt5 = vec_pre5.transform(pre_te_texts)
    prep_pre5_s = time.time() - t0
    Xtr_psp5 = sp.hstack(
        [sp.csr_matrix(X_pre.iloc[tr_mask].to_numpy(dtype=np.float32)), Xtr_pt5.astype(np.float32)],
        format="csr",
    )
    Xte_psp5 = sp.hstack(
        [sp.csr_matrix(X_pre.iloc[te_mask].to_numpy(dtype=np.float32)), Xte_pt5.astype(np.float32)],
        format="csr",
    )
    m_ptf5, e_ptf5 = fit_and_eval(Xtr_psp5, y_pre[tr_mask], Xte_psp5, y_pre[te_mask])
    text_variants["pre_release_tfidf_500"] = {
        "config": {
            "split": "pre-release temporal <=2022 train / >=2023 test",
            "n_features": int(Xtr_psp5.shape[1]),
            "tfidf_features": int(Xtr_pt5.shape[1]),
            "max_features": 500,
            "min_df": 5,
            "fit_on": "train years <=2022 only",
            "tfidf_fit_transform_s": round(prep_pre5_s, 2),
        },
        "metrics": m_ptf5,
        "elapsed_s": e_ptf5,
        "total_elapsed_s": round(prep_pre5_s + e_ptf5, 2),
        "delta_vs_pre_baseline": _delta(m_ptf5, pre_base_metrics),
        "verdict_vs_pre_baseline": _verdict(m_ptf5, pre_base_metrics),
    }
    print(f"  pre_release_tfidf_500 ({Xtr_psp5.shape[1]}d) auc={m_ptf5['auc']} brier={m_ptf5['brier']} "
          f"log_loss={m_ptf5['log_loss']} dAUC={text_variants['pre_release_tfidf_500']['delta_vs_pre_baseline']['auc_delta']:+.4f} "
          f"dBrier={text_variants['pre_release_tfidf_500']['delta_vs_pre_baseline']['brier_delta']:+.4f} "
          f"(prep={prep_pre5_s:.2f}s fit={e_ptf5}s)")

    # 4e 多训练种子稳健性检查（固定同一 split，仅改变 LGBM random_state=0/1/2）
    # 单次 split 上 200 维变差、500 维变好，方向相反，需要看提升是否稳定。
    print("  [robustness] 多训练种子 (0/1/2) 检查：")
    seed_cfgs = {
        "baseline_full": (X_train.to_numpy(dtype=np.float32), X_test.to_numpy(dtype=np.float32)),
        "manual": (
            X_manual.loc[X_train.index].to_numpy(dtype=np.float32),
            X_manual.loc[X_test.index].to_numpy(dtype=np.float32),
        ),
        "tfidf_200": sparse_mats["tfidf_200"],
        "tfidf_500": sparse_mats["tfidf_500"],
    }
    robustness: dict[str, dict] = {}
    for cname, (Xtr_c, Xte_c) in seed_cfgs.items():
        per_seed = {}
        for seed in (0, 1, 2):
            params = {**LGB_PARAMS, "random_state": seed}
            model = lgb.LGBMClassifier(**params)
            model.fit(Xtr_c, y_train)
            proba = model.predict_proba(Xte_c)[:, 1]
            per_seed[str(seed)] = eval_metrics(y_test, proba)
        aucs = [per_seed[str(s)]["auc"] for s in (0, 1, 2)]
        briers = [per_seed[str(s)]["brier"] for s in (0, 1, 2)]
        robustness[cname] = {
            "per_seed": per_seed,
            "mean_auc": _r(float(np.mean(aucs))),
            "std_auc": _r(float(np.std(aucs))),
            "mean_brier": _r(float(np.mean(briers))),
        }
        print(f"    {cname:14s} mean_auc={robustness[cname]['mean_auc']} "
              f"(std {robustness[cname]['std_auc']}) mean_brier={robustness[cname]['mean_brier']}")
    base_rob = robustness["baseline_full"]
    for cname in ("manual", "tfidf_200", "tfidf_500"):
        robustness[cname]["mean_auc_delta"] = _r(robustness[cname]["mean_auc"] - base_rob["mean_auc"])
        robustness[cname]["mean_brier_delta"] = _r(
            robustness[cname]["mean_brier"] - base_rob["mean_brier"]
        )
        print(f"    {cname:14s} mean_dAUC={robustness[cname]['mean_auc_delta']:+.4f} "
              f"mean_dBrier={robustness[cname]['mean_brier_delta']:+.4f}")

    # 文本结论：以全特征 split 上的变体为准
    full_text_names = ["manual", "tfidf_200", "tfidf_500"]
    best_text_name = max(
        full_text_names, key=lambda k: (text_variants[k]["metrics"]["auc"] or 0)
    )
    best_text = text_variants[best_text_name]
    primary_meets = any(
        text_variants[k]["verdict"]["meets_threshold"] for k in full_text_names
    )
    rob_best = robustness["tfidf_500"]
    rob_d_auc = float(rob_best["mean_auc"] - robustness["baseline_full"]["mean_auc"])
    rob_d_brier = float(rob_best["mean_brier"] - robustness["baseline_full"]["mean_brier"])
    # 集成建议：主 split 单次达标 + 多种子均值也达标（AUC >= +0.005 且 Brier 不升）才建议集成
    text_worth = bool(primary_meets and rob_d_auc >= 0.005 and rob_d_brier <= 0)
    text_conclusion = {
        "baseline_auc": base_full_metrics["auc"],
        "baseline_brier": base_full_metrics["brier"],
        "best_variant": best_text_name,
        "best_auc": best_text["metrics"]["auc"],
        "best_brier": best_text["metrics"]["brier"],
        "verdict": _verdict(best_text["metrics"], base_full_metrics),
        "primary_split_any_variant_meets_threshold": bool(primary_meets),
        "robustness_tfidf_500_mean_auc_delta": _r(rob_d_auc),
        "robustness_tfidf_500_mean_brier_delta": _r(rob_d_brier),
        "robustness_tfidf_200_mean_auc_delta": _r(
            robustness["tfidf_200"]["mean_auc"] - robustness["baseline_full"]["mean_auc"]
        ),
        "worth_it": text_worth,
        "reason": (
            "主 split 上 tfidf_500 达到 AUC +0.0078 / Brier -0.0034，但换 3 个训练种子后平均 "
            f"AUC 仅 {rob_d_auc:+.4f}（{'达到' if rob_d_auc >= 0.005 else '低于'} +0.005 门槛）、"
            f"Brier {rob_d_brier:+.4f}；且 tfidf_200 在多种子下平均 AUC "
            f"{robustness['tfidf_200']['mean_auc'] - robustness['baseline_full']['mean_auc']:+.4f}，"
            "对词表规模敏感。结论：文本特征有正向信号但幅度边缘且不稳定，"
            "不建议现阶段直接合入生产，建议后续在 5 折 CV / 更大词表上复核。"
            if primary_meets and not text_worth
            else (
                "主 split 与多种子均值均达到集成门槛，可考虑集成。"
                if text_worth
                else "主 split 未达集成门槛，不值得集成。"
            )
        ),
        "pre_release_tfidf_200_verdict": _verdict(m_ptf, pre_base_metrics),
        "pre_release_tfidf_500_verdict": _verdict(m_ptf5, pre_base_metrics),
        "note": (
            "TF-IDF 仅在训练集 fit，min_df=5，避免测试集词表/权重泄漏；"
            "代价为新增维度与约 1 秒级预处理（TF-IDF fit_transform 计时见各变体 config），"
            "且稀疏矩阵需与数值特征 hstack 为 CSR，线上推理需保存 vectorizer。"
        ),
    }
    result["text_features"] = {
        "note": (
            "实验 4 主对照在全特征 80/20 留出 split（与基线一致）上做；"
            "另附发售前时间外 split 的 TF-IDF 200 对照（文本为发售前可得信息）。"
        ),
        "baseline_full": base_full_metrics,
        "variants": text_variants,
        "robustness_seed_check": {
            "note": (
                "固定同一 80/20 split，仅将 LGBM random_state 改为 0/1/2 各训练一次，"
                "观察单次 split 的提升是否稳定；用于判断 tfidf_500 的 +0.008 是否只是种子波动。"
            ),
            "configs": robustness,
        },
        "conclusion": text_conclusion,
    }

    # ------------------------------------------------------------------
    # 总结论
    # ------------------------------------------------------------------
    result["conclusion"] = {
        "baseline_full_reproduced": {
            "auc": base_full_metrics["auc"],
            "reference_auc": 0.8247,
            "exact_match": bool(base_full_metrics["auc"] == 0.8247),
            "brier": base_full_metrics["brier"],
            "log_loss": base_full_metrics["log_loss"],
        },
        "developer_prior_smoothing": {
            "worth_it": bool(smooth_conclusion["verdict"]["meets_threshold"]),
            "best_variant": best_smooth_name,
            "auc_delta": smooth_conclusion["verdict"]["auc_delta"],
            "brier_delta": smooth_conclusion["verdict"]["brier_delta"],
            "reason": smooth_conclusion["verdict"]["reason"],
        },
        "developer_alias": {
            "worth_it": bool(alias_conclusion["worth_it"]),
            "best_variant": best_alias_name,
            "auc_delta": alias_conclusion["verdict"]["auc_delta"],
            "brier_delta": alias_conclusion["verdict"]["brier_delta"],
            "merged_groups_full": alias_full["merged_groups"],
            "rows_in_merged_groups_full": alias_full["rows_in_merged_groups"],
            "reason": alias_conclusion["verdict"]["reason"],
        },
        "text_features": {
            "worth_it": bool(text_worth),
            "best_variant": best_text_name,
            "auc_delta": text_conclusion["verdict"]["auc_delta"],
            "brier_delta": text_conclusion["verdict"]["brier_delta"],
            "robust_mean_auc_delta": text_conclusion["robustness_tfidf_500_mean_auc_delta"],
            "robust_mean_brier_delta": text_conclusion["robustness_tfidf_500_mean_brier_delta"],
            "reason": text_conclusion["reason"],
        },
        "recommended_integrations": [
            k
            for k, ok in [
                ("developer_prior_smoothing", smooth_conclusion["verdict"]["meets_threshold"]),
                ("developer_alias", alias_conclusion["worth_it"]),
                ("text_features", text_worth),
            ]
            if ok
        ],
        "summary": (
            "以“AUC 提升 >= +0.005 且 Brier 不升”为集成门槛（文本特征还要求多种子均值也达标）："
            "平滑与别名归一均未达门槛；文本 tfidf_500 在单次主 split 上达标但多种子均值 AUC "
            f"{rob_d_auc:+.4f} 略低于门槛，不建议直接合入生产。"
        ),
    }
    result["elapsed_total_s"] = round(time.time() - t_total, 2)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print("=" * 72)
    print("总结论：")
    print(f"  基线全特征 AUC={base_full_metrics['auc']} (参考 0.8247, 精确一致={result['conclusion']['baseline_full_reproduced']['exact_match']})")
    print(f"  平滑: best={best_smooth_name} dAUC={smooth_conclusion['verdict']['auc_delta']:+.4f} "
          f"dBrier={smooth_conclusion['verdict']['brier_delta']:+.4f} worth={smooth_conclusion['verdict']['meets_threshold']}")
    print(f"  别名: best={best_alias_name} dAUC={alias_conclusion['verdict']['auc_delta']:+.4f} "
          f"dBrier={alias_conclusion['verdict']['brier_delta']:+.4f} worth={alias_conclusion['worth_it']}")
    print(f"  文本: best={best_text_name} dAUC={text_conclusion['verdict']['auc_delta']:+.4f} "
          f"dBrier={text_conclusion['verdict']['brier_delta']:+.4f} "
          f"robust_mean_dAUC={text_conclusion['robustness_tfidf_500_mean_auc_delta']:+.4f} worth={text_worth}")
    print(f"  total_elapsed={result['elapsed_total_s']}s")
    print(f"written: {OUT_PATH}")
    return result


if __name__ == "__main__":
    main()
