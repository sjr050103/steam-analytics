#!/usr/bin/env python3
"""把 data/raw 下的 SteamSpy 与评论 JSON 清洗后写入 SQLite。

用法：
    python scripts/etl.py
    python scripts/etl.py --rebuild
"""
import argparse
import json
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def parse_owners(text):
    """'20,000 .. 50,000' -> (20000, 50000, 35000)"""
    if not text:
        return None, None, None
    nums = [int(x.replace(",", "")) for x in re.findall(r"[\d,]+", str(text))]
    if len(nums) >= 2:
        lo, hi = nums[0], nums[1]
        return lo, hi, (lo + hi) // 2
    if len(nums) == 1:
        return nums[0], nums[0], nums[0]
    return None, None, None


def to_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def to_price(value):
    """SteamSpy 价格为美分，转为美元。"""
    try:
        return round(float(value) / 100, 2)
    except (TypeError, ValueError):
        return None


def load_detail(details_dir: Path, appid: int) -> dict:
    path = details_dir / f"{appid}.json"
    if not path.exists() or path.stat().st_size == 0:
        return {}
    try:
        detail = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    if not isinstance(detail, dict):
        return {}
    if "appid" not in detail:
        for value in detail.values():
            if isinstance(value, dict) and "appid" in value:
                return value
    return detail


def load_games(raw_dir: Path, details_dir: Path):
    games = {}
    tag_rows = []
    for path in sorted(raw_dir.glob("page_*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            continue
        for key, item in data.items():
            if not isinstance(item, dict):
                continue
            appid = to_int(item.get("appid", key), 0)
            if not appid:
                continue
            detail = load_detail(details_dir, appid)
            positive = to_int(item.get("positive"))
            negative = to_int(item.get("negative"))
            total = positive + negative
            owners_min, owners_max, owners_mid = parse_owners(item.get("owners"))
            games[appid] = (
                appid,
                str(item.get("name") or ""),
                item.get("developer"),
                item.get("publisher"),
                positive,
                negative,
                round(positive / total, 4) if total else None,
                owners_min,
                owners_max,
                owners_mid,
                to_price(item.get("price")),
                to_price(item.get("initialprice")),
                to_int(item.get("discount")),
                to_int(item.get("average_forever")),
                to_int(item.get("median_forever")),
                to_int(item.get("ccu")),
                detail.get("genre") or item.get("genre"),
                to_int(item.get("release_year"), None),
                to_int(item.get("metacritic")),
                to_int(item.get("achievements")),
                to_int(item.get("windows")),
                to_int(item.get("mac")),
                to_int(item.get("linux")),
                item.get("categories") or "",
                to_int(item.get("languages_count")),
                to_int(item.get("required_age")),
                item.get("about_the_game") or "",
                item.get("website") or "",
                to_int(item.get("dlc_count")),
                to_int(item.get("uses_ai")),
                item.get("ai_disclosure") or "",
            )
            tags = detail.get("tags") or item.get("tags") or {}
            if isinstance(tags, dict):
                for tag, count in tags.items():
                    tag_rows.append((appid, str(tag), to_int(count)))
    return list(games.values()), tag_rows


def load_reviews(reviews_dir: Path):
    rows = []
    if not reviews_dir.exists():
        return rows
    for app_dir in sorted(p for p in reviews_dir.iterdir() if p.is_dir()):
        if not app_dir.name.isdigit():
            continue
        appid = int(app_dir.name)
        for path in sorted(app_dir.glob("page_*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            for review in data.get("reviews") or []:
                review_id = str(review.get("recommendationid") or "").strip()
                if not review_id:
                    continue
                author = review.get("author") or {}
                rows.append(
                    (
                        review_id,
                        appid,
                        str(author.get("steamid") or ""),
                        1 if review.get("voted_up") else 0,
                        to_int(review.get("timestamp"), 0),
                        to_int(review.get("playtime_forever")),
                        review.get("review") or "",
                    )
                )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="清洗 Steam 原始数据并写入 SQLite")
    parser.add_argument("--raw", default=str(ROOT / "data/raw/steamspy"))
    parser.add_argument("--details", default=str(ROOT / "data/raw/steamspy/details"))
    parser.add_argument("--reviews-raw", default=str(ROOT / "data/raw/reviews"))
    parser.add_argument("--db", default=str(ROOT / "data/steam.db"))
    parser.add_argument("--schema", default=str(ROOT / "scripts/schema.sql"))
    parser.add_argument("--rebuild", action="store_true", help="删除旧库后重建")
    args = parser.parse_args()

    db_path = Path(args.db)
    if args.rebuild and db_path.exists():
        db_path.unlink()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(db_path)
    conn.executescript(Path(args.schema).read_text(encoding="utf-8"))

    games, tag_rows = load_games(Path(args.raw), Path(args.details))
    conn.executemany(
        """INSERT OR REPLACE INTO games (
            appid, name, developer, publisher, positive, negative, positive_rate,
            owners_min, owners_max, owners_mid, price, initial_price, discount,
            average_forever, median_forever, ccu, genres, release_year,
            metacritic, achievements, windows, mac, linux, categories,
            languages_count, required_age,
            about_the_game, website, dlc_count, uses_ai, ai_disclosure
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        games,
    )
    conn.execute("DELETE FROM game_tags")
    conn.executemany(
        "INSERT OR REPLACE INTO game_tags (appid, tag, tag_count) VALUES (?, ?, ?)",
        tag_rows,
    )

    reviews = load_reviews(Path(args.reviews_raw))
    conn.executemany(
        """INSERT OR IGNORE INTO reviews (
            review_id, appid, steamid, voted_up, timestamp, playtime_forever, review_text
        ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
        reviews,
    )
    conn.commit()

    game_count = conn.execute("SELECT COUNT(*) FROM games").fetchone()[0]
    tag_count = conn.execute("SELECT COUNT(*) FROM game_tags").fetchone()[0]
    review_count = conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0]
    conn.close()

    print(f"db: {db_path}")
    print(f"games: {game_count}, game_tags: {tag_count}, reviews: {review_count}")


if __name__ == "__main__":
    main()
