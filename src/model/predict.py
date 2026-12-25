"""好评率预测推理：单游戏预测与指标读取。"""

from __future__ import annotations

import json
import threading
from pathlib import Path

import joblib

from src.model.features import (
    build_single_features,
    build_single_pre_release_features,
    default_db_path,
)

TOP_PREDICT_IMPORTANCE = 10
DECISION_THRESHOLD = 0.5

# 模型文件缓存：key=(绝对路径, mtime_ns, size)，文件更新自动失效；避免每次请求重复 joblib.load
_BUNDLE_CACHE: dict[tuple[str, int, int], dict] = {}
_BUNDLE_LOCK = threading.Lock()
_BUNDLE_CACHE_MAX = 16


def default_model_path() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "processed" / "model_positive_rate.joblib"


def default_pre_release_model_path() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "processed" / "model_pre_release.joblib"


def _metrics_path(model_path: Path) -> Path:
    return model_path.parent / "model_metrics.json"


def _load_bundle(model_path: str | Path | None, default_path: Path | None = None) -> dict:
    if model_path is not None:
        mpath = Path(model_path)
    else:
        mpath = default_path if default_path is not None else default_model_path()
    try:
        st = mpath.stat()
    except OSError:
        raise FileNotFoundError(f"模型文件不存在: {mpath}") from None
    if not mpath.is_file():
        raise FileNotFoundError(f"模型文件不存在: {mpath}")
    key = (str(mpath.resolve()), st.st_mtime_ns, st.st_size)
    with _BUNDLE_LOCK:
        cached = _BUNDLE_CACHE.get(key)
    if cached is not None:
        return cached
    bundle = joblib.load(mpath)
    with _BUNDLE_LOCK:
        if len(_BUNDLE_CACHE) >= _BUNDLE_CACHE_MAX:
            _BUNDLE_CACHE.clear()
        _BUNDLE_CACHE[key] = bundle
    return bundle


def predict_positive_rate(appid, db_path=None, model_path=None) -> dict | None:
    """预测单款游戏的好评率档位；appid 不存在返回 None。

    返回 probability 为「成为高口碑（好评率 >= 0.8，即 threshold）」的概率；
    predicted_class / label 按 DECISION_THRESHOLD（0.5）判定：>= 0.5 为高口碑、否则一般。
    """
    bundle = _load_bundle(model_path)
    appid = int(appid)

    info = build_single_features(
        appid,
        top_genres=bundle["top_genres"],
        top_tags=bundle["top_tags"],
        feature_names=bundle["feature_names"],
        db_path=db_path if db_path is not None else default_db_path(),
    )
    if info is None:
        return None

    model = bundle["model"]
    proba = float(model.predict_proba(info["features"])[:, 1][0])
    proba = round(proba, 4)
    predicted_class = 1 if proba >= DECISION_THRESHOLD else 0

    importance = [dict(it) for it in bundle.get("feature_importance", [])[:TOP_PREDICT_IMPORTANCE]]
    total = sum(it["importance"] for it in importance)
    if importance and total > 0:
        for it in importance:
            it["importance"] = round(it["importance"] / total, 4)
        diff = round(1.0 - sum(it["importance"] for it in importance), 4)
        if diff != 0:
            importance[0]["importance"] = round(importance[0]["importance"] + diff, 4)

    return {
        "appid": appid,
        "name": info["name"],
        "probability": proba,
        "threshold": float(bundle.get("positive_threshold", 0.8)),
        "decision_threshold": DECISION_THRESHOLD,
        "label": "高口碑" if predicted_class == 1 else "一般",
        "predicted_class": predicted_class,
        "feature_importance": importance,
    }


def predict_pre_release(appid, db_path=None, model_path=None) -> dict | None:
    """仅用发售前信息预测单款游戏口碑；appid 不存在返回 None。"""
    bundle = _load_bundle(model_path, default_path=default_pre_release_model_path())
    appid = int(appid)

    info = build_single_pre_release_features(
        appid,
        top_genres=bundle["top_genres"],
        top_tags=bundle["top_tags"],
        top_categories=bundle.get("top_categories", []),
        feature_names=bundle["feature_names"],
        db_path=db_path if db_path is not None else default_db_path(),
    )
    if info is None:
        return None

    model = bundle["model"]
    proba = float(model.predict_proba(info["features"])[:, 1][0])
    proba = round(proba, 4)
    predicted_class = 1 if proba >= DECISION_THRESHOLD else 0

    return {
        "appid": appid,
        "name": info["name"],
        "probability": proba,
        "threshold": float(bundle.get("positive_threshold", 0.8)),
        "decision_threshold": DECISION_THRESHOLD,
        "label": "高口碑" if predicted_class == 1 else "一般",
        "predicted_class": predicted_class,
    }


def get_model_metrics(model_path=None) -> dict:
    """读取训练指标 json。"""
    mpath = Path(model_path) if model_path is not None else default_model_path()
    metrics_path = _metrics_path(mpath)
    if not metrics_path.is_file():
        raise FileNotFoundError(f"指标文件不存在: {metrics_path}")
    with open(metrics_path, "r", encoding="utf-8") as f:
        return json.load(f)


if __name__ == "__main__":
    print("== appid 730 ==")
    print(json.dumps(predict_positive_rate(730), ensure_ascii=False, indent=2))
    print("== appid 570 ==")
    print(json.dumps(predict_positive_rate(570), ensure_ascii=False, indent=2))
    print("== 不存在的 appid 99999999 ==")
    print(predict_positive_rate(99999999))
    print("== 模型缺失时 ==")
    try:
        predict_positive_rate(730, model_path="data/processed/__not_exist__.joblib")
    except FileNotFoundError as e:
        print("FileNotFoundError:", e)
    print("== 发售前模型 appid 730 ==")
    print(json.dumps(predict_pre_release(730), ensure_ascii=False, indent=2))
    print("== get_model_metrics ==")
    print(json.dumps(get_model_metrics(), ensure_ascii=False, indent=2))
