#!/usr/bin/env python3
"""数据质量校验：完整性、唯一性、一致性、关联完整性。

用法：
    python scripts/validate.py
    python scripts/validate.py --strict   # 存在 WARN 时退出码 1
"""
import argparse
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TOPICS = ROOT / "data" / "processed" / "review_topics.json"


def scalar(conn, sql):
    return conn.execute(sql).fetchone()[0]


def main() -> None:
    parser = argparse.ArgumentParser(description="校验 steam.db 数据质量")
    parser.add_argument("--db", default=str(ROOT / "data/steam.db"))
    parser.add_argument(
        "--strict", action="store_true", help="存在 WARN 时以退出码 1 结束"
    )
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    games = scalar(conn, "SELECT COUNT(*) FROM games")
    print(f"[info] games={games}")
    if games == 0:
        print("[FAIL] games 表为空")
        raise SystemExit(1)

    warnings = 0

    def report(name, count):
        nonlocal warnings
        status = "PASS" if count == 0 else "WARN"
        if count:
            warnings += 1
        print(f"[{status}] {name}: {count}")

    # ---- 基础字段与关联完整性 ----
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

    # ---- games v2 列 ----
    checks += [
        ("metacritic 越界(<0 或 >100)", "SELECT COUNT(*) FROM games WHERE metacritic < 0 OR metacritic > 100"),
        ("achievements 为负", "SELECT COUNT(*) FROM games WHERE achievements < 0"),
        ("languages_count 为负", "SELECT COUNT(*) FROM games WHERE languages_count < 0"),
        (
            "required_age 越界(<0 或 >21)",
            "SELECT COUNT(*) FROM games WHERE required_age < 0 OR required_age > 21",
        ),
        ("windows 非 0/1", "SELECT COUNT(*) FROM games WHERE windows NOT IN (0, 1)"),
        ("mac 非 0/1", "SELECT COUNT(*) FROM games WHERE mac NOT IN (0, 1)"),
        ("linux 非 0/1", "SELECT COUNT(*) FROM games WHERE linux NOT IN (0, 1)"),
        (
            "release_year 越界(<1970 或 >2027 或缺失)",
            "SELECT COUNT(*) FROM games WHERE release_year IS NULL OR release_year < 1970 OR release_year > 2027",
        ),
    ]

    # ---- reviews ----
    checks += [
        (
            "review_text 为空或长度<15",
            "SELECT COUNT(*) FROM reviews WHERE review_text IS NULL OR LENGTH(TRIM(review_text)) < 15",
        ),
        ("voted_up 非 0/1", "SELECT COUNT(*) FROM reviews WHERE voted_up NOT IN (0, 1)"),
        (
            "每款评论数 != 500 的游戏数",
            "SELECT COUNT(*) FROM (SELECT appid FROM reviews GROUP BY appid HAVING COUNT(*) != 500)",
        ),
        (
            "review_id 重复组数",
            "SELECT COUNT(*) FROM (SELECT review_id FROM reviews GROUP BY review_id HAVING COUNT(*)>1)",
        ),
    ]

    for name, sql in checks:
        report(name, scalar(conn, sql))

    # ---- review_summary ----
    rs_rows = scalar(conn, "SELECT COUNT(*) FROM review_summary")
    games_with_reviews = scalar(conn, "SELECT COUNT(DISTINCT appid) FROM reviews")
    report("review_summary 行数与有评论游戏数不一致", abs(rs_rows - games_with_reviews))

    rs_appids = {r[0] for r in conn.execute("SELECT DISTINCT appid FROM review_summary")}
    rev_appids = {r[0] for r in conn.execute("SELECT DISTINCT appid FROM reviews")}
    report("review_summary appid 与评论游戏不一致", len(rs_appids ^ rev_appids))

    report("review_summary date != 'all' 行数", scalar(conn, "SELECT COUNT(*) FROM review_summary WHERE date != 'all'"))

    bad_topics_json = 0
    bad_topics_share = 0
    bad_keywords_json = 0
    for _appid, topics, pos_kw, neg_kw in conn.execute(
        "SELECT appid, topics, positive_keywords, negative_keywords FROM review_summary"
    ):
        if topics is not None and str(topics).strip():
            try:
                arr = json.loads(topics)
                if not isinstance(arr, list):
                    raise ValueError("topics 不是 JSON 数组")
                shares = [float(item.get("share", 0.0)) for item in arr]
                out_of_range = any(s < 0 or s > 1 for s in shares)
                not_desc = any(shares[i] < shares[i + 1] for i in range(len(shares) - 1))
                if out_of_range or not_desc:
                    bad_topics_share += 1
            except Exception:  # noqa: BLE001
                bad_topics_json += 1
        for kw in (pos_kw, neg_kw):
            if kw is not None and str(kw).strip():
                try:
                    json.loads(kw)
                except Exception:  # noqa: BLE001
                    bad_keywords_json += 1

    report("review_summary topics 非空但 JSON 非法行数", bad_topics_json)
    report("review_summary topics share 越界或非降序行数", bad_topics_share)
    report("review_summary 关键词非空但 JSON 非法行数", bad_keywords_json)

    # ---- 主题文件一致性 ----
    if DEFAULT_TOPICS.exists():
        try:
            topic_data = json.loads(DEFAULT_TOPICS.read_text(encoding="utf-8"))
            topic_list = topic_data.get("topics") or []
            by_app = topic_data.get("by_app") or {}
            report("review_topics.json topics 数 != 10", abs(len(topic_list) - 10))
            report("review_topics.json by_app 覆盖数 != 100", abs(len(by_app) - 100))
            over_sum = sum(
                1
                for payload in by_app.values()
                if sum(float(t.get("share", 0.0)) for t in (payload.get("topics") or [])) > 1.0001
            )
            report("review_topics.json 单游戏 topics share 和 > 1.0001", over_sum)
        except Exception:  # noqa: BLE001
            report("review_topics.json JSON 非法", 1)
    else:
        print("[info] 未找到 review_topics.json，跳过主题一致性校验")

    tags = scalar(conn, "SELECT COUNT(*) FROM game_tags")
    reviews = scalar(conn, "SELECT COUNT(*) FROM reviews")
    print(f"[info] game_tags={tags}, reviews={reviews}")
    print(f"[done] warnings={warnings}")
    conn.close()

    if args.strict and warnings > 0:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
