#!/usr/bin/env python3
"""把 review_topics.json 的主题占比合并进 review_summary.topics（JSON 数组字符串）。

review_topics.py 只产出 data/processed/review_topics.json；本脚本把它按 appid
写回 review_summary.topics，格式：[{"topic_id": 0, "name": "性能与优化", "share": 0.31}, ...]
（按 share 降序；无差评的游戏 share 全为 0）。可重复执行（幂等）。

用法：
    D:/anaconda3/python.exe scripts/merge_review_topics.py
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "steam.db"
DEFAULT_TOPICS = ROOT / "data" / "processed" / "review_topics.json"


def merge(db_path: Path, topics_path: Path) -> tuple[int, int]:
    data = json.loads(topics_path.read_text(encoding="utf-8"))
    by_app = data.get("by_app") or {}

    conn = sqlite3.connect(str(db_path))
    updated = 0
    try:
        for appid_text, payload in by_app.items():
            appid = int(appid_text)
            items = payload.get("topics") or []
            normalized = [
                {
                    "topic_id": int(t.get("topic_id", i)),
                    "name": str(t.get("name", "")),
                    "share": round(float(t.get("share", 0.0)), 4),
                }
                for i, t in enumerate(items)
            ]
            normalized.sort(key=lambda x: (-x["share"], x["topic_id"]))
            cur = conn.execute(
                "UPDATE review_summary SET topics = ? WHERE appid = ? AND date = 'all'",
                (json.dumps(normalized, ensure_ascii=False), appid),
            )
            updated += cur.rowcount
        conn.commit()
        total = conn.execute("SELECT COUNT(*) FROM review_summary").fetchone()[0]
    finally:
        conn.close()
    return updated, total


def main() -> None:
    parser = argparse.ArgumentParser(description="合并评论主题到 review_summary.topics")
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--topics", default=str(DEFAULT_TOPICS))
    args = parser.parse_args()
    updated, total = merge(Path(args.db), Path(args.topics))
    print(f"[ok] review_summary updated={updated}, total={total}")


if __name__ == "__main__":
    main()
