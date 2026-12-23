#!/usr/bin/env python3
"""数据质量校验：完整性、唯一性、一致性、关联完整性。

用法：
    python scripts/validate.py
"""
import argparse
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def scalar(conn, sql):
    return conn.execute(sql).fetchone()[0]


def main() -> None:
    parser = argparse.ArgumentParser(description="校验 steam.db 数据质量")
    parser.add_argument("--db", default=str(ROOT / "data/steam.db"))
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    games = scalar(conn, "SELECT COUNT(*) FROM games")
    print(f"[info] games={games}")
    if games == 0:
        print("[FAIL] games 表为空")
        raise SystemExit(1)

    checks = [
        ("name 缺失", "SELECT COUNT(*) FROM games WHERE name IS NULL OR TRIM(name)=''"),
        ("positive_rate 缺失", "SELECT COUNT(*) FROM games WHERE positive_rate IS NULL"),
        ("owners_mid 缺失", "SELECT COUNT(*) FROM games WHERE owners_mid IS NULL"),
        ("price 缺失", "SELECT COUNT(*) FROM games WHERE price IS NULL"),
        ("positive_rate 越界", "SELECT COUNT(*) FROM games WHERE positive_rate < 0 OR positive_rate > 1"),
        ("price 为负", "SELECT COUNT(*) FROM games WHERE price < 0"),
        (
            "标签孤儿",
            "SELECT COUNT(*) FROM game_tags t LEFT JOIN games g ON t.appid=g.appid WHERE g.appid IS NULL",
        ),
        (
            "评论孤儿",
            "SELECT COUNT(*) FROM reviews r LEFT JOIN games g ON r.appid=g.appid WHERE g.appid IS NULL",
        ),
        (
            "重复游戏",
            "SELECT COUNT(*) FROM (SELECT appid FROM games GROUP BY appid HAVING COUNT(*)>1)",
        ),
    ]

    warnings = 0
    for name, sql in checks:
        count = scalar(conn, sql)
        status = "PASS" if count == 0 else "WARN"
        if count:
            warnings += 1
        print(f"[{status}] {name}: {count}")

    tags = scalar(conn, "SELECT COUNT(*) FROM game_tags")
    reviews = scalar(conn, "SELECT COUNT(*) FROM reviews")
    print(f"[info] game_tags={tags}, reviews={reviews}")
    print(f"[done] warnings={warnings}")
    conn.close()


if __name__ == "__main__":
    main()
