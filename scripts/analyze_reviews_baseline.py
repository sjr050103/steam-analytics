"""评论分析 baseline 脚本（D1，A → B 交接）。

功能：
1. 读取 data/steam.db 的 reviews 表（50000 条 / 100 款游戏）；
2. 用 VADER 计算每条评论的 compound 情感分，并按阈值分为 positive / neutral / negative；
3. 按游戏统计好评率、平均情感分、情感分布、评论长度 4 档分布；
4. 对每款游戏的差评（voted_up=0）与好评（voted_up=1）分别做 TF-IDF，
   各取权重均值最高的 10 个关键词/短语；
5. 用 VADER compound 与 voted_up 做全量校验，输出 vader_validation.json；
6. 写入 review_summary 表（date='all'，仅 INSERT OR REPLACE，topics 留空）与
   data/processed/review_analysis_summary.json。

用法：
    D:/anaconda3/python.exe scripts/analyze_reviews_baseline.py
        [--db PATH] [--out PATH] [--vader-out PATH]
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "steam.db"
DEFAULT_OUT = ROOT / "data" / "processed" / "review_analysis_summary.json"
DEFAULT_VADER_OUT = ROOT / "data" / "processed" / "vader_validation.json"

POS_THRESHOLD = 0.05
NEG_THRESHOLD = -0.05
TOP_K = 10
MAX_FEATURES = 2000
LENGTH_BUCKETS = [
    ("<50字", 0, 50),
    ("50-149字", 50, 150),
    ("150-499字", 150, 500),
    ("500字+", 500, None),
]


def classify_sentiment(compound: float) -> str:
    if compound >= POS_THRESHOLD:
        return "positive"
    if compound <= NEG_THRESHOLD:
        return "negative"
    return "neutral"


def bucket_index(length: int) -> int:
    for i, (_name, lo, hi) in enumerate(LENGTH_BUCKETS):
        if length >= lo and (hi is None or length < hi):
            return i
    return len(LENGTH_BUCKETS) - 1


def clean_text(text: str) -> str:
    return (text or "").replace("♥", " ").lower()


def extract_keywords(texts: list[str]) -> list[str]:
    """对评论文本做 TF-IDF，返回权重均值最高的 TOP_K 个关键词/短语。"""
    if not texts:
        return []
    try:
        vectorizer = TfidfVectorizer(
            ngram_range=(1, 2),
            stop_words="english",
            token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z']+\b",
            max_features=MAX_FEATURES,
        )
        matrix = vectorizer.fit_transform(texts)
    except ValueError:
        # 空词表（如全部为空文本/停用词）
        return []
    if matrix.shape[1] == 0:
        return []
    terms = vectorizer.get_feature_names_out()
    mean_weights = np.asarray(matrix.mean(axis=0)).ravel()
    order = sorted(
        range(len(terms)),
        key=lambda i: (-float(mean_weights[i]), str(terms[i])),
    )
    return [str(terms[i]) for i in order[:TOP_K]]


def _safe_div(num: float, den: float) -> float:
    return round(num / den, 4) if den else 0.0


def _prf(tp: int, fp: int, fn: int) -> dict:
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (
        2 * precision * recall / (precision + recall)
        if (precision + recall)
        else 0.0
    )
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def build_vader_validation(all_items: list[dict], names: dict[int, str]) -> dict:
    """VADER compound 与 voted_up 的全量对比校验。"""
    n = len(all_items)

    confusion = {
        "voted_up_1": {"positive": 0, "neutral": 0, "negative": 0},
        "voted_up_0": {"positive": 0, "neutral": 0, "negative": 0},
    }
    strict_correct = 0
    lenient_correct = 0
    # 严格口径下正/负类的 TP/FP/FN
    pos_tp = pos_fp = pos_fn = 0
    neg_tp = neg_fp = neg_fn = 0

    app_stats: dict[int, dict[str, int]] = defaultdict(
        lambda: {"n": 0, "correct": 0}
    )

    for it in all_items:
        voted_up = it["voted_up"]
        compound = it["compound"]
        sentiment = it["sentiment"]
        key = "voted_up_1" if voted_up == 1 else "voted_up_0"
        confusion[key][sentiment] += 1

        is_correct = (voted_up == 1 and sentiment == "positive") or (
            voted_up == 0 and sentiment == "negative"
        )
        if is_correct:
            strict_correct += 1

        lenient_pred_pos = compound >= POS_THRESHOLD
        if int(lenient_pred_pos) == voted_up:
            lenient_correct += 1

        if sentiment == "positive":
            if voted_up == 1:
                pos_tp += 1
            else:
                pos_fp += 1
        elif voted_up == 1:
            pos_fn += 1

        if sentiment == "negative":
            if voted_up == 0:
                neg_tp += 1
            else:
                neg_fp += 1
        elif voted_up == 0:
            neg_fn += 1

        st = app_stats[it["appid"]]
        st["n"] += 1
        if is_correct:
            st["correct"] += 1

    by_app = []
    for appid in sorted(app_stats.keys()):
        st = app_stats[appid]
        by_app.append(
            {
                "appid": appid,
                "name": names.get(appid, ""),
                "n": st["n"],
                "strict_accuracy": round(st["correct"] / st["n"], 4)
                if st["n"]
                else None,
            }
        )

    return {
        "n": n,
        "thresholds": {"pos": POS_THRESHOLD, "neg": NEG_THRESHOLD},
        "definitions": {
            "strict": (
                "预测正面 = compound >= 0.05，预测负面 = compound <= -0.05，"
                "其余为中性；严格正确 = (voted_up==1 且预测正面) 或 "
                "(voted_up==0 且预测负面)，中性算未命中。"
            ),
            "lenient": (
                "预测正面 = compound >= 0.05（其余都算预测负面），"
                "准确率 = ((compound>=0.05) == voted_up) 的比例。"
            ),
        },
        "strict": {
            "accuracy": _safe_div(strict_correct, n),
            "positive": _prf(pos_tp, pos_fp, pos_fn),
            "negative": _prf(neg_tp, neg_fp, neg_fn),
        },
        "lenient": {
            "accuracy": _safe_div(lenient_correct, n),
        },
        "confusion": confusion,
        "by_app": by_app,
    }


def analyze(db_path: Path, out_path: Path, vader_out_path: Path) -> tuple[dict, dict]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT appid, voted_up, review_text FROM reviews ORDER BY appid, review_id"
        ).fetchall()
        name_rows = conn.execute("SELECT appid, name FROM games").fetchall()
    finally:
        conn.close()

    names = {int(r["appid"]): r["name"] for r in name_rows}

    sia = SentimentIntensityAnalyzer()

    # 按 appid 分组
    by_app: dict[int, list[dict]] = defaultdict(list)
    all_items: list[dict] = []
    for r in rows:
        text = r["review_text"] if r["review_text"] is not None else ""
        compound = float(sia.polarity_scores(text)["compound"])
        item = {
            "appid": int(r["appid"]),
            "voted_up": int(r["voted_up"] or 0),
            "text": text,
            "compound": compound,
            "sentiment": classify_sentiment(compound),
        }
        by_app[item["appid"]].append(item)
        all_items.append(item)

    apps_out: list[dict] = []
    summary_rows: list[tuple] = []

    for appid in sorted(by_app.keys()):
        items = by_app[appid]
        n = len(items)
        votes = np.array([it["voted_up"] for it in items], dtype=float)
        compounds = np.array([it["compound"] for it in items], dtype=float)
        positive_rate = round(float(votes.mean()), 4) if n else None
        sentiment_score = round(float(compounds.mean()), 4) if n else None

        dist = {"positive": 0, "neutral": 0, "negative": 0}
        for it in items:
            dist[it["sentiment"]] += 1

        bucket_counts = [0] * len(LENGTH_BUCKETS)
        bucket_votes = [0.0] * len(LENGTH_BUCKETS)
        for it in items:
            bi = bucket_index(len(it["text"]))
            bucket_counts[bi] += 1
            bucket_votes[bi] += it["voted_up"]

        length_distribution = []
        for i, (bname, _lo, _hi) in enumerate(LENGTH_BUCKETS):
            cnt = bucket_counts[i]
            length_distribution.append(
                {
                    "bucket": bname,
                    "reviews": cnt,
                    "positive_rate": round(bucket_votes[i] / cnt, 4) if cnt else None,
                }
            )

        negative_texts = [clean_text(it["text"]) for it in items if it["voted_up"] == 0]
        negative_keywords = extract_keywords(negative_texts)
        positive_texts = [clean_text(it["text"]) for it in items if it["voted_up"] == 1]
        positive_keywords = extract_keywords(positive_texts)

        apps_out.append(
            {
                "appid": appid,
                "name": names.get(appid, ""),
                "review_count": n,
                "positive_rate": positive_rate,
                "sentiment_score": sentiment_score,
                "sentiment_distribution": dist,
                "length_distribution": length_distribution,
                "negative_keywords": negative_keywords,
                "positive_keywords": positive_keywords,
            }
        )
        summary_rows.append(
            (
                appid,
                "all",
                n,
                positive_rate,
                sentiment_score,
                json.dumps(negative_keywords, ensure_ascii=False),
                json.dumps(positive_keywords, ensure_ascii=False),
            )
        )

    # 写 review_summary（仅此表，topics 保持 NULL）
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("DELETE FROM review_summary")
        conn.executemany(
            """INSERT OR REPLACE INTO review_summary
               (appid, date, review_count, positive_rate, sentiment_score,
                negative_keywords, positive_keywords)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            summary_rows,
        )
        conn.commit()
    finally:
        conn.close()

    vader_payload = build_vader_validation(all_items, names)
    vader_out_path.parent.mkdir(parents=True, exist_ok=True)
    vader_out_path.write_text(
        json.dumps(vader_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    payload = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "vader_validation": {
            "n": vader_payload["n"],
            "thresholds": vader_payload["thresholds"],
            "strict": {
                "accuracy": vader_payload["strict"]["accuracy"],
                "positive": vader_payload["strict"]["positive"],
                "negative": vader_payload["strict"]["negative"],
            },
            "lenient": {"accuracy": vader_payload["lenient"]["accuracy"]},
            "confusion": vader_payload["confusion"],
        },
        "apps": apps_out,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload, vader_payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Steam 评论分析 baseline（VADER + TF-IDF）")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="SQLite 数据库路径")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="JSON 输出路径")
    parser.add_argument(
        "--vader-out",
        default=str(DEFAULT_VADER_OUT),
        help="VADER 校验 JSON 输出路径",
    )
    args = parser.parse_args()

    db_path = Path(args.db)
    out_path = Path(args.out)
    vader_out_path = Path(args.vader_out)
    payload, vader_payload = analyze(db_path, out_path, vader_out_path)

    apps = payload["apps"]
    total = sum(a["review_count"] for a in apps)
    with_neg = sum(1 for a in apps if a["negative_keywords"])
    with_pos = sum(1 for a in apps if a["positive_keywords"])
    print(
        f"[ok] apps={len(apps)} reviews={total} "
        f"apps_with_neg_kw={with_neg} apps_with_pos_kw={with_pos}"
    )
    print(f"[ok] review_summary updated: {len(apps)} rows (date='all')")
    print(f"[ok] summary json -> {out_path}")
    print(f"[ok] vader validation json -> {vader_out_path}")

    strict_acc = vader_payload["strict"]["accuracy"]
    lenient_acc = vader_payload["lenient"]["accuracy"]
    print(f"[vader] n={vader_payload['n']} strict_accuracy={strict_acc:.4f} lenient_accuracy={lenient_acc:.4f}")

    for label, key in (("positive", "positive_keywords"), ("negative", "negative_keywords")):
        print(f"[keywords:{label}] example (first app {apps[0]['name']}): {apps[0][key][:3]}")

    by_app_sorted = sorted(
        vader_payload["by_app"], key=lambda x: (x["strict_accuracy"] or 0.0)
    )
    print("[by_app] lowest strict_accuracy:")
    for row in by_app_sorted[:3]:
        print(f"  {row['appid']} {row['name']} n={row['n']} strict_accuracy={row['strict_accuracy']:.4f}")
    print("[by_app] highest strict_accuracy:")
    for row in reversed(by_app_sorted[-3:]):
        print(f"  {row['appid']} {row['name']} n={row['n']} strict_accuracy={row['strict_accuracy']:.4f}")


if __name__ == "__main__":
    main()
