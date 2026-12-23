"""评论分析 baseline 脚本（D1，A → B 交接）。

功能：
1. 读取 data/steam.db 的 reviews 表（15000 条 / 30 款游戏）；
2. 用 VADER 计算每条评论的 compound 情感分，并按阈值分为 positive / neutral / negative；
3. 按游戏统计好评率、平均情感分、情感分布、评论长度 4 档分布；
4. 对每款游戏的差评（voted_up=0）做 TF-IDF，取权重均值最高的 10 个关键词/短语；
5. 写入 review_summary 表（date='all'，仅 INSERT OR REPLACE）与
   data/processed/review_analysis_summary.json。

用法：
    D:/anaconda3/python.exe scripts/analyze_reviews_baseline.py [--db PATH] [--out PATH]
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


def extract_keywords(negative_texts: list[str]) -> list[str]:
    """对差评文本做 TF-IDF，返回权重均值最高的 TOP_K 个关键词/短语。"""
    if not negative_texts:
        return []
    try:
        vectorizer = TfidfVectorizer(
            ngram_range=(1, 2),
            stop_words="english",
            token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z']+\b",
            max_features=MAX_FEATURES,
        )
        matrix = vectorizer.fit_transform(negative_texts)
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


def analyze(db_path: Path, out_path: Path) -> dict:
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
    for r in rows:
        text = r["review_text"] if r["review_text"] is not None else ""
        compound = float(sia.polarity_scores(text)["compound"])
        by_app[int(r["appid"])].append(
            {
                "voted_up": int(r["voted_up"] or 0),
                "text": text,
                "compound": compound,
                "sentiment": classify_sentiment(compound),
            }
        )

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
        keywords = extract_keywords(negative_texts)

        apps_out.append(
            {
                "appid": appid,
                "name": names.get(appid, ""),
                "review_count": n,
                "positive_rate": positive_rate,
                "sentiment_score": sentiment_score,
                "sentiment_distribution": dist,
                "length_distribution": length_distribution,
                "negative_keywords": keywords,
            }
        )
        summary_rows.append(
            (
                appid,
                "all",
                n,
                positive_rate,
                sentiment_score,
                json.dumps(keywords, ensure_ascii=False),
            )
        )

    # 写 review_summary（仅此表，INSERT OR REPLACE）
    conn = sqlite3.connect(str(db_path))
    try:
        conn.executemany(
            """INSERT OR REPLACE INTO review_summary
               (appid, date, review_count, positive_rate, sentiment_score, negative_keywords)
               VALUES (?, ?, ?, ?, ?, ?)""",
            summary_rows,
        )
        conn.commit()
    finally:
        conn.close()

    payload = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "apps": apps_out,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Steam 评论分析 baseline（VADER + TF-IDF）")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="SQLite 数据库路径")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="JSON 输出路径")
    args = parser.parse_args()

    db_path = Path(args.db)
    out_path = Path(args.out)
    payload = analyze(db_path, out_path)

    apps = payload["apps"]
    total = sum(a["review_count"] for a in apps)
    with_kw = sum(1 for a in apps if a["negative_keywords"])
    print(f"[ok] apps={len(apps)} reviews={total} apps_with_keywords={with_kw}")
    print(f"[ok] review_summary updated: {len(apps)} rows (date='all')")
    print(f"[ok] summary json -> {out_path}")


if __name__ == "__main__":
    main()
