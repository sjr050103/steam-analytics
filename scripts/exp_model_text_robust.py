"""文本特征（TF-IDF 500）收益稳健性复验（只做实验，不改生产代码）。

用法（仓库根目录执行）：
    D:/anaconda3/python.exe scripts/exp_model_text_robust.py

背景：scripts/exp_model_improve.py 发现全特征 76 维 + TF-IDF 500 在 random_state=42 的
单次 80/20 留出上 AUC 0.8325（+0.0078），但 tfidf_200 变差（-0.0064）、发售前时间外 split
也变差（-0.0088），疑似单次 split 噪声。本脚本复验：
1. 全特征模型（76 维 vs 76 + TF-IDF 500）：5 个不同随机种子的分层 80/20 split
   （42, 7, 2024, 123, 999），每个种子仅用该种子的训练集 fit TF-IDF，测试集只 transform，
   避免词表/权重泄漏。
2. 发售前模型（90 维 vs 90 + TF-IDF 500）：固定时间外 split（release_year<=2022 训练 /
   >=2023 测试），TF-IDF 仅用训练集 fit。

判定（全特征 5 种子）：>=4 个种子 AUC 提升 且 平均 AUC delta >= +0.005 且 平均 Brier delta <= 0
才视为稳健（robust=True）。

写出：data/processed/exp_model_text_robust.json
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
import scipy.sparse as sp
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.model.features import (  # noqa: E402
    build_features,
    build_pre_release_features,
)
from src.model.train import LGB_PARAMS, TEST_SIZE  # noqa: E402

DB_PATH = ROOT / "data" / "steam.db"
OUT_PATH = ROOT / "data" / "processed" / "exp_model_text_robust.json"

SPLIT_SEEDS = [42, 7, 2024, 123, 999]
TFIDF_KWARGS = dict(
    max_features=500,
    min_df=5,
    stop_words="english",
    sublinear_tf=True,
    token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z]+\b",
)


def _r(v, ndigits: int = 4):
    if v is None:
        return None
    x = float(v)
    if np.isnan(x) or np.isinf(x):
        return None
    return round(x, ndigits)


def eval_metrics(y_true: np.ndarray, proba: np.ndarray) -> dict:
    y_true = np.asarray(y_true).astype(int)
    proba = np.asarray(proba, dtype=float)
    return {
        "n": int(len(y_true)),
        "positive_rate": _r(float(np.mean(y_true))),
        "auc": _r(float(roc_auc_score(y_true, proba))),
        "brier": _r(float(brier_score_loss(y_true, proba))),
        "log_loss": _r(
            float(log_loss(y_true, np.clip(proba, 1e-15, 1 - 1e-15), labels=[0, 1]))
        ),
    }


def fit_proba(X_train, y_train, X_test) -> np.ndarray:
    model = lgb.LGBMClassifier(**LGB_PARAMS)
    model.fit(X_train, y_train)
    return model.predict_proba(X_test)[:, 1]


def fetch_about_map() -> dict[int, str]:
    conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    try:
        return {
            int(appid): ("" if about is None else str(about))
            for appid, about in conn.execute("SELECT appid, about_the_game FROM games")
        }
    finally:
        conn.close()


def tfidf_500_fit_apply(train_texts: list[str], test_texts: list[str]) -> tuple:
    vec = TfidfVectorizer(**TFIDF_KWARGS)
    Xtr = vec.fit_transform(train_texts).astype(np.float32)
    Xte = vec.transform(test_texts).astype(np.float32)
    return Xtr, Xte, int(Xtr.shape[1])


def hstack_dense(Xtr: pd.DataFrame, Xte: pd.DataFrame, Ttr, Tte):
    A = sp.hstack(
        [sp.csr_matrix(Xtr.to_numpy(dtype=np.float32)), Ttr], format="csr"
    )
    B = sp.hstack(
        [sp.csr_matrix(Xte.to_numpy(dtype=np.float32)), Tte], format="csr"
    )
    return A, B


def _delta(m: dict, b: dict) -> dict:
    return {
        "auc_delta": _r(m["auc"] - b["auc"]),
        "brier_delta": _r(m["brier"] - b["brier"]),
        "log_loss_delta": _r(m["log_loss"] - b["log_loss"]),
    }


def _agg(values: list[float]) -> dict:
    arr = np.asarray(values, dtype=float)
    return {"mean": _r(float(arr.mean())), "std": _r(float(arr.std()))}


def main() -> dict:
    t_total = time.time()
    result: dict = {
        "meta": {
            "script": "scripts/exp_model_text_robust.py",
            "lgb_params": LGB_PARAMS,
            "test_size": TEST_SIZE,
            "split_seeds": SPLIT_SEEDS,
            "positive_definition": "y = 1 if positive_rate >= 0.8 else 0",
            "tfidf_config": {
                "max_features": 500,
                "min_df": 5,
                "stop_words": "english",
                "sublinear_tf": True,
                "token_pattern": r"(?u)\b[a-zA-Z][a-zA-Z]+\b",
                "fit_on": "每个 split 的训练集单独 fit；测试集只 transform（无词表泄漏）",
            },
            "criteria": {
                "robust": "5 个 split 种子中 >=4 个 AUC delta > 0，且 mean_auc_delta >= +0.005，且 mean_brier_delta <= 0",
                "metrics": "AUC / Brier / log_loss，数字 round(4)",
            },
            "leakage_audit": (
                "已审阅 scripts/exp_model_improve.py 文本实验：TfidfVectorizer 仅在训练集 "
                "fit_transform，测试集仅 transform；texts 与特征矩阵按 records 顺序对齐；"
                "未发现标签/测试集词表泄漏，原脚本未修改。"
            ),
        }
    }

    about_map = fetch_about_map()

    # ------------------------------------------------------------------
    # 1. 全特征模型：5 个 split 种子，76 维 vs 76 + TF-IDF 500
    # ------------------------------------------------------------------
    print("=" * 72)
    print("[1] 全特征模型 76 维 vs 76+TF-IDF 500（5 个 split 种子）")
    data_full = build_features()
    X_full = data_full["X"]
    y_full = data_full["y"].to_numpy()
    appids_full = [int(a) for a in data_full["appids"]]
    texts_full = pd.Series(
        [about_map.get(a, "") or "" for a in appids_full], index=X_full.index
    )
    assert len(X_full) == len(texts_full)

    per_seed_full: dict[str, dict] = {}
    base_aucs, base_briers, base_lls = [], [], []
    tf_aucs, tf_briers, tf_lls = [], [], []
    d_aucs, d_briers, d_lls = [], [], []
    win_seeds = []

    for seed in SPLIT_SEEDS:
        t_seed = time.time()
        idx_tr, idx_te = train_test_split(
            np.arange(len(y_full)),
            test_size=TEST_SIZE,
            stratify=y_full,
            random_state=seed,
        )
        Xtr = X_full.iloc[idx_tr]
        Xte = X_full.iloc[idx_te]
        ytr, yte = y_full[idx_tr], y_full[idx_te]
        tr_texts = texts_full.iloc[idx_tr].tolist()
        te_texts = texts_full.iloc[idx_te].tolist()

        p_base = fit_proba(Xtr.to_numpy(dtype=np.float32), ytr, Xte.to_numpy(dtype=np.float32))
        m_base = eval_metrics(yte, p_base)

        Ttr, Tte, n_tf = tfidf_500_fit_apply(tr_texts, te_texts)
        A, B = hstack_dense(Xtr, Xte, Ttr, Tte)
        p_tf = fit_proba(A, ytr, B)
        m_tf = eval_metrics(yte, p_tf)

        delta = _delta(m_tf, m_base)
        per_seed_full[str(seed)] = {
            "n_train": int(len(ytr)),
            "n_test": int(len(yte)),
            "test_positive_rate": _r(float(np.mean(yte))),
            "tfidf_features": n_tf,
            "baseline": m_base,
            "with_tfidf_500": m_tf,
            "delta": delta,
            "elapsed_s": round(time.time() - t_seed, 2),
        }
        base_aucs.append(m_base["auc"]); base_briers.append(m_base["brier"]); base_lls.append(m_base["log_loss"])
        tf_aucs.append(m_tf["auc"]); tf_briers.append(m_tf["brier"]); tf_lls.append(m_tf["log_loss"])
        d_aucs.append(delta["auc_delta"]); d_briers.append(delta["brier_delta"]); d_lls.append(delta["log_loss_delta"])
        if delta["auc_delta"] > 0:
            win_seeds.append(seed)
        print(
            f"  seed={seed:4d} base auc={m_base['auc']:.4f} brier={m_base['brier']:.4f} "
            f"| tfidf auc={m_tf['auc']:.4f} brier={m_tf['brier']:.4f} "
            f"| dAUC={delta['auc_delta']:+.4f} dBrier={delta['brier_delta']:+.4f} "
            f"({per_seed_full[str(seed)]['elapsed_s']}s)"
        )

    mean_auc_delta = float(np.mean(d_aucs))
    mean_brier_delta = float(np.mean(d_briers))
    mean_ll_delta = float(np.mean(d_lls))
    robust = bool(
        len(win_seeds) >= 4 and mean_auc_delta >= 0.005 and mean_brier_delta <= 0
    )
    full_summary = {
        "n_seeds": len(SPLIT_SEEDS),
        "baseline_auc": _agg(base_aucs),
        "baseline_brier": _agg(base_briers),
        "baseline_log_loss": _agg(base_lls),
        "with_tfidf_500_auc": _agg(tf_aucs),
        "with_tfidf_500_brier": _agg(tf_briers),
        "with_tfidf_500_log_loss": _agg(tf_lls),
        "auc_delta": _agg(d_aucs),
        "brier_delta": _agg(d_briers),
        "log_loss_delta": _agg(d_lls),
        "mean_auc_delta": _r(mean_auc_delta),
        "mean_brier_delta": _r(mean_brier_delta),
        "mean_log_loss_delta": _r(mean_ll_delta),
        "win_seeds": win_seeds,
        "win_count": len(win_seeds),
        "win_ratio": f"{len(win_seeds)}/{len(SPLIT_SEEDS)}",
        "robust": robust,
    }
    result["full_model"] = {
        "n_features_base": int(X_full.shape[1]),
        "n_features_with_text": int(X_full.shape[1] + 500),
        "split": "80/20 stratified holdout，每 seed 独立切分并独立 fit TF-IDF",
        "per_seed": per_seed_full,
        "summary": full_summary,
    }

    # ------------------------------------------------------------------
    # 2. 发售前模型：时间外 split（<=2022 训练 / >=2023 测试），90 vs 90 + TF-IDF 500
    # ------------------------------------------------------------------
    print("=" * 72)
    print("[2] 发售前模型 90 维 vs 90+TF-IDF 500（时间外 <=2022 / >=2023）")
    t_pre = time.time()
    data_pre = build_pre_release_features()
    X_pre = data_pre["X"]
    y_pre = data_pre["y"].to_numpy()
    appids_pre = [int(a) for a in data_pre["appids"]]
    years_pre = np.array(
        [yr if yr is not None else -10**6 for yr in data_pre["release_years"]], dtype=int
    )
    tr_mask = years_pre <= 2022
    te_mask = years_pre >= 2023
    texts_pre = pd.Series(
        [about_map.get(a, "") or "" for a in appids_pre], index=X_pre.index
    )
    Xtr_pre = X_pre.iloc[tr_mask]
    Xte_pre = X_pre.iloc[te_mask]
    ytr_pre, yte_pre = y_pre[tr_mask], y_pre[te_mask]
    tr_texts_pre = texts_pre.iloc[tr_mask].tolist()
    te_texts_pre = texts_pre.iloc[te_mask].tolist()

    p_pre_base = fit_proba(
        Xtr_pre.to_numpy(dtype=np.float32), ytr_pre, Xte_pre.to_numpy(dtype=np.float32)
    )
    m_pre_base = eval_metrics(yte_pre, p_pre_base)
    Ttr_p, Tte_p, n_tf_p = tfidf_500_fit_apply(tr_texts_pre, te_texts_pre)
    A_p, B_p = hstack_dense(Xtr_pre, Xte_pre, Ttr_p, Tte_p)
    p_pre_tf = fit_proba(A_p, ytr_pre, B_p)
    m_pre_tf = eval_metrics(yte_pre, p_pre_tf)
    delta_pre = _delta(m_pre_tf, m_pre_base)
    result["pre_release_model"] = {
        "n_features_base": int(X_pre.shape[1]),
        "n_features_with_text": int(X_pre.shape[1] + n_tf_p),
        "split": "temporal: release_year<=2022 train / >=2023 test（固定 1 个 split）",
        "n_train": int(tr_mask.sum()),
        "n_test": int(te_mask.sum()),
        "test_positive_rate": _r(float(np.mean(yte_pre))),
        "baseline": m_pre_base,
        "with_tfidf_500": m_pre_tf,
        "delta": delta_pre,
        "elapsed_s": round(time.time() - t_pre, 2),
    }
    print(
        f"  base auc={m_pre_base['auc']:.4f} brier={m_pre_base['brier']:.4f} "
        f"| tfidf auc={m_pre_tf['auc']:.4f} brier={m_pre_tf['brier']:.4f} "
        f"| dAUC={delta_pre['auc_delta']:+.4f} dBrier={delta_pre['brier_delta']:+.4f} "
        f"({result['pre_release_model']['elapsed_s']}s)"
    )

    # ------------------------------------------------------------------
    # 3. 结论
    # ------------------------------------------------------------------
    if robust:
        rec = "集成"
        reason = (
            f"全特征 5 个 split 种子中 {len(win_seeds)}/{len(SPLIT_SEEDS)} 个 AUC 提升，"
            f"平均 AUC delta {mean_auc_delta:+.4f}（>= +0.005）且平均 Brier delta "
            f"{mean_brier_delta:+.4f}（<= 0），收益跨 split 稳健；"
            f"发售前时间外 delta AUC {delta_pre['auc_delta']:+.4f} 作为补充参考。"
        )
    else:
        reasons = []
        if len(win_seeds) < 4:
            reasons.append(f"仅 {len(win_seeds)}/{len(SPLIT_SEEDS)} 个种子 AUC 提升（需 >=4）")
        if mean_auc_delta < 0.005:
            reasons.append(f"平均 AUC delta {mean_auc_delta:+.4f} 低于 +0.005 门槛")
        if mean_brier_delta > 0:
            reasons.append(f"平均 Brier delta {mean_brier_delta:+.4f} 上升（需 <=0）")
        rec = "不集成"
        reason = (
            "；".join(reasons)
            + f"。发售前时间外 split 的 delta AUC {delta_pre['auc_delta']:+.4f}、"
            f"Brier {delta_pre['brier_delta']:+.4f}。"
            "原单次 split（seed=42）的 +0.0078 提升在多种子下不稳健，不值得为文本特征增加"
            "向量化/词表维护与线上推理复杂度。"
        )

    result["conclusion"] = {
        "robust": robust,
        "mean_auc_delta": _r(mean_auc_delta),
        "mean_brier_delta": _r(mean_brier_delta),
        "win_seeds": win_seeds,
        "win_ratio": f"{len(win_seeds)}/{len(SPLIT_SEEDS)}",
        "pre_release_auc_delta": delta_pre["auc_delta"],
        "pre_release_brier_delta": delta_pre["brier_delta"],
        "recommendation": rec,
        "reason": reason,
    }
    result["elapsed_total_s"] = round(time.time() - t_total, 2)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print("=" * 72)
    print(
        f"结论：robust={robust} mean_dAUC={mean_auc_delta:+.4f} "
        f"mean_dBrier={mean_brier_delta:+.4f} win={len(win_seeds)}/{len(SPLIT_SEEDS)} "
        f"recommendation={rec}"
    )
    print(f"  {reason}")
    print(f"  total_elapsed={result['elapsed_total_s']}s -> {OUT_PATH}")
    return result


if __name__ == "__main__":
    main()
