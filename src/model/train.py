"""好评率预测模型训练（LightGBM）。

- 5 折分层交叉验证 + 80/20 分层留出，random_state=42
- 模型存 data/processed/model_positive_rate.joblib
- 指标存 data/processed/model_metrics.json
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import joblib
import lightgbm as lgb
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score
from sklearn.model_selection import StratifiedKFold, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from src.model.features import (
    build_features,
    build_pre_release_features,
    compute_pre_release_top_lists,
    compute_top_lists,
)

RANDOM_STATE = 42
N_FOLDS = 5
TEST_SIZE = 0.2
TOP_IMPORTANCE = 15

LGB_PARAMS = {
    "objective": "binary",
    "n_estimators": 500,
    "learning_rate": 0.03,
    "num_leaves": 31,
    "max_depth": -1,
    "min_child_samples": 20,
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.8,
    "reg_lambda": 1.0,
    "random_state": RANDOM_STATE,
    "n_jobs": -1,
    "verbose": -1,
}


def default_model_path() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "processed" / "model_positive_rate.joblib"


def _metrics_path(model_path: Path) -> Path:
    return model_path.parent / "model_metrics.json"


def _evaluate(model: lgb.LGBMClassifier, X, y) -> dict:
    proba = model.predict_proba(X)[:, 1]
    pred = (proba >= 0.5).astype(int)
    return {
        "auc": float(roc_auc_score(y, proba)),
        "f1": float(f1_score(y, pred)),
        "accuracy": float(accuracy_score(y, pred)),
    }


def _normalize_importance(names: list[str], importances: np.ndarray, top: int) -> list[dict]:
    imp = np.asarray(importances, dtype=float)
    total = float(imp.sum())
    if total <= 0:
        imp = np.ones_like(imp)
        total = float(imp.sum())
    imp = imp / total
    order = sorted(range(len(names)), key=lambda i: (-imp[i], names[i]))[:top]
    items = [{"feature": str(names[i]), "importance": round(float(imp[i]), 4)} for i in order]
    # 修正四舍五入误差，使总和为 1
    diff = round(1.0 - sum(it["importance"] for it in items), 4)
    if items and diff != 0:
        items[0]["importance"] = round(items[0]["importance"] + diff, 4)
    return items


def train(db_path=None, model_path=None) -> dict:
    """训练并保存模型，返回指标 dict（同时写入 metrics json）。"""
    t0 = time.time()
    mpath = Path(model_path) if model_path is not None else default_model_path()
    mpath.parent.mkdir(parents=True, exist_ok=True)

    data = build_features(db_path)
    X = data["X"]
    y = data["y"].to_numpy()
    feature_names = list(X.columns)

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=TEST_SIZE, stratify=y, random_state=RANDOM_STATE
    )

    # 5 折分层交叉验证（在训练集上，留出集完全不参与）
    skf = StratifiedKFold(n_splits=N_FOLDS, shuffle=True, random_state=RANDOM_STATE)
    aucs, f1s, accs = [], [], []
    for tr_idx, va_idx in skf.split(X_train, y_train):
        fold_model = lgb.LGBMClassifier(**LGB_PARAMS)
        fold_model.fit(X_train.iloc[tr_idx], y_train[tr_idx])
        m = _evaluate(fold_model, X_train.iloc[va_idx], y_train[va_idx])
        aucs.append(m["auc"])
        f1s.append(m["f1"])
        accs.append(m["accuracy"])

    # 80/20 分层留出评估
    hold_model = lgb.LGBMClassifier(**LGB_PARAMS)
    hold_model.fit(X_train, y_train)
    holdout_raw = _evaluate(hold_model, X_test, y_test)

    # 全量重训作为最终模型
    final_model = lgb.LGBMClassifier(**LGB_PARAMS)
    final_model.fit(X, y)

    importance = _normalize_importance(feature_names, final_model.feature_importances_, TOP_IMPORTANCE)

    metrics = {
        "model": "lightgbm",
        "n_samples": int(len(X)),
        "n_features": int(X.shape[1]),
        "positive_ratio": round(float(np.mean(y)), 4),
        "cv": {
            "folds": N_FOLDS,
            "auc_mean": round(float(np.mean(aucs)), 4),
            "auc_std": round(float(np.std(aucs)), 4),
            "f1_mean": round(float(np.mean(f1s)), 4),
            "f1_std": round(float(np.std(f1s)), 4),
            "accuracy_mean": round(float(np.mean(accs)), 4),
        },
        "holdout": {
            "auc": round(holdout_raw["auc"], 4),
            "f1": round(holdout_raw["f1"], 4),
            "accuracy": round(holdout_raw["accuracy"], 4),
        },
        "feature_importance": importance,
    }

    top_genres, top_tags = compute_top_lists(db_path)
    bundle = {
        "model": final_model,
        "feature_names": feature_names,
        "top_genres": top_genres,
        "top_tags": top_tags,
        "feature_importance": importance,
        "metrics": metrics,
        "positive_threshold": 0.8,
        "elapsed_seconds": round(time.time() - t0, 2),
    }
    joblib.dump(bundle, mpath)
    with open(_metrics_path(mpath), "w", encoding="utf-8") as f:
        json.dump(metrics, f, ensure_ascii=False, indent=2)
    return metrics


def default_pre_release_model_path() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "processed" / "model_pre_release.joblib"


def _rounded(m: dict) -> dict:
    return {
        "auc": round(float(m["auc"]), 4),
        "f1": round(float(m["f1"]), 4),
        "accuracy": round(float(m["accuracy"]), 4),
    }


def _cv_evaluate(model_factory, X, y) -> dict:
    skf = StratifiedKFold(n_splits=N_FOLDS, shuffle=True, random_state=RANDOM_STATE)
    aucs, f1s, accs = [], [], []
    for tr_idx, va_idx in skf.split(X, y):
        fold_model = model_factory()
        fold_model.fit(X.iloc[tr_idx], y[tr_idx])
        m = _evaluate(fold_model, X.iloc[va_idx], y[va_idx])
        aucs.append(m["auc"])
        f1s.append(m["f1"])
        accs.append(m["accuracy"])
    return {
        "auc_mean": round(float(np.mean(aucs)), 4),
        "auc_std": round(float(np.std(aucs)), 4),
        "f1_mean": round(float(np.mean(f1s)), 4),
        "f1_std": round(float(np.std(f1s)), 4),
        "accuracy_mean": round(float(np.mean(accs)), 4),
    }


def train_pre_release(db_path=None, model_path=None) -> dict:
    """训练发售前模型并写入 metrics 的 pre_release 键。"""
    t0 = time.time()
    mpath = (
        Path(model_path) if model_path is not None else default_pre_release_model_path()
    )
    mpath.parent.mkdir(parents=True, exist_ok=True)

    data = build_pre_release_features(db_path)
    X = data["X"]
    y = data["y"].to_numpy()
    release_years = data["release_years"]
    feature_names = list(X.columns)

    # 5 折分层交叉验证（全部样本）
    cv = _cv_evaluate(lambda: lgb.LGBMClassifier(**LGB_PARAMS), X, y)
    cv_metrics = {"folds": N_FOLDS, **cv}

    # 时间外验证：<=2022 训练，>=2023 测试
    years = np.array(
        [yr if yr is not None else -10**6 for yr in release_years], dtype=int
    )
    tr_mask = years <= 2022
    te_mask = years >= 2023
    temporal_model = lgb.LGBMClassifier(**LGB_PARAMS)
    temporal_model.fit(X.iloc[tr_mask], y[tr_mask])
    temporal_raw = _evaluate(temporal_model, X.iloc[te_mask], y[te_mask])
    temporal = {
        "train_n": int(tr_mask.sum()),
        "test_n": int(te_mask.sum()),
        **_rounded(temporal_raw),
    }

    # 滚动年份验证
    rolling: list[dict] = []
    for test_year in (2022, 2023, 2024, 2025):
        r_tr = years < test_year
        r_te = years == test_year
        n_tr, n_te = int(r_tr.sum()), int(r_te.sum())
        if n_te < 30:
            rolling.append(
                {
                    "test_year": test_year,
                    "train_n": n_tr,
                    "test_n": n_te,
                    "skipped": True,
                    "note": "test_n < 30，已跳过",
                }
            )
            continue
        r_model = lgb.LGBMClassifier(**LGB_PARAMS)
        r_model.fit(X.iloc[r_tr], y[r_tr])
        r_raw = _evaluate(r_model, X.iloc[r_te], y[r_te])
        rolling.append(
            {
                "test_year": test_year,
                "train_n": n_tr,
                "test_n": n_te,
                **_rounded(r_raw),
            }
        )

    # 模型对比（同一 5 折 CV）
    comparison = {
        "logistic_regression": _cv_evaluate(
            lambda: Pipeline(
                [
                    ("scaler", StandardScaler()),
                    ("lr", LogisticRegression(max_iter=2000)),
                ]
            ),
            X,
            y,
        ),
        "random_forest": _cv_evaluate(
            lambda: RandomForestClassifier(
                n_estimators=300, random_state=RANDOM_STATE, n_jobs=-1
            ),
            X,
            y,
        ),
        "lightgbm": cv,
    }

    # 全量重训作为最终模型
    final_model = lgb.LGBMClassifier(**LGB_PARAMS)
    final_model.fit(X, y)
    importance = _normalize_importance(
        feature_names, final_model.feature_importances_, TOP_IMPORTANCE
    )

    metrics = {
        "n_samples": int(len(X)),
        "n_features": int(X.shape[1]),
        "positive_ratio": round(float(np.mean(y)), 4),
        "cv": cv_metrics,
        "temporal_2023": temporal,
        "rolling": rolling,
        "model_comparison": comparison,
        "feature_importance": importance,
        "feature_names": feature_names,
    }

    top_genres, top_tags, top_categories = compute_pre_release_top_lists(db_path)
    bundle = {
        "model": final_model,
        "feature_names": feature_names,
        "top_genres": top_genres,
        "top_tags": top_tags,
        "top_categories": top_categories,
        "feature_importance": importance,
        "metrics": metrics,
        "positive_threshold": 0.8,
        "elapsed_seconds": round(time.time() - t0, 2),
    }
    joblib.dump(bundle, mpath)

    metrics_path = _metrics_path(mpath)
    existing: dict = {}
    if metrics_path.is_file():
        try:
            with open(metrics_path, "r", encoding="utf-8") as f:
                existing = json.load(f)
        except (json.JSONDecodeError, OSError):
            existing = {}
    existing["pre_release"] = metrics
    with open(metrics_path, "w", encoding="utf-8") as f:
        json.dump(existing, f, ensure_ascii=False, indent=2)
    return metrics


if __name__ == "__main__":
    t0 = time.time()
    result = train()
    pre_result = train_pre_release()
    combined = {**result, "pre_release": pre_result}
    print(json.dumps(combined, ensure_ascii=False, indent=2))
    print(f"elapsed: {time.time() - t0:.2f}s")
