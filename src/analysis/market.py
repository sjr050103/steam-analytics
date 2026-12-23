"""C3 市场指标模块。

契约见 docs/接口契约.md §0 通用约定 + §1 C3 市场指标。
- 只读访问 data/steam.db；
- 所有公开函数返回纯 Python 对象（dict / list / int / float / str / None），可直接 json.dumps；
- 口径：好评率 positive_rate = positive/(positive+negative)，无评论为 NULL；
  owners_mid 为区间中值；price 为美元；average_forever 为分钟。
"""

from __future__ import annotations

import math
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any
from urllib.parse import quote

__all__ = [
    "overview",
    "by_year",
    "by_genre",
    "price_bands",
    "positive_rate_distribution",
    "top_tags",
    "top_games",
]

_DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "steam.db"

_PRICE_BANDS = ["免费", "$0-4.99", "$5-9.99", "$10-19.99", "$20-39.99", "$40-99.99", "$100+"]
_RATE_BUCKETS = ["0-20%", "20-40%", "40-60%", "60-80%", "80-100%"]
_TOP_GAMES_BY = ("reviews", "positive_rate", "ccu")


def _resolve_db(db_path: str | Path | None) -> Path:
    return Path(db_path) if db_path is not None else _DEFAULT_DB


def _connect(db_path: str | Path | None) -> sqlite3.Connection:
    """以只读 URI 方式打开数据库，库不存在直接抛 FileNotFoundError。"""
    path = _resolve_db(db_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"数据库不存在: {path}")
    uri = "file:" + quote(path.as_posix(), safe="/:") + "?mode=ro"
    return sqlite3.connect(uri, uri=True)


def _r(value: Any, ndigits: int) -> float | None:
    """四舍五入为 float；None / NaN / 非数值统一返回 None。"""
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return round(v, ndigits)


def _int(value: Any) -> int | None:
    if value is None:
        return None
    return int(value)


def _parse_genres(raw: Any) -> list[str]:
    """拆分逗号分隔的 genres 字符串并 strip，去空、去重（保持出现顺序）。"""
    if not raw:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for part in str(raw).split(","):
        g = part.strip()
        if g and g not in seen:
            seen.add(g)
            out.append(g)
    return out


def _split_genres_db(conn: sqlite3.Connection) -> list[list[str]]:
    rows = conn.execute("SELECT genres FROM games").fetchall()
    return [_parse_genres(r[0]) for r in rows]


def _genre_stats(conn: sqlite3.Connection) -> list[dict]:
    """按 genre 聚合（一个游戏属于多个 genre 时各计一次）。"""
    rows = conn.execute(
        "SELECT genres, positive_rate, price, average_forever FROM games"
    ).fetchall()
    acc: dict[str, dict] = {}
    for genres_raw, pr, price, playtime in rows:
        for g in _parse_genres(genres_raw):
            st = acc.setdefault(
                g,
                {
                    "games": 0,
                    "pr_sum": 0.0,
                    "pr_n": 0,
                    "price_sum": 0.0,
                    "price_n": 0,
                    "play_sum": 0.0,
                    "play_n": 0,
                },
            )
            st["games"] += 1
            if pr is not None:
                st["pr_sum"] += float(pr)
                st["pr_n"] += 1
            if price is not None:
                st["price_sum"] += float(price)
                st["price_n"] += 1
            if playtime is not None:
                st["play_sum"] += float(playtime)
                st["play_n"] += 1
    result = []
    for genre, st in acc.items():
        result.append(
            {
                "genre": genre,
                "games": st["games"],
                "avg_positive_rate": _r(st["pr_sum"] / st["pr_n"], 4) if st["pr_n"] else None,
                "avg_price": _r(st["price_sum"] / st["price_n"], 2) if st["price_n"] else None,
                "avg_playtime_minutes": _r(st["play_sum"] / st["play_n"], 2)
                if st["play_n"]
                else None,
            }
        )
    result.sort(key=lambda d: (-d["games"], d["genre"]))
    return result


def overview(db_path: str | Path | None = None) -> dict:
    """市场总览。"""
    with closing(_connect(db_path)) as conn:
        total_games = conn.execute("SELECT COUNT(*) FROM games").fetchone()[0]
        total_tags = conn.execute("SELECT COUNT(DISTINCT tag) FROM game_tags").fetchone()[0]
        row = conn.execute(
            "SELECT AVG(positive_rate), AVG(price), AVG(average_forever), "
            "SUM(CASE WHEN price = 0 THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN price > 0 THEN 1 ELSE 0 END), "
            "MIN(release_year), MAX(release_year) "
            "FROM games"
        ).fetchone()
        avg_pr, avg_price, avg_playtime, free_games, paid_games, year_min, year_max = row
        top_genres = [
            {"genre": g["genre"], "games": g["games"]}
            for g in _genre_stats(conn)[:10]
        ]
    return {
        "total_games": int(total_games),
        "total_tags": int(total_tags),
        "avg_positive_rate": _r(avg_pr, 4),
        "avg_price": _r(avg_price, 2),
        "avg_playtime_minutes": _r(avg_playtime, 2),
        "free_games": int(free_games or 0),
        "paid_games": int(paid_games or 0),
        "year_min": _int(year_min),
        "year_max": _int(year_max),
        "top_genres": top_genres,
    }


def by_year(db_path: str | Path | None = None) -> list[dict]:
    """按发布年份聚合，year 升序，排除 release_year 为 NULL 的行。"""
    with closing(_connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT release_year, COUNT(*) AS games, AVG(positive_rate) AS avg_pr, "
            "AVG(price) AS avg_price, "
            "COALESCE(SUM(COALESCE(positive, 0) + COALESCE(negative, 0)), 0) AS total_reviews "
            "FROM games WHERE release_year IS NOT NULL "
            "GROUP BY release_year ORDER BY release_year ASC"
        ).fetchall()
    return [
        {
            "year": int(year),
            "games": int(games),
            "avg_positive_rate": _r(avg_pr, 4),
            "avg_price": _r(avg_price, 2),
            "total_reviews": int(total_reviews or 0),
        }
        for year, games, avg_pr, avg_price, total_reviews in rows
    ]


def by_genre(db_path: str | Path | None = None, top: int = 10) -> list[dict]:
    """按品类聚合（genres 按逗号拆分），games 降序、genre 升序，取前 top。"""
    top = int(top)
    if top <= 0:
        return []
    with closing(_connect(db_path)) as conn:
        return _genre_stats(conn)[:top]


def price_bands(db_path: str | Path | None = None) -> list[dict]:
    """价格带分布：固定 7 档且顺序固定，0 款也保留；price 为 NULL 的行排除。"""
    sql = """
        SELECT band, COUNT(*) AS games, AVG(positive_rate) AS avg_pr,
               AVG(owners_mid) AS avg_owners
        FROM (
            SELECT CASE
                       WHEN price = 0 THEN '免费'
                       WHEN price < 5 THEN '$0-4.99'
                       WHEN price < 10 THEN '$5-9.99'
                       WHEN price < 20 THEN '$10-19.99'
                       WHEN price < 40 THEN '$20-39.99'
                       WHEN price < 100 THEN '$40-99.99'
                       ELSE '$100+'
                   END AS band,
                   positive_rate, owners_mid
            FROM games
            WHERE price IS NOT NULL
        )
        GROUP BY band
    """
    with closing(_connect(db_path)) as conn:
        stats = {b: (n, pr, ow) for b, n, pr, ow in conn.execute(sql).fetchall()}
    out = []
    for band in _PRICE_BANDS:
        n, pr, ow = stats.get(band, (0, None, None))
        out.append(
            {
                "band": band,
                "games": int(n),
                "avg_positive_rate": _r(pr, 4) if n else None,
                "avg_owners_mid": _r(ow, 2) if n else None,
            }
        )
    return out


def positive_rate_distribution(db_path: str | Path | None = None) -> list[dict]:
    """好评率分布：固定 5 档（左闭右开，最后一档含 100%），positive_rate 为 NULL 排除。"""
    sql = """
        SELECT bucket, COUNT(*) AS games
        FROM (
            SELECT CASE
                       WHEN positive_rate < 0.2 THEN '0-20%'
                       WHEN positive_rate < 0.4 THEN '20-40%'
                       WHEN positive_rate < 0.6 THEN '40-60%'
                       WHEN positive_rate < 0.8 THEN '60-80%'
                       ELSE '80-100%'
                   END AS bucket
            FROM games
            WHERE positive_rate IS NOT NULL
        )
        GROUP BY bucket
    """
    with closing(_connect(db_path)) as conn:
        stats = {b: int(n) for b, n in conn.execute(sql).fetchall()}
    return [{"bucket": b, "games": stats.get(b, 0)} for b in _RATE_BUCKETS]


def top_tags(db_path: str | Path | None = None, top: int = 20) -> list[dict]:
    """热门标签：按 games 降序、tag 升序，取前 top。"""
    top = int(top)
    if top <= 0:
        return []
    sql = """
        SELECT t.tag AS tag, COUNT(DISTINCT t.appid) AS games,
               AVG(g.positive_rate) AS avg_pr
        FROM game_tags t
        LEFT JOIN games g ON g.appid = t.appid
        GROUP BY t.tag
        ORDER BY games DESC, tag ASC
        LIMIT ?
    """
    with closing(_connect(db_path)) as conn:
        rows = conn.execute(sql, (top,)).fetchall()
    return [
        {"tag": tag, "games": int(games), "avg_positive_rate": _r(avg_pr, 4)}
        for tag, games, avg_pr in rows
    ]


def top_games(
    db_path: str | Path | None = None, top: int = 10, by: str = "reviews"
) -> list[dict]:
    """热门游戏榜。by: reviews（评论总数降序）/ positive_rate（好评率降序后评论总数降序）/ ccu（CCU 降序）。"""
    if by not in _TOP_GAMES_BY:
        raise ValueError(f"不支持的排序方式 by={by!r}，可选: {', '.join(_TOP_GAMES_BY)}")
    top = int(top)
    if top <= 0:
        return []
    order_sql = {
        "reviews": "reviews_total DESC, appid ASC",
        "positive_rate": "positive_rate DESC, reviews_total DESC, appid ASC",
        "ccu": "ccu DESC, appid ASC",
    }[by]
    sql = f"""
        SELECT appid, name, positive_rate, price, release_year, ccu, reviews_total, owners_mid
        FROM (
            SELECT appid, name, positive_rate, price, release_year,
                   COALESCE(ccu, 0) AS ccu,
                   COALESCE(positive, 0) + COALESCE(negative, 0) AS reviews_total,
                   owners_mid
            FROM games
        )
        ORDER BY {order_sql}
        LIMIT ?
    """
    with closing(_connect(db_path)) as conn:
        rows = conn.execute(sql, (top,)).fetchall()
    return [
        {
            "appid": int(appid),
            "name": name,
            "positive_rate": _r(pr, 4),
            "price": _r(price, 2),
            "release_year": _int(release_year),
            "ccu": int(ccu) if ccu is not None else 0,
            "reviews_total": int(reviews_total) if reviews_total is not None else 0,
            "owners_mid": _int(owners_mid),
        }
        for appid, name, pr, price, release_year, ccu, reviews_total, owners_mid in rows
    ]


if __name__ == "__main__":
    import json
    import time

    def _run(title: str, fn, *args, **kwargs):
        t0 = time.perf_counter()
        res = fn(*args, **kwargs)
        cost = (time.perf_counter() - t0) * 1000
        # 校验可 JSON 序列化
        json.dumps(res, ensure_ascii=False)
        print(f"\n=== {title} ({cost:.1f} ms) ===")
        if isinstance(res, list):
            print(f"条数: {len(res)}")
            for item in res[:8]:
                print(" ", item)
        else:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        return res

    t_all = time.perf_counter()
    _run("overview", overview)
    _run("by_year", by_year)
    _run("by_genre(top=10)", by_genre, top=10)
    _run("price_bands", price_bands)
    _run("positive_rate_distribution", positive_rate_distribution)
    _run("top_tags(top=20)", top_tags, top=20)
    _run("top_games(top=10, by='reviews')", top_games, top=10, by="reviews")
    _run("top_games(top=5, by='positive_rate')", top_games, top=5, by="positive_rate")
    _run("top_games(top=5, by='ccu')", top_games, top=5, by="ccu")
    print(f"\n全部自测完成，总耗时 {(time.perf_counter() - t_all) * 1000:.1f} ms")
