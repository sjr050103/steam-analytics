"""模型概率校准与发售前模型分组可靠性评估。

用法（在仓库根目录执行）：
    D:/anaconda3/python.exe scripts/eval_model_calibration.py

只读 data/steam.db 与 data/processed/*.joblib，仅写出：
    data/processed/model_calibration.json

评估内容：
1. 全特征好评率模型（76 维）在 80/20 分层留出集上的校准：
   - strict_holdout：仅在 X_train 上重训 LGBM（与 train.py 同 split / 同参数），
     留出集完全不参与训练，是严格无泄漏的留出校准。
   - full_model_on_holdout：直接用 joblib 中的全量训练模型在留出集上打分，
     仅作“全量模型在留出集上的校准参考”（存在轻微信息泄漏）。
2. 发售前模型（90 维）时间外验证：<=2022 训练、>=2023 测试，重训 LGBM：
   - 整体校准指标 + 按 developer_history_count 分组（有历史 / 无历史）+ 按年份分组。

口径：
- 正类定义 y = 1 if positive_rate >= 0.8 else 0。
- brier = mean((p - y)^2)，越小越好。
- log_loss 为 sklearn 二分类对数损失，越小越好。
- ECE 为 10 等宽分箱 [0,0.1), ..., [0.9,1.0] 的加权平均 |mean_pred - actual_pos_rate|，
  权重为各箱样本占比；空箱保留 n=0，mean_pred / actual_pos_rate / gap 为 None。
- gap = mean_pred - actual_pos_rate（正值表示高估）。
- f1 / accuracy 以 0.5 为阈值；AUC 在单类别或样本不足时为 None。
- 所有浮点数值 round 到 4 位，缺失为 None。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import lightgbm as lgb
import numpy as np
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

from src.model.features import build_features, build_pre_release_features  # noqa: E402
from src.model.train import LGB_PARAMS, RANDOM_STATE, TEST_SIZE  # noqa: E402

PROCESSED = ROOT / "data" / "processed"
FULL_MODEL_PATH = PROCESSED / "model_positive_rate.joblib"
PRE_MODEL_PATH = PROCESSED / "model_pre_release.joblib"
OUT_PATH = PROCESSED / "model_calibration.json"

N_BINS = 10
YEAR_NOTE_THRESHOLD = 30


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


def calibration_bins(y_true: np.ndarray, proba: np.ndarray, n_bins: int = N_BINS) -> list[dict]:
    """10 等宽分箱统计，空箱保留 n=0。"""
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    # 右端点 1.0 归入最后一箱
    bin_idx = np.clip(np.floor(proba * n_bins).astype(int), 0, n_bins - 1)
    bins: list[dict] = []
    for i in range(n_bins):
        mask = bin_idx == i
        n = int(mask.sum())
        label = f"{edges[i]:.1f}-{edges[i + 1]:.1f}"
        if n == 0:
            bins.append(
                {
                    "bin": label,
                    "n": 0,
                    "mean_pred": None,
                    "actual_pos_rate": None,
                    "gap": None,
                }
            )
            continue
        mean_pred = float(proba[mask].mean())
        actual = float(y_true[mask].mean())
        bins.append(
            {
                "bin": label,
                "n": n,
                "mean_pred": _r(mean_pred),
                "actual_pos_rate": _r(actual),
                "gap": _r(mean_pred - actual),
            }
        )
    return bins


def expected_calibration_error(
    y_true: np.ndarray, proba: np.ndarray, n_bins: int = N_BINS
) -> float:
    """10 等宽箱加权平均 |mean_pred - actual|。"""
    n_total = len(y_true)
    if n_total == 0:
        return float("nan")
    bin_idx = np.clip(np.floor(proba * n_bins).astype(int), 0, n_bins - 1)
    ece = 0.0
    for i in range(n_bins):
        mask = bin_idx == i
        n = int(mask.sum())
        if n == 0:
            continue
        ece += (n / n_total) * abs(float(proba[mask].mean()) - float(y_true[mask].mean()))
    return float(ece)


def safe_auc(y_true: np.ndarray, proba: np.ndarray):
    if len(y_true) == 0 or len(np.unique(y_true)) < 2:
        return None
    return float(roc_auc_score(y_true, proba))


def safe_log_loss(y_true: np.ndarray, proba: np.ndarray):
    if len(y_true) == 0:
        return None
    return float(log_loss(y_true, np.clip(proba, 1e-15, 1 - 1e-15), labels=[0, 1]))


def calibration_metrics(y_true: np.ndarray, proba: np.ndarray, with_bins: bool = True) -> dict:
    n = int(len(y_true))
    if n == 0:
        out = {
            "n": 0,
            "positive_rate": None,
            "brier": None,
            "log_loss": None,
            "ece": None,
        }
        if with_bins:
            out["bins"] = calibration_bins(y_true, proba)
        return out
    out = {
        "n": n,
        "positive_rate": _r(float(np.mean(y_true))),
        "brier": _r(brier_score_loss(y_true, proba)),
        "log_loss": _r(safe_log_loss(y_true, proba)),
        "ece": _r(expected_calibration_error(y_true, proba)),
    }
    if with_bins:
        out["bins"] = calibration_bins(y_true, proba)
    return out


def group_metrics(y_true: np.ndarray, proba: np.ndarray) -> dict:
    """按 developer_history 分组用的精简指标。"""
    n = int(len(y_true))
    if n == 0:
        return {
            "n": 0,
            "auc": None,
            "f1": None,
            "accuracy": None,
            "positive_rate": None,
            "brier": None,
        }
    pred = (proba >= 0.5).astype(int)
    return {
        "n": n,
        "auc": _r(safe_auc(y_true, proba)),
        "f1": _r(f1_score(y_true, pred, zero_division=0)),
        "accuracy": _r(accuracy_score(y_true, pred)),
        "positive_rate": _r(float(np.mean(y_true))),
        "brier": _r(brier_score_loss(y_true, proba)),
    }


def evaluate_full_model() -> dict:
    """全特征模型：严格 holdout 与全量模型在 holdout 上的校准。"""
    data = build_features()
    X = data["X"]
    y = data["y"].to_numpy()

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=TEST_SIZE, stratify=y, random_state=RANDOM_STATE
    )

    # 严格 holdout：只在训练集上拟合
    strict_model = lgb.LGBMClassifier(**LGB_PARAMS)
    strict_model.fit(X_train, y_train)
    strict_proba = strict_model.predict_proba(X_test)[:, 1]
    strict_metrics = calibration_metrics(y_test, strict_proba, with_bins=True)
    strict_metrics["auc"] = _r(safe_auc(y_test, strict_proba))

    # 全量训练模型（bundle["model"]）在 holdout 上（仅作参考，有轻微泄漏）
    bundle = joblib.load(FULL_MODEL_PATH)
    full_model = bundle["model"]
    full_proba = full_model.predict_proba(X_test)[:, 1]
    full_metrics = calibration_metrics(y_test, full_proba, with_bins=True)
    full_metrics["auc"] = _r(safe_auc(y_test, full_proba))

    return {
        "n_train": int(len(y_train)),
        "n": int(len(y_test)),
        "target": "y = 1 if positive_rate >= 0.8 else 0",
        "positive_rate": _r(float(np.mean(y_test))),
        "strict_holdout": strict_metrics,
        "full_model_on_holdout": full_metrics,
        "note": (
            "strict_holdout 为仅在 X_train 上重训的 LGBM（与 train.py 同 split / 同参数），"
            "留出集未参与训练，是严格无泄漏的校准参考；"
            "full_model_on_holdout 为 joblib 中的全量训练模型（已在全部 5000 样本上拟合）"
            "在留出集上的打分，存在轻微信息泄漏，仅作“全量模型在留出集上的校准参考”。"
        ),
    }


def evaluate_pre_release_temporal() -> dict:
    """发售前模型：<=2022 训练、>=2023 测试，含分组可靠性。"""
    data = build_pre_release_features()
    X = data["X"]
    y = data["y"].to_numpy()
    release_years = data["release_years"]

    years = np.array(
        [yr if yr is not None else -10**6 for yr in release_years], dtype=int
    )
    tr_mask = years <= 2022
    te_mask = years >= 2023

    model = lgb.LGBMClassifier(**LGB_PARAMS)
    model.fit(X.iloc[tr_mask], y[tr_mask])
    proba = model.predict_proba(X.iloc[te_mask])[:, 1]
    y_test = y[te_mask]

    temporal = calibration_metrics(y_test, proba, with_bins=True)
    pred = (proba >= 0.5).astype(int)
    temporal["auc"] = _r(safe_auc(y_test, proba))
    temporal["f1"] = _r(f1_score(y_test, pred, zero_division=0))
    temporal["accuracy"] = _r(accuracy_score(y_test, pred))
    temporal["train_n"] = int(tr_mask.sum())
    temporal["test_n"] = int(te_mask.sum())

    # 按 developer_history_count 分组（>0 为有历史，==0 为无历史）
    hist_col = "developer_history_count"
    if hist_col not in X.columns:
        raise KeyError(f"缺少特征列: {hist_col}")
    hist_all = X[hist_col].to_numpy()
    hist_test = hist_all[te_mask]
    has_mask = hist_test > 0
    no_mask = ~has_mask
    temporal["by_developer_history"] = {
        "has_history": group_metrics(y_test[has_mask], proba[has_mask]),
        "no_history": group_metrics(y_test[no_mask], proba[no_mask]),
        "note": (
            "按特征列 developer_history_count 分组：>0 为 has_history，==0 为 no_history；"
            "无历史样本的预测主要依赖全站历史均值与发售前属性。"
        ),
    }

    # 按年份分组（测试集 2023-2026）
    test_years = years[te_mask]
    by_year: dict[str, dict] = {}
    for yr in (2023, 2024, 2025, 2026):
        ymask = test_years == yr
        n = int(ymask.sum())
        if n == 0:
            by_year[str(yr)] = {"n": 0, "auc": None, "note": "无样本"}
            continue
        auc = _r(safe_auc(y_test[ymask], proba[ymask]))
        entry = {
            "n": n,
            "auc": auc,
            "positive_rate": _r(float(np.mean(y_test[ymask]))),
            "brier": _r(brier_score_loss(y_test[ymask], proba[ymask])),
        }
        if n < YEAR_NOTE_THRESHOLD:
            entry["note"] = f"n={n} < {YEAR_NOTE_THRESHOLD}，样本少，指标波动大，仅供参考"
        by_year[str(yr)] = entry
    temporal["by_year"] = by_year
    temporal["note"] = (
        "时间外验证：<=2022 样本重训 LGBM（LGB_PARAMS），>=2023 样本测试；"
        "by_year 中 n<30 的年份（如 2026）样本很少，AUC 仅供参考。"
    )
    return {
        "model": "lightgbm_pre_release",
        "train_years": "<=2022",
        "test_years": ">=2023",
        "temporal_2023": temporal,
    }


def build_report() -> dict:
    return {
        "note": (
            "概率校准与发售前模型分组可靠性评估。正类 y = 1 if positive_rate >= 0.8 else 0；"
            "ECE 为 10 等宽分箱（0.0-0.1 ... 0.9-1.0）加权平均 |mean_pred - actual_pos_rate|，"
            "权重为各箱样本占比，空箱保留 n=0 且 mean_pred/actual_pos_rate/gap 为 None；"
            "gap = mean_pred - actual_pos_rate（正值表示高估）；brier 与 log_loss 越小越好；"
            "f1/accuracy 阈值 0.5；AUC 在单类别或空组时为 None；数值 round 4 位。"
        ),
        "full_model": evaluate_full_model(),
        "pre_release": evaluate_pre_release_temporal(),
    }


def _print_summary(report: dict) -> None:
    fm = report["full_model"]
    print("=" * 64)
    print("全特征模型（76 维）留出集校准")
    print(f"  n_test={fm['n']}  positive_rate={fm['positive_rate']}")
    for key, label in (
        ("strict_holdout", "严格 holdout（仅 X_train 重训）"),
        ("full_model_on_holdout", "全量模型在 holdout 上（参考）"),
    ):
        m = fm[key]
        print(
            f"  [{label}] auc={m['auc']} brier={m['brier']} "
            f"log_loss={m['log_loss']} ece={m['ece']}"
        )

    t = report["pre_release"]["temporal_2023"]
    print("=" * 64)
    print("发售前模型（90 维）时间外验证：<=2022 训练 / >=2023 测试")
    print(
        f"  train_n={t['train_n']} test_n={t['test_n']} auc={t['auc']} "
        f"f1={t['f1']} acc={t['accuracy']}"
    )
    print(f"  brier={t['brier']} log_loss={t['log_loss']} ece={t['ece']}")
    print("  按开发商历史分组：")
    for key, label in (("has_history", "有历史"), ("no_history", "无历史")):
        g = t["by_developer_history"][key]
        print(
            f"    {label}: n={g['n']} auc={g['auc']} f1={g['f1']} "
            f"acc={g['accuracy']} pos_rate={g['positive_rate']} brier={g['brier']}"
        )
    print("  按年份分组：")
    for yr, g in t["by_year"].items():
        print(f"    {yr}: n={g['n']} auc={g['auc']} {g.get('note', '')}".rstrip())
    print("=" * 64)


def main() -> dict:
    report = build_report()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    _print_summary(report)
    print(f"written: {OUT_PATH}")
    return report


if __name__ == "__main__":
    main()
