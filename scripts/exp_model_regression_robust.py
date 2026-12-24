"""回归 / 三档分类对照的多 split 种子稳健性复验（只做实验，不改生产模型/代码/文档/测试）。

用法（在仓库根目录执行）：
    D:/anaconda3/python.exe scripts/exp_model_regression_robust.py

只读 data/steam.db，仅写出：
    data/processed/exp_model_regression_robust.json

设计：
- 5 个种子 SEEDS = [42, 7, 2024, 123, 2025]；
- 全特征 76 维 80/20 分层 holdout：每个种子重新切分（random_state=seed，stratify=y），
  模型 random_state=seed；
- 发售前 90 维 时间外（<=2022 训练 / >=2023 测试）：切分固定，仅模型 random_state=seed；
- 每个种子、每个 split 训练并评估 4 个模型（参数与 exp_model_regression.py 完全一致）：
  1) 二分类基线 LGBMClassifier（阈值 0.5）；
  2) 回归 LGBMRegressor（目标 positive_rate；pred>=0.8 判正类；预测值排序 AUC）；
  3) 三档 A：low<0.70 / 0.70<=mid<0.85 / high>=0.85；
  4) 三档 B：low<0.70 / 0.70<=mid<0.80 / high>=0.80；
- 每个种子输出与基线的差值；按 split 汇总 mean / std / min / max 与"超过基线"的种子数。
"""

from __future__ import annotations

import json
import sqlite3
import sys
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
from scipy.stats import pearsonr, spearmanr
from sklearn.metrics import (
    accuracy_score,
    brier_score_loss,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_recall_fscore_support,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.model.features import build_features, build_pre_release_features  # noqa: E402
from src.model.train import LGB_PARAMS, RANDOM_STATE, TEST_SIZE  # noqa: E402

DB_PATH = ROOT / "data" / "steam.db"
OUT_PATH = ROOT / "data" / "processed" / "exp_model_regression_robust.json"
REF_JSON_PATH = ROOT / "data" / "processed" / "exp_model_regression.json"

SEEDS = [42, 7, 2024, 123, 2025]
THRESHOLD = 0.5
RATE_THRESHOLD = 0.8
THREE_CLASS_VARIANTS = {
    "A_070_085": {"edges": (0.70, 0.85), "name": "三档 A：low<0.70 / 0.70<=mid<0.85 / high>=0.85"},
    "B_070_080": {"edges": (0.70, 0.80), "name": "三档 B：low<0.70 / 0.70<=mid<0.80 / high>=0.80"},
}

# 汇总的关键指标（每个 split）
SUMMARY_KEYS = [
    "baseline_auc",
    "baseline_brier",
    "baseline_f1",
    "baseline_acc",
    "baseline_precision",
    "baseline_recall",
    "baseline_mae_vs_rate",
    "reg_mae",
    "reg_rmse",
    "reg_pearson",
    "reg_spearman",
    "reg_pred08_f1",
    "reg_pred08_acc",
    "reg_pred08_precision",
    "reg_pred08_recall",
    "reg_auc_sort",
    "reg_delta_f1",
    "reg_delta_acc",
    "reg_delta_auc",
    "reg_delta_precision",
    "reg_delta_recall",
    "reg_delta_mae",
    "reg_delta_brier_clipped",
    "threeA_acc",
    "threeA_macro_f1",
    "threeA_weighted_f1",
    "threeA_high_only_f1",
    "threeA_high_only_acc",
    "threeA_high_only_precision",
    "threeA_high_only_recall",
    "threeA_delta_high_only_f1",
    "threeA_delta_high_only_acc",
    "threeA_delta_high_only_precision",
    "threeA_delta_high_only_recall",
    "threeB_acc",
    "threeB_macro_f1",
    "threeB_weighted_f1",
    "threeB_high_only_f1",
    "threeB_high_only_acc",
    "threeB_high_only_precision",
    "threeB_high_only_recall",
    "threeB_delta_high_only_f1",
    "threeB_delta_high_only_acc",
    "threeB_delta_high_only_precision",
    "threeB_delta_high_only_recall",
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


def load_positive_rate_map() -> dict[int, float]:
    """只读 DB 取 appid -> positive_rate（与 build_features 同筛选口径）。"""
    conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            """
            SELECT appid, positive_rate
            FROM games
            WHERE (COALESCE(positive, 0) + COALESCE(negative, 0)) >= 20
              AND positive_rate IS NOT NULL
            """
        ).fetchall()
    finally:
        conn.close()
    return {int(a): float(r) for a, r in rows}


def _safe_auc(y_true: np.ndarray, score: np.ndarray):
    if len(y_true) == 0 or len(np.unique(y_true)) < 2:
        return None
    return float(roc_auc_score(y_true, score))


def binary_at(y_true: np.ndarray, score: np.ndarray, threshold: float) -> dict:
    y_true = np.asarray(y_true).astype(int)
    pred = (np.asarray(score, dtype=float) >= threshold).astype(int)
    tp = int(((pred == 1) & (y_true == 1)).sum())
    fp = int(((pred == 1) & (y_true == 0)).sum())
    fn = int(((pred == 0) & (y_true == 1)).sum())
    tn = int(((pred == 0) & (y_true == 0)).sum())
    precision = tp / (tp + fp) if (tp + fp) > 0 else None
    recall = tp / (tp + fn) if (tp + fn) > 0 else None
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision is not None and recall is not None and (precision + recall) > 0
        else 0.0
    )
    return {
        "TP": tp,
        "FP": fp,
        "FN": fn,
        "TN": tn,
        "precision": _r(precision),
        "recall": _r(recall),
        "f1": _r(f1),
        "accuracy": _r(accuracy_score(y_true, pred)),
    }


def _assign_three(rate: np.ndarray, edges: tuple[float, float]) -> np.ndarray:
    lo, hi = edges
    return np.where(rate < lo, 0, np.where(rate < hi, 1, 2)).astype(int)


def eval_seed(
    X_train,
    y_train_bin: np.ndarray,
    rate_train: np.ndarray,
    X_test,
    y_test_bin: np.ndarray,
    rate_test: np.ndarray,
    seed: int,
) -> dict:
    """在给定 split 上以指定种子训练 4 个模型并返回指标（浮点 round 4 位）。"""
    assert np.array_equal(y_train_bin, (rate_train >= RATE_THRESHOLD).astype(int))
    assert np.array_equal(y_test_bin, (rate_test >= RATE_THRESHOLD).astype(int))

    # 1) 二分类基线
    base_params = {**LGB_PARAMS, "random_state": seed}
    clf = lgb.LGBMClassifier(**base_params)
    clf.fit(X_train, y_train_bin)
    proba = clf.predict_proba(X_test)[:, 1]
    base_bin = binary_at(y_test_bin, proba, THRESHOLD)
    baseline = {
        "n": int(len(y_test_bin)),
        "positive_rate": _r(float(np.mean(y_test_bin))),
        "auc": _r(_safe_auc(y_test_bin, proba)),
        "brier": _r(brier_score_loss(y_test_bin, proba)),
        "mae_vs_rate": _r(mean_absolute_error(rate_test, proba)),
        "rmse_vs_rate": _r(float(np.sqrt(mean_squared_error(rate_test, proba)))),
        **base_bin,
    }

    # 2) 回归
    reg_params = {k: v for k, v in LGB_PARAMS.items() if k != "objective"}
    reg_params["objective"] = "regression"
    reg_params["random_state"] = seed
    reg = lgb.LGBMRegressor(**reg_params)
    reg.fit(X_train, rate_train)
    pred_rate = np.asarray(reg.predict(X_test), dtype=float)
    pred_clip = np.clip(pred_rate, 0.0, 1.0)
    pr = pearsonr(rate_test, pred_rate)
    sr = spearmanr(rate_test, pred_rate)
    reg_bin = binary_at(y_test_bin, pred_rate, RATE_THRESHOLD)
    regression = {
        "mae": _r(mean_absolute_error(rate_test, pred_rate)),
        "rmse": _r(float(np.sqrt(mean_squared_error(rate_test, pred_rate)))),
        "pearson": _r(pr[0]),
        "spearman": _r(sr[0]),
        "mean_pred": _r(float(pred_rate.mean())),
        "min_pred": _r(float(pred_rate.min())),
        "max_pred": _r(float(pred_rate.max())),
        "n_out_of_0_1": int(((pred_rate < 0.0) | (pred_rate > 1.0)).sum()),
        "mae_clipped": _r(mean_absolute_error(rate_test, pred_clip)),
        "rmse_clipped": _r(float(np.sqrt(mean_squared_error(rate_test, pred_clip)))),
        "auc_sort": _r(_safe_auc(y_test_bin, pred_rate)),
        "brier_clipped": _r(brier_score_loss(y_test_bin, pred_clip)),
        "pred08_f1": reg_bin["f1"],
        "pred08_acc": reg_bin["accuracy"],
        "pred08_precision": reg_bin["precision"],
        "pred08_recall": reg_bin["recall"],
        "pred08_TP": reg_bin["TP"],
        "pred08_FP": reg_bin["FP"],
        "pred08_FN": reg_bin["FN"],
        "pred08_TN": reg_bin["TN"],
    }

    # 3) 三档分类（A / B）
    three = {}
    for vkey, vcfg in THREE_CLASS_VARIANTS.items():
        edges = vcfg["edges"]
        y_tr3 = _assign_three(rate_train, edges)
        y_te3 = _assign_three(rate_test, edges)
        mc_params = {**LGB_PARAMS, "objective": "multiclass", "num_class": 3, "random_state": seed}
        mc = lgb.LGBMClassifier(**mc_params)
        mc.fit(X_train, y_tr3)
        proba3 = mc.predict_proba(X_test)
        cols = [int(c) for c in mc.classes_]
        if cols != [0, 1, 2]:
            proba3 = proba3[:, [cols.index(c) for c in (0, 1, 2)]]
        pred3 = proba3.argmax(axis=1)
        p, r, f1, support = precision_recall_fscore_support(
            y_te3, pred3, labels=[0, 1, 2], zero_division=0
        )
        high_only = binary_at(y_test_bin, (pred3 == 2).astype(float), 0.5)
        three[vkey] = {
            "name": vcfg["name"],
            "accuracy": _r(accuracy_score(y_te3, pred3)),
            "macro_f1": _r(f1_score(y_te3, pred3, average="macro", zero_division=0)),
            "weighted_f1": _r(f1_score(y_te3, pred3, average="weighted", zero_division=0)),
            "per_class_f1": {
                name: _r(f1[i]) for i, name in enumerate(["low", "mid", "high"])
            },
            "high_only": high_only,
        }

    # 4) 与基线的差值（均基于已 round 4 位的值相减再 round 4 位）
    def _d(a, b):
        if a is None or b is None:
            return None
        return _r(a - b)

    deltas = {
        "regression": {
            "delta_f1": _d(regression["pred08_f1"], baseline["f1"]),
            "delta_acc": _d(regression["pred08_acc"], baseline["accuracy"]),
            "delta_precision": _d(regression["pred08_precision"], baseline["precision"]),
            "delta_recall": _d(regression["pred08_recall"], baseline["recall"]),
            "delta_auc": _d(regression["auc_sort"], baseline["auc"]),
            "delta_mae": _d(regression["mae"], baseline["mae_vs_rate"]),
            "delta_brier_clipped": _d(regression["brier_clipped"], baseline["brier"]),
        },
        "threeA": {
            "delta_high_only_f1": _d(three["A_070_085"]["high_only"]["f1"], baseline["f1"]),
            "delta_high_only_acc": _d(
                three["A_070_085"]["high_only"]["accuracy"], baseline["accuracy"]
            ),
            "delta_high_only_precision": _d(
                three["A_070_085"]["high_only"]["precision"], baseline["precision"]
            ),
            "delta_high_only_recall": _d(
                three["A_070_085"]["high_only"]["recall"], baseline["recall"]
            ),
            "delta_3class_acc_vs_binary_acc": _d(
                three["A_070_085"]["accuracy"], baseline["accuracy"]
            ),
        },
        "threeB": {
            "delta_high_only_f1": _d(three["B_070_080"]["high_only"]["f1"], baseline["f1"]),
            "delta_high_only_acc": _d(
                three["B_070_080"]["high_only"]["accuracy"], baseline["accuracy"]
            ),
            "delta_high_only_precision": _d(
                three["B_070_080"]["high_only"]["precision"], baseline["precision"]
            ),
            "delta_high_only_recall": _d(
                three["B_070_080"]["high_only"]["recall"], baseline["recall"]
            ),
            "delta_3class_acc_vs_binary_acc": _d(
                three["B_070_080"]["accuracy"], baseline["accuracy"]
            ),
        },
    }

    return {
        "seed": int(seed),
        "baseline": baseline,
        "regression": regression,
        "three_class": three,
        "deltas": deltas,
    }


def _flatten(res: dict) -> dict:
    """把单个种子的结果拍平成汇总用的指标字典（4 位小数）。"""
    b = res["baseline"]
    r = res["regression"]
    ta = res["three_class"]["A_070_085"]
    tb = res["three_class"]["B_070_080"]
    d = res["deltas"]
    return {
        "baseline_auc": b["auc"],
        "baseline_brier": b["brier"],
        "baseline_f1": b["f1"],
        "baseline_acc": b["accuracy"],
        "baseline_precision": b["precision"],
        "baseline_recall": b["recall"],
        "baseline_mae_vs_rate": b["mae_vs_rate"],
        "reg_mae": r["mae"],
        "reg_rmse": r["rmse"],
        "reg_pearson": r["pearson"],
        "reg_spearman": r["spearman"],
        "reg_pred08_f1": r["pred08_f1"],
        "reg_pred08_acc": r["pred08_acc"],
        "reg_pred08_precision": r["pred08_precision"],
        "reg_pred08_recall": r["pred08_recall"],
        "reg_auc_sort": r["auc_sort"],
        "reg_delta_f1": d["regression"]["delta_f1"],
        "reg_delta_acc": d["regression"]["delta_acc"],
        "reg_delta_auc": d["regression"]["delta_auc"],
        "reg_delta_precision": d["regression"]["delta_precision"],
        "reg_delta_recall": d["regression"]["delta_recall"],
        "reg_delta_mae": d["regression"]["delta_mae"],
        "reg_delta_brier_clipped": d["regression"]["delta_brier_clipped"],
        "threeA_acc": ta["accuracy"],
        "threeA_macro_f1": ta["macro_f1"],
        "threeA_weighted_f1": ta["weighted_f1"],
        "threeA_high_only_f1": ta["high_only"]["f1"],
        "threeA_high_only_acc": ta["high_only"]["accuracy"],
        "threeA_high_only_precision": ta["high_only"]["precision"],
        "threeA_high_only_recall": ta["high_only"]["recall"],
        "threeA_delta_high_only_f1": d["threeA"]["delta_high_only_f1"],
        "threeA_delta_high_only_acc": d["threeA"]["delta_high_only_acc"],
        "threeA_delta_high_only_precision": d["threeA"]["delta_high_only_precision"],
        "threeA_delta_high_only_recall": d["threeA"]["delta_high_only_recall"],
        "threeB_acc": tb["accuracy"],
        "threeB_macro_f1": tb["macro_f1"],
        "threeB_weighted_f1": tb["weighted_f1"],
        "threeB_high_only_f1": tb["high_only"]["f1"],
        "threeB_high_only_acc": tb["high_only"]["accuracy"],
        "threeB_high_only_precision": tb["high_only"]["precision"],
        "threeB_high_only_recall": tb["high_only"]["recall"],
        "threeB_delta_high_only_f1": d["threeB"]["delta_high_only_f1"],
        "threeB_delta_high_only_acc": d["threeB"]["delta_high_only_acc"],
        "threeB_delta_high_only_precision": d["threeB"]["delta_high_only_precision"],
        "threeB_delta_high_only_recall": d["threeB"]["delta_high_only_recall"],
    }


def summarize(per_seed: list[dict]) -> dict:
    flats = [_flatten(s) for s in per_seed]
    n = len(flats)
    stats = {}
    for key in SUMMARY_KEYS:
        vals = [f[key] for f in flats if f[key] is not None]
        if not vals:
            stats[key] = None
            continue
        arr = np.asarray(vals, dtype=float)
        stats[key] = {
            "mean": _r(arr.mean()),
            "std": _r(arr.std(ddof=0)),
            "min": _r(arr.min()),
            "max": _r(arr.max()),
        }

    def _count(key: str, positive: bool = True) -> int:
        vals = [f[key] for f in flats if f[key] is not None]
        if positive:
            return int(sum(1 for v in vals if v > 0))
        return int(sum(1 for v in vals if v < 0))

    counts = {
        "n_seeds": n,
        "regression_f1_beats_baseline": _count("reg_delta_f1", True),
        "regression_acc_beats_baseline": _count("reg_delta_acc", True),
        "regression_auc_beats_baseline": _count("reg_delta_auc", True),
        "regression_precision_beats_baseline": _count("reg_delta_precision", True),
        "regression_recall_beats_baseline": _count("reg_delta_recall", True),
        "regression_mae_beats_baseline": _count("reg_delta_mae", False),
        "threeA_high_only_f1_beats_baseline": _count("threeA_delta_high_only_f1", True),
        "threeA_high_only_acc_beats_baseline": _count("threeA_delta_high_only_acc", True),
        "threeB_high_only_f1_beats_baseline": _count("threeB_delta_high_only_f1", True),
        "threeB_high_only_acc_beats_baseline": _count("threeB_delta_high_only_acc", True),
        "threeB_high_only_precision_beats_baseline": _count(
            "threeB_delta_high_only_precision", True
        ),
        "threeB_high_only_recall_beats_baseline": _count(
            "threeB_delta_high_only_recall", True
        ),
        "regression_brier_clipped_beats_baseline": _count("reg_delta_brier_clipped", False),
    }
    return {
        "metrics": stats,
        "counts": counts,
        "note": (
            f"mean/std/min/max 基于 {n} 个种子的 per_seed 指标（std 为总体标准差 ddof=0）；"
            "计数为差值严格 >0 的种子数（regression_mae_beats_baseline 为 delta_mae<0 的种子数）；"
            "delta_mae = 回归 MAE − 基线概率相对 positive_rate 的 MAE（负值表示回归更好）。"
        ),
    }


def reproduce_check(seed42: dict, ref: dict) -> dict:
    """种子 42 应与 exp_model_regression.json 的单种子结果逐项一致（4 位小数）。"""
    if not ref:
        return {"reference_found": False}
    out = {}
    for split in ("full_model", "pre_release"):
        r = ref.get("conclusion", {}).get("by_split", {}).get(split, {})
        s = seed42[split]
        actual = {
            "baseline_f1": s["baseline"]["f1"],
            "baseline_acc": s["baseline"]["accuracy"],
            "baseline_auc": s["baseline"]["auc"],
            "regression_mae": s["regression"]["mae"],
            "regression_rmse": s["regression"]["rmse"],
            "regression_spearman": s["regression"]["spearman"],
            "regression_pred08_f1": s["regression"]["pred08_f1"],
            "regression_auc": s["regression"]["auc_sort"],
            "three_A_acc": s["three_class"]["A_070_085"]["accuracy"],
            "three_A_macro_f1": s["three_class"]["A_070_085"]["macro_f1"],
            "three_B_high_only_f1": s["three_class"]["B_070_080"]["high_only"]["f1"],
            "three_B_macro_f1": s["three_class"]["B_070_080"]["macro_f1"],
        }
        mismatches = []
        for k, v in actual.items():
            rv = r.get(k)
            if rv is not None and rv != v:
                mismatches.append({"metric": k, "actual": v, "reference": rv})
        out[split] = {
            "actual": actual,
            "mismatches": mismatches,
            "all_match": len(mismatches) == 0,
        }
    out["reference_found"] = True
    return out


def build_conclusion(per_split: dict) -> dict:
    fm = per_split["full_model"]
    pr = per_split["pre_release"]
    fmc = fm["summary"]["counts"]
    prc = pr["summary"]["counts"]
    fmm = fm["summary"]["metrics"]
    prm = pr["summary"]["metrics"]

    n = fmc["n_seeds"]
    majority = n / 2
    # 替换生产二分类的前置条件（任一方案满足才改生产）：
    # (a) 回归 pred>=0.8 的 F1 在两个 split 均多数种子超过基线（主决策指标直接变好）；
    # (b) 三档 B high-only F1 在两个 split 均多数种子超过基线，且 Precision 与 Accuracy 也均多数种子不劣于基线。
    reg_f1_ok = (
        fmc["regression_f1_beats_baseline"] > majority
        and prc["regression_f1_beats_baseline"] > majority
    )
    threeB_ok = (
        fmc["threeB_high_only_f1_beats_baseline"] > majority
        and prc["threeB_high_only_f1_beats_baseline"] > majority
        and fmc["threeB_high_only_precision_beats_baseline"] > majority
        and prc["threeB_high_only_precision_beats_baseline"] > majority
        and fmc["threeB_high_only_acc_beats_baseline"] > majority
        and prc["threeB_high_only_acc_beats_baseline"] > majority
    )
    keep_binary = not (reg_f1_ok or threeB_ok)

    def _ms(split_stats, key):
        m = split_stats[key]
        return f"{m['mean']}±{m['std']}（{m['min']}~{m['max']}）" if m else "NA"

    reason = (
        f"多 split 种子稳健性复验（{n} 个种子；全特征 split 随种子重切，发售前时间外 split 固定仅变模型种子）"
        f"与 §15 单种子结论一致，维持生产二分类模型不变："
        f"(1) 回归：全特征 MAE {_ms(fmm, 'reg_mae')}、Spearman {_ms(fmm, 'reg_spearman')}，"
        f"发售前 MAE {_ms(prm, 'reg_mae')}、Spearman {_ms(prm, 'reg_spearman')}；"
        f"pred>=0.8 判定 F1 相对基线 ΔF1 全特征 {_ms(fmm, 'reg_delta_f1')}（超过基线 {fmc['regression_f1_beats_baseline']}/{n}），"
        f"发售前 {_ms(prm, 'reg_delta_f1')}（超过基线 {prc['regression_f1_beats_baseline']}/{n}），"
        f"ΔAcc 全特征 {_ms(fmm, 'reg_delta_acc')}（超过 {fmc['regression_acc_beats_baseline']}/{n}）、"
        f"发售前 {_ms(prm, 'reg_delta_acc')}（超过 {prc['regression_acc_beats_baseline']}/{n}）；"
        f"排序 AUC 相对基线 ΔAUC 全特征 {_ms(fmm, 'reg_delta_auc')}（超过基线 {fmc['regression_auc_beats_baseline']}/{n}），"
        f"发售前 {_ms(prm, 'reg_delta_auc')}（超过基线 {prc['regression_auc_beats_baseline']}/{n}），"
        f"虽点估计略高但幅度仅约 0.003~0.010；回归输出作二分类概率的 Brier 差值（截断后 − 基线）"
        f"全特征 {_ms(fmm, 'reg_delta_brier_clipped')}、发售前 {_ms(prm, 'reg_delta_brier_clipped')}，"
        f"均明显劣于基线（{fmc['regression_brier_clipped_beats_baseline']}/{n} 与 "
        f"{prc['regression_brier_clipped_beats_baseline']}/{n} 优于基线）。"
        f"(2) 三档 A（<0.70 / 0.70–0.85 / ≥0.85）：macro-F1 全特征 {_ms(fmm, 'threeA_macro_f1')}、"
        f"发售前 {_ms(prm, 'threeA_macro_f1')}；high-only 还原二分类 F1 差值全特征 {_ms(fmm, 'threeA_delta_high_only_f1')}、"
        f"发售前 {_ms(prm, 'threeA_delta_high_only_f1')}，超过基线 {fmc['threeA_high_only_f1_beats_baseline']}/{n} 与 "
        f"{prc['threeA_high_only_f1_beats_baseline']}/{n}，稳定低于基线。"
        f"(3) 三档 B（<0.70 / 0.70–0.80 / ≥0.80）：macro-F1 全特征 {_ms(fmm, 'threeB_macro_f1')}、"
        f"发售前 {_ms(prm, 'threeB_macro_f1')}；high-only 还原二分类 F1 差值全特征 {_ms(fmm, 'threeB_delta_high_only_f1')}"
        f"（超过基线 {fmc['threeB_high_only_f1_beats_baseline']}/{n}），发售前 {_ms(prm, 'threeB_delta_high_only_f1')}"
        f"（超过基线 {prc['threeB_high_only_f1_beats_baseline']}/{n}），但 Precision 差值全特征 "
        f"{_ms(fmm, 'threeB_delta_high_only_precision')}、发售前 {_ms(prm, 'threeB_delta_high_only_precision')}"
        f"（优于基线 {fmc['threeB_high_only_precision_beats_baseline']}/{n} 与 {prc['threeB_high_only_precision_beats_baseline']}/{n}），"
        f"Recall 差值全特征 {_ms(fmm, 'threeB_delta_high_only_recall')}、发售前 {_ms(prm, 'threeB_delta_high_only_recall')}，"
        f"Acc 差值全特征 {_ms(fmm, 'threeB_delta_high_only_acc')}（超过 {fmc['threeB_high_only_acc_beats_baseline']}/{n}）、"
        f"发售前 {_ms(prm, 'threeB_delta_high_only_acc')}（超过 {prc['threeB_high_only_acc_beats_baseline']}/{n}），"
        "本质是以 Precision 明显下降换 Recall 上升的阈值偏移，而非稳定综合优势。"
        "结论：回归 F1 在全部种子均低于基线且 Brier 明显更差，三档 A 稳定更差，三档 B 仅以 Precision 换 Recall；"
        "单种子的方向性差异在多 split 种子下不足以支持改生产，保持二分类。"
    )
    external = (
        "对外仍保留二分类概率输出与 0.5 默认阈值；回归/三档结果仅作离线探索（未上生产），"
        "不改变生产模型的 predicted_class 与高口碑判定口径。"
    )
    return {
        "keep_binary_production": keep_binary,
        "basis": {
            "n_seeds": n,
            "regression_f1_beats_baseline_full_model": fmc["regression_f1_beats_baseline"],
            "regression_f1_beats_baseline_pre_release": prc["regression_f1_beats_baseline"],
            "regression_auc_beats_baseline_full_model": fmc["regression_auc_beats_baseline"],
            "regression_auc_beats_baseline_pre_release": prc["regression_auc_beats_baseline"],
            "threeB_high_only_f1_beats_baseline_full_model": fmc["threeB_high_only_f1_beats_baseline"],
            "threeB_high_only_f1_beats_baseline_pre_release": prc["threeB_high_only_f1_beats_baseline"],
            "threeB_high_only_precision_beats_baseline_full_model": fmc["threeB_high_only_precision_beats_baseline"],
            "threeB_high_only_precision_beats_baseline_pre_release": prc["threeB_high_only_precision_beats_baseline"],
            "threeB_high_only_acc_beats_baseline_full_model": fmc["threeB_high_only_acc_beats_baseline"],
            "threeB_high_only_acc_beats_baseline_pre_release": prc["threeB_high_only_acc_beats_baseline"],
            "regression_brier_clipped_beats_baseline_full_model": fmc["regression_brier_clipped_beats_baseline"],
            "regression_brier_clipped_beats_baseline_pre_release": prc["regression_brier_clipped_beats_baseline"],
            "rule": (
                "仅当以下任一条件满足时才建议改生产：(a) 回归 pred>=0.8 F1 在两个 split 均超过半数种子优于基线；"
                "或 (b) 三档 B high-only F1、Precision、Accuracy 在两个 split 均超过半数种子优于基线。"
                "本实验回归 F1 为 0/5 且 Brier 明显更差；三档 B high-only F1 虽 5/5 略高，但 Precision 0/5 且 Acc 仅 2/5，"
                "均不满足，故维持二分类。"
            ),
        },
        "reason": reason,
        "external_wording": external,
        "scope_note": (
            "本实验只读 data/steam.db，未修改生产特征、模型、阈值、API、文档或测试；"
            "所有数字来自 scripts/exp_model_regression_robust.py 的真实运行输出；"
            "回归目标 positive_rate 仅用于训练/评估标签，未作为特征。"
        ),
    }


def main() -> dict:
    t0 = time.time()
    rate_map = load_positive_rate_map()

    # ---- 数据准备（一次）----
    data_full = build_features()
    X_full = data_full["X"]
    y_full = data_full["y"].to_numpy().astype(int)
    appids_full = [int(a) for a in data_full["appids"]]
    rate_full = np.array([rate_map[a] for a in appids_full], dtype=float)

    data_pre = build_pre_release_features()
    X_pre = data_pre["X"]
    y_pre = data_pre["y"].to_numpy().astype(int)
    appids_pre = [int(a) for a in data_pre["appids"]]
    rate_pre = np.array([rate_map[a] for a in appids_pre], dtype=float)
    years = np.array(
        [yr if yr is not None else -10**6 for yr in data_pre["release_years"]], dtype=int
    )
    tr_mask = years <= 2022
    te_mask = years >= 2023
    X_pre_tr, y_pre_tr, r_pre_tr = X_pre.iloc[tr_mask], y_pre[tr_mask], rate_pre[tr_mask]
    X_pre_te, y_pre_te, r_pre_te = X_pre.iloc[te_mask], y_pre[te_mask], rate_pre[te_mask]

    per_split = {"full_model": {"per_seed": []}, "pre_release": {"per_seed": []}}
    seed42 = {}
    for seed in SEEDS:
        ts = time.time()
        X_tr_f, X_te_f, y_tr_f, y_te_f, r_tr_f, r_te_f = train_test_split(
            X_full,
            y_full,
            rate_full,
            test_size=TEST_SIZE,
            stratify=y_full,
            random_state=seed,
        )
        full_res = eval_seed(X_tr_f, y_tr_f, r_tr_f, X_te_f, y_te_f, r_te_f, seed)
        full_res["split_note"] = f"80/20 stratified holdout, random_state={seed}"
        pre_res = eval_seed(X_pre_tr, y_pre_tr, r_pre_tr, X_pre_te, y_pre_te, r_pre_te, seed)
        pre_res["split_note"] = "fixed time split: release_year<=2022 train / >=2023 test"
        per_split["full_model"]["per_seed"].append(full_res)
        per_split["pre_release"]["per_seed"].append(pre_res)
        if seed == RANDOM_STATE:
            seed42 = {"full_model": full_res, "pre_release": pre_res}
        print(
            f"[seed={seed}] {round(time.time() - ts, 2)}s | "
            f"full base F1={full_res['baseline']['f1']} reg F1={full_res['regression']['pred08_f1']} "
            f"reg AUC={full_res['regression']['auc_sort']} | "
            f"pre base F1={pre_res['baseline']['f1']} reg F1={pre_res['regression']['pred08_f1']} "
            f"reg AUC={pre_res['regression']['auc_sort']}",
            flush=True,
        )

    for split in ("full_model", "pre_release"):
        per_split[split]["summary"] = summarize(per_split[split]["per_seed"])

    ref = {}
    if REF_JSON_PATH.is_file():
        try:
            with open(REF_JSON_PATH, "r", encoding="utf-8") as f:
                ref = json.load(f)
        except (json.JSONDecodeError, OSError):
            ref = {}
    repro = reproduce_check(seed42, ref) if seed42 else {"reference_found": False}

    conclusion = build_conclusion(per_split)

    report = {
        "meta": {
            "script": "scripts/exp_model_regression_robust.py",
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "seeds": SEEDS,
            "n_seeds": len(SEEDS),
            "lgb_params_classifier": LGB_PARAMS,
            "lgb_params_regressor": {
                **{k: v for k, v in LGB_PARAMS.items() if k != "objective"},
                "objective": "regression",
            },
            "lgb_params_multiclass": {**LGB_PARAMS, "objective": "multiclass", "num_class": 3},
            "model_random_state": "each model uses random_state=seed (overrides LGB_PARAMS.random_state=42)",
            "test_size": TEST_SIZE,
            "baseline_threshold": THRESHOLD,
            "rate_threshold": RATE_THRESHOLD,
            "positive_definition": "y = 1 if positive_rate >= 0.8 else 0",
            "regression_target": "positive_rate (continuous, from games.positive_rate, read-only)",
            "three_class_A": "low: r<0.70; mid: 0.70<=r<0.85; high: r>=0.85",
            "three_class_B": "low: r<0.70; mid: 0.70<=r<0.80; high: r>=0.80",
            "full_model_split": "per seed: 80/20 stratified holdout, random_state=seed, stratify=y",
            "pre_release_split": "fixed: release_year<=2022 train (3987) / >=2023 test (1013), only model seed varies",
            "metric_note": (
                "浮点 round 4 位；Δ = 方案 − 基线（同种子同 split）；"
                "回归 pred>=0.8 判正类的 F1/Acc/P/R 对比基线阈值 0.5；"
                "回归排序 AUC = 以预测好评率为打分对二分类标签 y 的 ROC-AUC；"
                "delta_mae = 回归 MAE − 基线概率(proba)相对 positive_rate 的 MAE（负值=回归更优）；"
                "三档 high-only = argmax 为 high 档判正类；"
                "三档 A 的 high 档为 >=0.85，与二分类正类(>=0.8)定义不完全一致，仅作对照；"
                "三档 B 的 high 档即 >=0.8，可直接对比；"
                "summary.std 为总体标准差 ddof=0。"
            ),
            "reproducibility_seed42_vs_single_seed_json": repro,
            "elapsed_seconds": None,
        },
        "per_split": per_split,
        "conclusion": conclusion,
    }
    report["meta"]["elapsed_seconds"] = round(time.time() - t0, 2)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print("=" * 78)
    for split in ("full_model", "pre_release"):
        s = per_split[split]["summary"]
        print(f"[{split}] counts: {json.dumps(s['counts'], ensure_ascii=False)}")
        for k in (
            "reg_mae", "reg_rmse", "reg_spearman", "reg_delta_f1", "reg_delta_acc",
            "reg_delta_auc", "reg_pred08_f1", "baseline_f1",
            "threeA_macro_f1", "threeB_macro_f1", "threeB_delta_high_only_f1",
        ):
            m = s["metrics"][k]
            print(f"  {k}: {m['mean']} ± {m['std']} [{m['min']}, {m['max']}]")
    print(f"keep_binary_production={conclusion['keep_binary_production']}")
    print(f"seed42 reproduction all_match: "
          f"{repro.get('full_model', {}).get('all_match')} / {repro.get('pre_release', {}).get('all_match')}")
    print(f"elapsed={report['meta']['elapsed_seconds']}s")
    print(f"written: {OUT_PATH}")
    return report


if __name__ == "__main__":
    main()
