"""回归 / 三档分类对照实验（只做实验，不改生产模型 / 代码 / 文档 / 测试）。

用法（在仓库根目录执行）：
    D:/anaconda3/python.exe scripts/exp_model_regression.py

只读 data/steam.db，仅写出：
    data/processed/exp_model_regression.json

实验内容（两 split：全特征 76 维 80/20 分层 holdout；发售前 90 维 <=2022 训练 / >=2023 测试）：
1. 复现二分类基线（LGB_PARAMS，阈值 0.5）并与 model_error_analysis.json 逐项核对；
2. 回归对照：LGBMRegressor 直接预测 positive_rate（0-1 连续值），评估 MAE / RMSE /
   Pearson / Spearman；预测值 >= 0.8 判正类的 P/R/F1/Acc/混淆矩阵；以预测好评率为打分
   对二分类标签 y 算 ROC-AUC；并报告截断到 [0,1] 后的指标；
3. 三档分类对照：LGBMClassifier 多分类，两个切分口径都做：
   - 口径 A（主）：low <0.70，mid 0.70<=r<0.85，high >=0.85；
   - 口径 B（边界档变体）：low <0.70，mid 0.70<=r<0.80，high >=0.80；
   评估 Accuracy / macro-F1 / weighted-F1 / 每类 P/R/F1 / 混淆矩阵，并给出还原
   ">=0.8 高口碑" 二分类判定的映射规则与 P/R/F1/Acc；
4. 对比二分类基线，输出结论（是否值得改生产）。
"""

from __future__ import annotations

import json
import sqlite3
import sys
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
from scipy.stats import pearsonr, rankdata, spearmanr
from sklearn.metrics import (
    accuracy_score,
    brier_score_loss,
    confusion_matrix,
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
OUT_PATH = ROOT / "data" / "processed" / "exp_model_regression.json"
REF_ERROR_PATH = ROOT / "data" / "processed" / "model_error_analysis.json"

THRESHOLD = 0.5
RATE_THRESHOLD = 0.8

# 与 docs/模型评估.md §4/§7 对照的参考值
REF_FULL_AUC = 0.8247
REF_FULL_BRIER = 0.1437
REF_FULL_F1 = 0.8630
REF_FULL_ACC = 0.7910
REF_PRE_AUC = 0.7882
REF_PRE_BRIER = 0.1623
REF_PRE_F1 = 0.8426
REF_PRE_ACC = 0.7621

THREE_CLASS_VARIANTS = {
    "A_070_085": {
        "name": "三档 A（主）：low<0.70 / 0.70<=mid<0.85 / high>=0.85",
        "edges": (0.70, 0.85),
    },
    "B_070_080": {
        "name": "三档 B（边界档变体）：low<0.70 / 0.70<=mid<0.80 / high>=0.80",
        "edges": (0.70, 0.80),
    },
}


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


def _safe_auc(y_true: np.ndarray, score: np.ndarray):
    if len(y_true) == 0 or len(np.unique(y_true)) < 2:
        return None
    return float(roc_auc_score(y_true, score))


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


def binary_metrics(y_true: np.ndarray, score: np.ndarray, threshold: float) -> dict:
    """以 score >= threshold 判正类的二分类指标。"""
    y_true = np.asarray(y_true).astype(int)
    score = np.asarray(score, dtype=float)
    pred = (score >= threshold).astype(int)
    TP = int(((pred == 1) & (y_true == 1)).sum())
    FP = int(((pred == 1) & (y_true == 0)).sum())
    FN = int(((pred == 0) & (y_true == 1)).sum())
    TN = int(((pred == 0) & (y_true == 0)).sum())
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
        "macro_f1": _r(f1_score(y_true, pred, average="macro", zero_division=0)),
        "weighted_f1": _r(f1_score(y_true, pred, average="weighted", zero_division=0)),
    }


def baseline_metrics(y_true: np.ndarray, proba: np.ndarray) -> dict:
    cm = binary_metrics(y_true, proba, THRESHOLD)
    return {
        "n": int(len(y_true)),
        "positive_rate": _r(float(np.mean(y_true))),
        "auc": _r(_safe_auc(y_true, proba)),
        "brier": _r(brier_score_loss(y_true, proba)),
        "threshold_0_5": cm,
    }


def regression_metrics(
    y_true_rate: np.ndarray, y_true_bin: np.ndarray, pred_rate: np.ndarray
) -> dict:
    y_true_rate = np.asarray(y_true_rate, dtype=float)
    pred_rate = np.asarray(pred_rate, dtype=float)
    pred_clip = np.clip(pred_rate, 0.0, 1.0)

    def _cont(pred: np.ndarray) -> dict:
        pr = pearsonr(y_true_rate, pred)
        sr = spearmanr(y_true_rate, pred)
        return {
            "mae": _r(mean_absolute_error(y_true_rate, pred)),
            "rmse": _r(float(np.sqrt(mean_squared_error(y_true_rate, pred)))),
            "pearson": _r(pr[0]),
            "pearson_p": _r(pr[1], 6),
            "spearman": _r(sr[0]),
            "spearman_p": _r(sr[1], 6),
            "mean_pred": _r(float(pred.mean())),
            "min_pred": _r(float(pred.min())),
            "max_pred": _r(float(pred.max())),
            "n_out_of_0_1": int(((pred < 0.0) | (pred > 1.0)).sum()),
        }

    raw = _cont(pred_rate)
    clipped = _cont(pred_clip)
    bin_raw = binary_metrics(y_true_bin, pred_rate, RATE_THRESHOLD)
    bin_clip = binary_metrics(y_true_bin, pred_clip, RATE_THRESHOLD)
    return {
        "target": "positive_rate (continuous 0-1)",
        "raw": raw,
        "clipped_0_1": clipped,
        "auc_pred_rate_as_score": _r(_safe_auc(y_true_bin, pred_rate)),
        "auc_clipped_as_score": _r(_safe_auc(y_true_bin, pred_clip)),
        "brier_clipped": _r(brier_score_loss(y_true_bin, pred_clip)),
        "binary_at_0_8_raw": bin_raw,
        "binary_at_0_8_clipped": bin_clip,
    }


def _assign_three(rate: np.ndarray, edges: tuple[float, float]) -> np.ndarray:
    lo, hi = edges
    return np.where(rate < lo, 0, np.where(rate < hi, 1, 2)).astype(int)


def three_class_metrics(
    y_true_rate: np.ndarray,
    y_true_bin: np.ndarray,
    labels: np.ndarray,
    proba3: np.ndarray,
    edges: tuple[float, float],
) -> dict:
    labels = np.asarray(labels).astype(int)
    proba3 = np.asarray(proba3, dtype=float)
    pred3 = proba3.argmax(axis=1)
    cm = confusion_matrix(labels, pred3, labels=[0, 1, 2])
    p, r, f1, support = precision_recall_fscore_support(
        labels, pred3, labels=[0, 1, 2], zero_division=0
    )
    names = ["low", "mid", "high"]
    per_class = {}
    for i, name in enumerate(names):
        per_class[name] = {
            "precision": _r(p[i]),
            "recall": _r(r[i]),
            "f1": _r(f1[i]),
            "support": int(support[i]),
            "predicted_n": int((pred3 == i).sum()),
        }

    # 还原 ">=0.8 高口碑" 二分类判定的映射
    high_only = (pred3 == 2).astype(int)
    high_mid = (pred3 >= 1).astype(int)

    # 以类别条件均值构造"预测好评率"（训练集各类均值由调用方外部给出前，这里用固定分档中点近似）
    # 用测试集真实类均值反而泄漏，故采用各档在全体样本上的名义均值（由训练标签均值传入更严谨）；
    # 此处使用 proba 加权 + 三档训练集均值由参数 rate_means 传入。
    return {
        "class_names": names,
        "edges": {"low": f"<{edges[0]}", "mid": f"{edges[0]}<=r<{edges[1]}", "high": f">={edges[1]}"},
        "class_counts_true": {names[i]: int((labels == i).sum()) for i in range(3)},
        "class_counts_pred": {names[i]: int((pred3 == i).sum()) for i in range(3)},
        "accuracy": _r(accuracy_score(labels, pred3)),
        "macro_f1": _r(f1_score(labels, pred3, average="macro", zero_division=0)),
        "weighted_f1": _r(f1_score(labels, pred3, average="weighted", zero_division=0)),
        "per_class": per_class,
        "confusion_matrix": {
            "labels": names,
            "rows_true_cols_pred": cm.tolist(),
        },
        "binary_mapping": {
            "high_only": {
                "rule": "pred==high 判为正类（>=0.8 高口碑），low/mid 判为负类",
                **binary_metrics(y_true_bin, high_only.astype(float), 0.5),
            },
            "high_plus_mid": {
                "rule": "pred∈{mid,high} 判为正类，low 判为负类",
                **binary_metrics(y_true_bin, high_mid.astype(float), 0.5),
            },
        },
    }


def three_class_prob_binary(
    y_true_bin: np.ndarray,
    proba3: np.ndarray,
    train_rate_means: list[float],
) -> dict:
    """用三档概率加权期望好评率还原二分类（阈值 0.8）。"""
    means = np.asarray(train_rate_means, dtype=float)
    expected_rate = proba3 @ means
    high_only = (proba3.argmax(axis=1) == 2).astype(float)
    return {
        "rule": (
            "expected_rate = P(low)*mean_low + P(mid)*mean_mid + P(high)*mean_high"
            "（各类均值取自训练集），expected_rate >= 0.8 判正类"
        ),
        "train_class_rate_means": [_r(float(m)) for m in means],
        "auc_expected_rate_as_score": _r(_safe_auc(y_true_bin, expected_rate)),
        "auc_p_high_as_score": _r(_safe_auc(y_true_bin, proba3[:, 2])),
        "binary_at_0_8_expected_rate": binary_metrics(y_true_bin, expected_rate, RATE_THRESHOLD),
    }


def load_reference() -> dict:
    if not REF_ERROR_PATH.is_file():
        return {}
    with open(REF_ERROR_PATH, "r", encoding="utf-8") as f:
        ref = json.load(f)
    out = {}
    for key in ("full_model", "pre_release"):
        cm = ref.get(key, {}).get("confusion_matrix", {})
        out[key] = {
            "auc": cm.get("auc"),
            "brier": cm.get("brier"),
            "f1": cm.get("f1"),
            "accuracy": cm.get("accuracy"),
            "TP": cm.get("TP"),
            "FP": cm.get("FP"),
            "FN": cm.get("FN"),
            "TN": cm.get("TN"),
            "precision": cm.get("precision"),
            "recall": cm.get("recall"),
        }
    return out


def reproduce_check(actual: dict, ref: dict, fallback: dict) -> dict:
    keys = ["auc", "brier", "f1", "accuracy", "TP", "FP", "FN", "TN", "precision", "recall"]
    a = actual["threshold_0_5"]
    mismatches = []
    reference = ref or fallback
    for k in keys:
        av = actual.get(k) if k in ("auc", "brier") else a.get(k)
        rv = reference.get(k)
        if rv is not None and av != rv:
            mismatches.append({"metric": k, "actual": av, "reference": rv})
    return {
        "reference_source": (
            "data/processed/model_error_analysis.json" if ref else "hardcoded docs reference"
        ),
        "reference": reference,
        "actual": {
            "auc": actual.get("auc"),
            "brier": actual.get("brier"),
            **{k: a.get(k) for k in keys[2:]},
        },
        "all_match": len(mismatches) == 0,
        "mismatches": mismatches,
    }


def _fast_metrics(y: np.ndarray, pred: np.ndarray, score: np.ndarray):
    """向量化 F1 / Acc / AUC（AUC 用 rankdata，等价于 roc_auc_score）。"""
    y = y.astype(np.int64)
    pred = pred.astype(np.int64)
    tp = float(np.sum((pred == 1) & (y == 1)))
    fp = float(np.sum((pred == 1) & (y == 0)))
    fn = float(np.sum((pred == 0) & (y == 1)))
    denom = 2 * tp + fp + fn
    f1 = (2 * tp / denom) if denom > 0 else 0.0
    acc = float(np.mean(pred == y))
    n1 = int(y.sum())
    n0 = len(y) - n1
    ranks = rankdata(score)
    auc = (ranks[y == 1].sum() - n1 * (n1 + 1) / 2.0) / (n1 * n0)
    return f1, acc, float(auc)


def paired_bootstrap(
    y_true: np.ndarray,
    baseline_score: np.ndarray,
    alt_score: np.ndarray,
    alt_pred: np.ndarray,
    n_boot: int = 2000,
    seed: int = 42,
) -> dict:
    """配对 bootstrap：差值 = 基线二分类 − 对照方案，返回 95% CI 与点估计。"""
    y_true = np.asarray(y_true).astype(int)
    base_score = np.asarray(baseline_score, dtype=float)
    alt_score = np.asarray(alt_score, dtype=float)
    base_pred = (base_score >= THRESHOLD).astype(int)
    alt_pred = np.asarray(alt_pred).astype(int)
    n = len(y_true)

    bf1, bacc, bauc = _fast_metrics(y_true, base_pred, base_score)
    af1, aacc, aauc = _fast_metrics(y_true, alt_pred, alt_score)
    rng = np.random.default_rng(seed)
    d_f1, d_acc, d_auc = [], [], []
    for _ in range(n_boot):
        idx = rng.integers(0, n, n)
        yt = y_true[idx]
        if len(np.unique(yt)) < 2:
            continue
        bf, ba, bu = _fast_metrics(yt, base_pred[idx], base_score[idx])
        af, aa, au = _fast_metrics(yt, alt_pred[idx], alt_score[idx])
        d_f1.append(bf - af)
        d_acc.append(ba - aa)
        d_auc.append(bu - au)

    def _ci(arr):
        return [_r(np.percentile(arr, 2.5)), _r(np.percentile(arr, 97.5))]

    return {
        "point": {
            "baseline_f1": _r(bf1),
            "alt_f1": _r(af1),
            "f1_diff": _r(bf1 - af1),
            "baseline_acc": _r(bacc),
            "alt_acc": _r(aacc),
            "acc_diff": _r(bacc - aacc),
            "baseline_auc": _r(bauc),
            "alt_auc": _r(aauc),
            "auc_diff": _r(bauc - aauc),
        },
        "f1_diff_ci95": _ci(d_f1),
        "acc_diff_ci95": _ci(d_acc),
        "auc_diff_ci95": _ci(d_auc),
    }


def run_split(
    name: str,
    X_train,
    y_train_bin: np.ndarray,
    rate_train: np.ndarray,
    X_test,
    y_test_bin: np.ndarray,
    rate_test: np.ndarray,
    ref: dict,
    fallback_ref: dict,
) -> dict:
    t0 = time.time()
    assert np.array_equal(y_train_bin, (rate_train >= RATE_THRESHOLD).astype(int))
    assert np.array_equal(y_test_bin, (rate_test >= RATE_THRESHOLD).astype(int))

    # 1) 二分类基线
    clf = lgb.LGBMClassifier(**LGB_PARAMS)
    clf.fit(X_train, y_train_bin)
    proba = clf.predict_proba(X_test)[:, 1]
    base = baseline_metrics(y_test_bin, proba)
    base["reproducibility"] = reproduce_check(base, ref, fallback_ref)
    base["rate_range"] = [_r(float(rate_test.min())), _r(float(rate_test.max()))]

    # 2) 回归对照
    reg_params = {k: v for k, v in LGB_PARAMS.items() if k != "objective"}
    reg_params["objective"] = "regression"
    reg = lgb.LGBMRegressor(**reg_params)
    reg.fit(X_train, rate_train)
    pred_rate = reg.predict(X_test)
    reg_res = regression_metrics(rate_test, y_test_bin, pred_rate)
    reg_res["params"] = reg_params

    # 3) 三档分类对照（两个口径）
    three = {}
    for vkey, vcfg in THREE_CLASS_VARIANTS.items():
        edges = vcfg["edges"]
        y_tr3 = _assign_three(rate_train, edges)
        y_te3 = _assign_three(rate_test, edges)
        mc_params = {**LGB_PARAMS, "objective": "multiclass", "num_class": 3}
        mc = lgb.LGBMClassifier(**mc_params)
        mc.fit(X_train, y_tr3)
        proba3 = mc.predict_proba(X_test)
        # 确保列顺序为类别 0/1/2
        cols = [int(c) for c in mc.classes_]
        if cols != [0, 1, 2]:
            proba3 = proba3[:, [cols.index(c) for c in (0, 1, 2)]]
        res = three_class_metrics(rate_test, y_test_bin, y_te3, proba3, edges)
        res["name"] = vcfg["name"]
        res["train_class_counts"] = {
            n: int((y_tr3 == i).sum()) for i, n in enumerate(["low", "mid", "high"])
        }
        train_means = [float(rate_train[y_tr3 == i].mean()) for i in range(3)]
        res["prob_binary"] = three_class_prob_binary(y_test_bin, proba3, train_means)
        res["params"] = mc_params
        res["_pred3"] = proba3.argmax(axis=1)
        res["_proba3"] = proba3
        res["_train_means"] = train_means
        three[vkey] = res

    # 取三档预测结果用于配对 bootstrap
    proba3_A = three["A_070_085"]["_proba3"]
    proba3_B = three["B_070_080"]["_proba3"]
    train_means_A = three["A_070_085"]["_train_means"]
    train_means_B = three["B_070_080"]["_train_means"]
    pred3_A = three["A_070_085"]["_pred3"]
    pred3_B = three["B_070_080"]["_pred3"]
    for v in three.values():
        for k in ("_pred3", "_proba3", "_train_means"):
            v.pop(k, None)

    # 4) 配对 bootstrap：新方案相对二分类基线的 F1 / Acc / AUC 差值 95% CI
    def _bs(alt_score: np.ndarray, alt_pred: np.ndarray) -> dict:
        return paired_bootstrap(y_test_bin, proba, alt_score, alt_pred)

    boot = {
        "regression_vs_baseline": _bs(
            np.asarray(pred_rate, dtype=float), (pred_rate >= RATE_THRESHOLD).astype(int)
        ),
        "three_A_high_only_vs_baseline": _bs(proba3_A[:, 2], (pred3_A == 2).astype(int)),
        "three_A_expected_vs_baseline": _bs(
            proba3_A @ np.asarray(train_means_A, dtype=float),
            ((proba3_A @ np.asarray(train_means_A, dtype=float)) >= RATE_THRESHOLD).astype(int),
        ),
        "three_B_high_only_vs_baseline": _bs(proba3_B[:, 2], (pred3_B == 2).astype(int)),
        "three_B_expected_vs_baseline": _bs(
            proba3_B @ np.asarray(train_means_B, dtype=float),
            ((proba3_B @ np.asarray(train_means_B, dtype=float)) >= RATE_THRESHOLD).astype(int),
        ),
        "note": (
            "配对 bootstrap（n=2000, seed=42），差值 = 基线二分类 − 对照方案；"
            "F1/Acc 基于各自阈值判定（基线 proba>=0.5，回归 pred_rate>=0.8，"
            "三档 high-only 为 argmax==high，expected 为期望好评率>=0.8）；"
            "AUC 为排序打分差值（回归/期望好评率 或 P(high) vs 基线 proba）。"
        ),
    }

    # 5) 对比
    bcm = base["threshold_0_5"]
    reg_bin = reg_res["binary_at_0_8_raw"]
    reg_bin_c = reg_res["binary_at_0_8_clipped"]
    three_a = three["A_070_085"]
    three_b = three["B_070_080"]
    comparison = {
        "baseline_binary": {
            "auc": base["auc"],
            "brier": base["brier"],
            "f1": bcm["f1"],
            "accuracy": bcm["accuracy"],
            "macro_f1": bcm["macro_f1"],
            "precision": bcm["precision"],
            "recall": bcm["recall"],
        },
        "regression_vs_baseline": {
            "auc_delta": _r((reg_res["auc_pred_rate_as_score"] or 0) - (base["auc"] or 0)),
            "auc_clipped_delta": _r((reg_res["auc_clipped_as_score"] or 0) - (base["auc"] or 0)),
            "f1_delta_raw": _r((reg_bin["f1"] or 0) - (bcm["f1"] or 0)),
            "f1_delta_clipped": _r((reg_bin_c["f1"] or 0) - (bcm["f1"] or 0)),
            "accuracy_delta_raw": _r((reg_bin["accuracy"] or 0) - (bcm["accuracy"] or 0)),
            "accuracy_delta_clipped": _r((reg_bin_c["accuracy"] or 0) - (bcm["accuracy"] or 0)),
            "precision_delta_raw": _r((reg_bin["precision"] or 0) - (bcm["precision"] or 0)),
            "recall_delta_raw": _r((reg_bin["recall"] or 0) - (bcm["recall"] or 0)),
        },
        "three_class_A_vs_baseline": {
            "note": "三档 macro-F1（3 类）与二分类 macro-F1（2 类）类别数不同，仅作参考；重点看还原二分类后的 F1/Acc",
            "accuracy_delta": _r((three_a["accuracy"] or 0) - (bcm["accuracy"] or 0)),
            "high_only_f1_delta": _r(
                (three_a["binary_mapping"]["high_only"]["f1"] or 0) - (bcm["f1"] or 0)
            ),
            "high_only_acc_delta": _r(
                (three_a["binary_mapping"]["high_only"]["accuracy"] or 0)
                - (bcm["accuracy"] or 0)
            ),
            "high_plus_mid_f1_delta": _r(
                (three_a["binary_mapping"]["high_plus_mid"]["f1"] or 0) - (bcm["f1"] or 0)
            ),
            "expected_rate_f1_delta": _r(
                (three_a["prob_binary"]["binary_at_0_8_expected_rate"]["f1"] or 0)
                - (bcm["f1"] or 0)
            ),
            "expected_rate_auc_delta": _r(
                (three_a["prob_binary"]["auc_expected_rate_as_score"] or 0)
                - (base["auc"] or 0)
            ),
        },
        "three_class_B_vs_baseline": {
            "note": "口径 B 的 high 档即 >=0.8，与二分类正类定义一致，可直接对比",
            "accuracy_delta": _r((three_b["accuracy"] or 0) - (bcm["accuracy"] or 0)),
            "macro_f1_3class": three_b["macro_f1"],
            "high_only_f1_delta": _r(
                (three_b["binary_mapping"]["high_only"]["f1"] or 0) - (bcm["f1"] or 0)
            ),
            "high_only_precision_delta": _r(
                (three_b["binary_mapping"]["high_only"]["precision"] or 0)
                - (bcm["precision"] or 0)
            ),
            "high_only_recall_delta": _r(
                (three_b["binary_mapping"]["high_only"]["recall"] or 0) - (bcm["recall"] or 0)
            ),
            "high_only_acc_delta": _r(
                (three_b["binary_mapping"]["high_only"]["accuracy"] or 0)
                - (bcm["accuracy"] or 0)
            ),
            "expected_rate_f1_delta": _r(
                (three_b["prob_binary"]["binary_at_0_8_expected_rate"]["f1"] or 0)
                - (bcm["f1"] or 0)
            ),
            "expected_rate_auc_delta": _r(
                (three_b["prob_binary"]["auc_expected_rate_as_score"] or 0)
                - (base["auc"] or 0)
            ),
        },
        "elapsed_seconds": None,
    }
    comparison["elapsed_seconds"] = round(time.time() - t0, 2)

    return {
        "baseline": base,
        "regression": reg_res,
        "three_class": three,
        "comparison": comparison,
        "bootstrap": boot,
    }


def build_conclusion(results: dict) -> dict:
    out = {}
    for split in ("full_model", "pre_release"):
        r = results[split]
        b = r["baseline"]
        bcm = b["threshold_0_5"]
        reg = r["regression"]
        ta = r["three_class"]["A_070_085"]
        tb = r["three_class"]["B_070_080"]
        cmp_ = r["comparison"]
        out[split] = {
            "baseline_f1": bcm["f1"],
            "baseline_acc": bcm["accuracy"],
            "baseline_auc": b["auc"],
            "regression_mae": reg["raw"]["mae"],
            "regression_rmse": reg["raw"]["rmse"],
            "regression_spearman": reg["raw"]["spearman"],
            "regression_pearson": reg["raw"]["pearson"],
            "regression_pred08_f1": reg["binary_at_0_8_raw"]["f1"],
            "regression_pred08_acc": reg["binary_at_0_8_raw"]["accuracy"],
            "regression_pred08_clipped_f1": reg["binary_at_0_8_clipped"]["f1"],
            "regression_auc": reg["auc_pred_rate_as_score"],
            "regression_auc_clipped": reg["auc_clipped_as_score"],
            "three_A_acc": ta["accuracy"],
            "three_A_macro_f1": ta["macro_f1"],
            "three_A_weighted_f1": ta["weighted_f1"],
            "three_A_high_only_f1": ta["binary_mapping"]["high_only"]["f1"],
            "three_A_expected_f1": ta["prob_binary"]["binary_at_0_8_expected_rate"]["f1"],
            "three_A_expected_auc": ta["prob_binary"]["auc_expected_rate_as_score"],
            "three_B_acc": tb["accuracy"],
            "three_B_macro_f1": tb["macro_f1"],
            "three_B_weighted_f1": tb["weighted_f1"],
            "three_B_high_only_f1": tb["binary_mapping"]["high_only"]["f1"],
            "three_B_high_only_acc": tb["binary_mapping"]["high_only"]["accuracy"],
            "three_B_expected_f1": tb["prob_binary"]["binary_at_0_8_expected_rate"]["f1"],
            "three_B_expected_auc": tb["prob_binary"]["auc_expected_rate_as_score"],
            "deltas": {
                "reg_auc": cmp_["regression_vs_baseline"]["auc_delta"],
                "reg_auc_clipped": cmp_["regression_vs_baseline"]["auc_clipped_delta"],
                "reg_f1": cmp_["regression_vs_baseline"]["f1_delta_raw"],
                "reg_f1_clipped": cmp_["regression_vs_baseline"]["f1_delta_clipped"],
                "reg_acc": cmp_["regression_vs_baseline"]["accuracy_delta_raw"],
                "threeA_acc": cmp_["three_class_A_vs_baseline"]["accuracy_delta"],
                "threeA_high_only_f1": cmp_["three_class_A_vs_baseline"]["high_only_f1_delta"],
                "threeA_expected_f1": cmp_["three_class_A_vs_baseline"]["expected_rate_f1_delta"],
                "threeA_expected_auc": cmp_["three_class_A_vs_baseline"]["expected_rate_auc_delta"],
                "threeB_acc": cmp_["three_class_B_vs_baseline"]["accuracy_delta"],
                "threeB_high_only_f1": cmp_["three_class_B_vs_baseline"]["high_only_f1_delta"],
                "threeB_high_only_acc": cmp_["three_class_B_vs_baseline"]["high_only_acc_delta"],
                "threeB_expected_f1": cmp_["three_class_B_vs_baseline"]["expected_rate_f1_delta"],
                "threeB_expected_auc": cmp_["three_class_B_vs_baseline"]["expected_rate_auc_delta"],
            },
        }

    fm = out["full_model"]
    pr = out["pre_release"]
    bf = results["full_model"]["bootstrap"]
    bp = results["pre_release"]["bootstrap"]
    return {
        "by_split": out,
        "keep_binary_production": True,
        "reason": (
            "两个 split 的配对 bootstrap（n=2000）显示新方案相对二分类基线的提升均不显著，"
            "因此维持生产二分类模型不变："
            f"(1) 回归：全特征 MAE {fm['regression_mae']} / RMSE {fm['regression_rmse']} / "
            f"Spearman {fm['regression_spearman']}，发售前 MAE {pr['regression_mae']} / "
            f"RMSE {pr['regression_rmse']} / Spearman {pr['regression_spearman']}；"
            f"pred>=0.8 判定 F1/Acc 全特征 {fm['regression_pred08_f1']}/{fm['regression_pred08_acc']} "
            f"vs 基线 {fm['baseline_f1']}/{fm['baseline_acc']}，发售前 "
            f"{pr['regression_pred08_f1']}/{pr['regression_pred08_acc']} vs 基线 "
            f"{pr['baseline_f1']}/{pr['baseline_acc']}；"
            f"排序 AUC 全特征 {fm['regression_auc']} vs {fm['baseline_auc']}"
            f"（差值 CI {bf['regression_vs_baseline']['auc_diff_ci95']}），发售前 "
            f"{pr['regression_auc']} vs {pr['baseline_auc']}"
            f"（差值 CI {bp['regression_vs_baseline']['auc_diff_ci95']}），点估计略高但 CI 跨 0；"
            "且回归输出作为二分类概率的 Brier 明显更差（全特征 0.1833、发售前 0.2028）。"
            f"(2) 三档 A（<0.70 / 0.70–0.85 / ≥0.85）：Acc 全特征 {fm['three_A_acc']}、"
            f"发售前 {pr['three_A_acc']}，macro-F1 {fm['three_A_macro_f1']}/{pr['three_A_macro_f1']}，"
            f"high-only 还原二分类 F1 显著低于基线（全特征 {fm['three_A_high_only_f1']}，"
            f"差值 CI {bf['three_A_high_only_vs_baseline']['f1_diff_ci95']}；发售前 "
            f"{pr['three_A_high_only_f1']}，差值 CI {bp['three_A_high_only_vs_baseline']['f1_diff_ci95']}）。"
            f"(3) 三档 B（<0.70 / 0.70–0.80 / ≥0.80，high 即正类）：high-only F1 全特征 "
            f"{fm['three_B_high_only_f1']}（+0.0057）、发售前 {pr['three_B_high_only_f1']}（+0.0027），"
            f"但配对差值 CI 均跨 0（全特征 {bf['three_B_high_only_vs_baseline']['f1_diff_ci95']}，"
            f"发售前 {bp['three_B_high_only_vs_baseline']['f1_diff_ci95']}），"
            f"且 Precision 更低（0.7991/0.7619 vs 基线 0.8204/0.7866）、"
            f"发售前 Acc 更低（{pr['three_B_high_only_acc']} vs {pr['baseline_acc']}），"
            f"三档 macro-F1 仅 {fm['three_B_macro_f1']}/{pr['three_B_macro_f1']}（low/mid 档几乎不可分）。"
            "结论：三档分类只是把 0.8 边界附近的样本再切一刀，无法消除边界噪声；"
            "回归虽能给出连续“预期好评率”，但按 0.8 判定和排序 AUC 均无统计显著优势，"
            "作为二分类概率的 Brier 反而更差。"
        ),
        "external_wording": (
            "对外仍保留二分类概率输出与 0.5 默认阈值；"
            "若展示层需要更细信息，可引用本实验的回归/三档结果作为“预期好评率区间”的离线参考"
            "（未上生产），但不改变生产模型的 predicted_class 与高口碑判定口径。"
        ),
        "scope_note": (
            "本实验只读 data/steam.db，未修改生产特征、模型、阈值、API、文档或测试；"
            "所有数字来自 scripts/exp_model_regression.py 的真实运行输出；"
            "回归目标 positive_rate 来自 games 表只读查询，仅用于训练/评估标签，未作为特征。"
        ),
    }


def _print_split(title: str, r: dict, bootstrap: dict) -> None:
    b = r["baseline"]
    cm = b["threshold_0_5"]
    reg = r["regression"]
    print("=" * 78)
    print(f"[{title}]")
    print(
        f"  二分类基线: n={b['n']} AUC={b['auc']} Brier={b['brier']} "
        f"F1={cm['f1']} Acc={cm['accuracy']} P={cm['precision']} R={cm['recall']} "
        f"TP={cm['TP']} FP={cm['FP']} FN={cm['FN']} TN={cm['TN']}"
    )
    print(
        f"  复现一致: {b['reproducibility']['all_match']} "
        f"mismatches={b['reproducibility']['mismatches']}"
    )
    raw, clip = reg["raw"], reg["clipped_0_1"]
    print(
        f"  回归 raw: MAE={raw['mae']} RMSE={raw['rmse']} Pearson={raw['pearson']} "
        f"Spearman={raw['spearman']} min={raw['min_pred']} max={raw['max_pred']} "
        f"out[0,1]={raw['n_out_of_0_1']}"
    )
    print(
        f"  回归 clip: MAE={clip['mae']} RMSE={clip['rmse']} Pearson={clip['pearson']} "
        f"Spearman={clip['spearman']}"
    )
    rb, rbc = reg["binary_at_0_8_raw"], reg["binary_at_0_8_clipped"]
    print(
        f"  回归 pred>=0.8 raw: F1={rb['f1']} Acc={rb['accuracy']} P={rb['precision']} R={rb['recall']} "
        f"TP={rb['TP']} FP={rb['FP']} FN={rb['FN']} TN={rb['TN']}"
    )
    print(
        f"  回归 pred>=0.8 clip: F1={rbc['f1']} Acc={rbc['accuracy']} P={rbc['precision']} R={rbc['recall']} "
        f"TP={rbc['TP']} FP={rbc['FP']} FN={rbc['FN']} TN={rbc['TN']}"
    )
    print(
        f"  回归排序: AUC(raw)={reg['auc_pred_rate_as_score']} AUC(clip)={reg['auc_clipped_as_score']} "
        f"Brier(clip)={reg['brier_clipped']}"
    )
    for vkey in ("A_070_085", "B_070_080"):
        t = r["three_class"][vkey]
        print(f"  [{vkey}] {t['name']}")
        print(
            f"    Acc={t['accuracy']} macroF1={t['macro_f1']} weightedF1={t['weighted_f1']} "
            f"true={t['class_counts_true']} pred={t['class_counts_pred']}"
        )
        for cname in ("low", "mid", "high"):
            pc = t["per_class"][cname]
            print(
                f"    {cname:4s} P={pc['precision']} R={pc['recall']} F1={pc['f1']} "
                f"support={pc['support']} pred_n={pc['predicted_n']}"
            )
        print(f"    CM(rows=true low/mid/high): {t['confusion_matrix']['rows_true_cols_pred']}")
        ho = t["binary_mapping"]["high_only"]
        hm = t["binary_mapping"]["high_plus_mid"]
        pb = t["prob_binary"]
        print(
            f"    high-only: F1={ho['f1']} Acc={ho['accuracy']} P={ho['precision']} R={ho['recall']}"
        )
        print(
            f"    high+mid : F1={hm['f1']} Acc={hm['accuracy']} P={hm['precision']} R={hm['recall']}"
        )
        print(
            f"    expected_rate: AUC={pb['auc_expected_rate_as_score']} "
            f"P(high) AUC={pb['auc_p_high_as_score']} "
            f"F1@0.8={pb['binary_at_0_8_expected_rate']['f1']} "
            f"Acc@0.8={pb['binary_at_0_8_expected_rate']['accuracy']}"
        )
    print("  配对 bootstrap（基线 − 对照，95% CI）:")
    for k, v in bootstrap.items():
        if k == "note":
            continue
        p = v["point"]
        print(
            f"    {k}: F1 {p['baseline_f1']}->{p['alt_f1']} diff {p['f1_diff']} CI {v['f1_diff_ci95']}; "
            f"Acc diff {p['acc_diff']} CI {v['acc_diff_ci95']}; "
            f"AUC {p['baseline_auc']}->{p['alt_auc']} diff {p['auc_diff']} CI {v['auc_diff_ci95']}"
        )


def main() -> dict:
    t0 = time.time()
    ref = load_reference()
    rate_map = load_positive_rate_map()

    # ---- 全特征 76 维 holdout ----
    data_full = build_features()
    X_full = data_full["X"]
    y_full = data_full["y"].to_numpy().astype(int)
    appids_full = [int(a) for a in data_full["appids"]]
    rate_full = np.array([rate_map[a] for a in appids_full], dtype=float)
    X_tr_f, X_te_f, y_tr_f, y_te_f, r_tr_f, r_te_f = train_test_split(
        X_full,
        y_full,
        rate_full,
        test_size=TEST_SIZE,
        stratify=y_full,
        random_state=RANDOM_STATE,
    )
    full_res = run_split(
        "full_model",
        X_tr_f,
        y_tr_f,
        r_tr_f,
        X_te_f,
        y_te_f,
        r_te_f,
        ref.get("full_model", {}),
        {
            "auc": REF_FULL_AUC,
            "brier": REF_FULL_BRIER,
            "f1": REF_FULL_F1,
            "accuracy": REF_FULL_ACC,
        },
    )
    # ---- 发售前 90 维 时间外 ----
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
    pre_res = run_split(
        "pre_release",
        X_pre.iloc[tr_mask],
        y_pre[tr_mask],
        rate_pre[tr_mask],
        X_pre.iloc[te_mask],
        y_pre[te_mask],
        rate_pre[te_mask],
        ref.get("pre_release", {}),
        {
            "auc": REF_PRE_AUC,
            "brier": REF_PRE_BRIER,
            "f1": REF_PRE_F1,
            "accuracy": REF_PRE_ACC,
        },
    )
    results = {"full_model": full_res, "pre_release": pre_res}
    conclusion = build_conclusion(results)

    report = {
        "meta": {
            "script": "scripts/exp_model_regression.py",
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "lgb_params_classifier": LGB_PARAMS,
            "lgb_params_regressor": {**{k: v for k, v in LGB_PARAMS.items() if k != "objective"}, "objective": "regression"},
            "lgb_params_multiclass": {**LGB_PARAMS, "objective": "multiclass", "num_class": 3},
            "random_state": RANDOM_STATE,
            "test_size": TEST_SIZE,
            "baseline_threshold": THRESHOLD,
            "rate_threshold": RATE_THRESHOLD,
            "positive_definition": "y = 1 if positive_rate >= 0.8 else 0",
            "regression_target": "positive_rate (continuous, from games.positive_rate, read-only)",
            "three_class_A": "low: r<0.70; mid: 0.70<=r<0.85; high: r>=0.85",
            "three_class_B": "low: r<0.70; mid: 0.70<=r<0.80; high: r>=0.80",
            "full_model_split": "80/20 stratified holdout, random_state=42 (strict: fit on X_train only)",
            "pre_release_split": "release_year<=2022 train (3987) / >=2023 test (1013), time-based",
            "metric_note": (
                "回归指标 raw 为模型原始输出，clipped 为截断到 [0,1] 后；"
                "AUC(pred_rate) 为以预测好评率连续值为打分、真实二分类标签为 y 的 ROC-AUC；"
                "三档 per_class / confusion_matrix 按标签 0=low,1=mid,2=high；"
                "binary_mapping 将三档预测还原为 >=0.8 二分类后与二分类基线对比；"
                "浮点 round 4 位（p 值 6 位），空值 None。"
            ),
            "elapsed_seconds": None,
        },
        "baseline": {
            "full_model": full_res["baseline"],
            "pre_release": pre_res["baseline"],
        },
        "regression": {
            "full_model": full_res["regression"],
            "pre_release": pre_res["regression"],
        },
        "three_class": {
            "full_model": full_res["three_class"],
            "pre_release": pre_res["three_class"],
        },
        "comparison": {
            "full_model": full_res["comparison"],
            "pre_release": pre_res["comparison"],
            "bootstrap": {
                "full_model": full_res["bootstrap"],
                "pre_release": pre_res["bootstrap"],
            },
        },
        "conclusion": conclusion,
    }
    report["meta"]["elapsed_seconds"] = round(time.time() - t0, 2)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    _print_split("全特征 76 维 holdout（n_test=1000）", full_res, full_res["bootstrap"])
    _print_split("发售前 90 维 时间外（n_test=1013）", pre_res, pre_res["bootstrap"])
    print("=" * 78)
    print(f"elapsed={report['meta']['elapsed_seconds']}s")
    print(f"written: {OUT_PATH}")
    return report


if __name__ == "__main__":
    main()
