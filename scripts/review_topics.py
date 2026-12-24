"""差评主题聚类：TF-IDF + NMF，输出全局主题与各游戏主题占比。

只读 data/steam.db，产出 data/processed/review_topics.json。
用法：
    python scripts/review_topics.py [--db data/steam.db] [--out data/processed/review_topics.json]
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.decomposition import NMF
from sklearn.feature_extraction.text import TfidfVectorizer

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "steam.db"
DEFAULT_OUT = ROOT / "data" / "processed" / "review_topics.json"

# 在 8/10/12 中比较后选定 K=10：主题区分度较好、均可命名
K = 10

# 人工查看各主题 top10 词（H 矩阵）与代表评论后确定的中文短名
TOPIC_NAMES = {
    0: "综合体验与剧情",
    1: "Bug与崩溃",
    2: "劝退与购买建议",
    3: "运行与联机",
    4: "价格与性价比",
    5: "性能与优化",
    6: "内购与付费",
    7: "内容与定价",
    8: "玩法与重复性",
    9: "DLC与内容更新",
}


def round_shares(counts: np.ndarray) -> list[float]:
    """把计数转为保留 4 位小数、合计为 1 的占比；舍入误差补到最大项。"""
    counts = np.asarray(counts, dtype=float)
    total = counts.sum()
    if total <= 0:
        return [0.0] * len(counts)
    raw = counts / total
    rounded = [round(float(x), 4) for x in raw]
    diff = round(1.0 - sum(rounded), 4)
    if diff != 0:
        idx = int(np.argmax(counts))
        rounded[idx] = round(rounded[idx] + diff, 4)
    return rounded


def main() -> None:
    parser = argparse.ArgumentParser(description="Steam 差评主题聚类 (TF-IDF + NMF)")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="SQLite 数据库路径")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="输出 JSON 路径")
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    try:
        games = conn.execute("SELECT appid, name FROM games").fetchall()
        review_appids = [
            int(r[0])
            for r in conn.execute("SELECT DISTINCT appid FROM reviews").fetchall()
        ]
        neg_rows = conn.execute(
            "SELECT appid, review_text FROM reviews WHERE voted_up = 0"
        ).fetchall()
    finally:
        conn.close()

    app_name = {int(appid): name for appid, name in games}
    docs = [(text or "").replace("♥", " ").lower() for _, text in neg_rows]
    appids = np.array([int(appid) for appid, _ in neg_rows], dtype=int)

    vectorizer = TfidfVectorizer(
        ngram_range=(1, 2),
        stop_words="english",
        token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z']+\b",
        max_features=3000,
        min_df=5,
    )
    X = vectorizer.fit_transform(docs)
    features = vectorizer.get_feature_names_out()

    nmf = NMF(n_components=K, random_state=42, init="nndsvda", max_iter=400)
    W = nmf.fit_transform(X)
    H = nmf.components_

    labels = W.argmax(axis=1)
    top_words = [
        [str(features[j]) for j in H[i].argsort()[::-1][:10]] for i in range(K)
    ]
    topic_names = [TOPIC_NAMES.get(i, f"主题{i + 1}") for i in range(K)]

    n_neg = len(docs)
    global_counts = np.bincount(labels, minlength=K)
    global_shares = round_shares(global_counts)

    topics_out = []
    for i in range(K):
        topics_out.append(
            {
                "topic_id": i,
                "name": topic_names[i],
                "top_words": top_words[i],
                "share": global_shares[i],
                "reviews": int(global_counts[i]),
            }
        )

    # 按游戏统计主题分布
    per_app_labels: dict[int, list[int]] = defaultdict(list)
    for appid, label in zip(appids.tolist(), labels.tolist()):
        per_app_labels[appid].append(label)

    by_app: dict[str, dict] = {}
    for appid in sorted(review_appids):
        name = app_name.get(appid, str(appid))
        app_labels = per_app_labels.get(appid, [])
        neg_count = len(app_labels)
        if neg_count == 0:
            app_topics = [
                {"topic_id": i, "name": topic_names[i], "share": 0.0}
                for i in range(K)
            ]
        else:
            counts = np.bincount(np.array(app_labels, dtype=int), minlength=K)
            shares = round_shares(counts)
            order = sorted(range(K), key=lambda i: (-counts[i], i))
            app_topics = [
                {"topic_id": i, "name": topic_names[i], "share": shares[i]}
                for i in order
            ]
        by_app[str(appid)] = {
            "name": name,
            "negative_reviews": neg_count,
            "topics": app_topics,
        }

    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "method": "tfidf+nmf",
        "k": K,
        "n_negative_reviews": n_neg,
        "topics": topics_out,
        "by_app": by_app,
    }

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---- 验收打印 ----
    print(f"K = {K}")
    print(f"差评总数 = {n_neg}")
    print(f"向量矩阵形状 = {X.shape}")
    for t in topics_out:
        print(
            f"[{t['topic_id']}] {t['name']} | share={t['share']:.4f} | reviews={t['reviews']} | "
            + ", ".join(t["top_words"])
        )
    print(f"by_app 游戏数 = {len(by_app)}")
    bad = [
        aid
        for aid, v in by_app.items()
        if abs(sum(t["share"] for t in v["topics"]) - 1.0) > 1e-6
        and v["negative_reviews"] > 0
    ]
    print(f"by_app share 合计异常游戏数 = {len(bad)}")
    zero_apps = [aid for aid, v in by_app.items() if v["negative_reviews"] == 0]
    print(f"无差评游戏数 = {len(zero_apps)}")
    # 抽取差评数最多的前 2 款展示主题占比
    top_apps = sorted(
        by_app.items(), key=lambda kv: -kv[1]["negative_reviews"]
    )[:2]
    for aid, v in top_apps:
        print(f"\n样例游戏 {aid} {v['name']} (差评 {v['negative_reviews']} 条):")
        for t in v["topics"][:5]:
            print(f"    {t['name']}: {t['share']:.4f}")
    print(f"\n已写入 {out_path}")


if __name__ == "__main__":
    main()
