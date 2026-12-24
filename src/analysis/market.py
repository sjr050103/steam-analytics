"""C3 市场指标模块。

契约见 docs/接口契约.md §0 通用约定 + §1 C3 市场指标。
- 只读访问 data/steam.db；
- 所有公开函数返回纯 Python 对象（dict / list / int / float / str / None），可直接 json.dumps；
- 口径：好评率 positive_rate = positive/(positive+negative)，无评论为 NULL；
  owners_mid 为区间中值；price 为美元；average_forever 为分钟。
"""

from __future__ import annotations

import copy
import math
import sqlite3
import threading
from collections import OrderedDict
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
    "metacritic_vs_positive_rate",
    "publisher_concentration",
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


_CACHE_MAX = 256
_CACHE: "OrderedDict[tuple, Any]" = OrderedDict()
_CACHE_LOCK = threading.Lock()
_MISS = object()


def _clear_cache() -> None:
    """清空模块级结果缓存（供基准测试/调试使用）。"""
    with _CACHE_LOCK:
        _CACHE.clear()


def _db_signature(db_path: str | Path | None) -> tuple[str, int, int]:
    """返回数据库缓存键：解析后的绝对路径 + mtime_ns + 文件大小。"""
    path = _resolve_db(db_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"数据库不存在: {path}")
    st = path.stat()
    return (str(path), st.st_mtime_ns, st.st_size)


def _cached(key: tuple, compute) -> Any:
    """线程安全的结果缓存：命中/返回均使用深拷贝，避免调用方污染缓存。"""
    with _CACHE_LOCK:
        hit = _CACHE.get(key, _MISS)
        if hit is not _MISS:
            return copy.deepcopy(hit)
    value = compute()
    with _CACHE_LOCK:
        hit = _CACHE.get(key, _MISS)
        if hit is not _MISS:
            return copy.deepcopy(hit)
        if len(_CACHE) >= _CACHE_MAX:
            _CACHE.popitem(last=False)  # FIFO 淘汰最旧条目
        _CACHE[key] = value
    return copy.deepcopy(value)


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
    """市场总览（结果按 db 文件 mtime 缓存，返回副本）。"""
    return _cached(("overview",) + _db_signature(db_path), lambda: _overview_impl(db_path))


def _overview_impl(db_path: str | Path | None = None) -> dict:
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
    """按发布年份聚合，year 升序，排除 release_year 为 NULL 的行（结果带缓存）。"""
    return _cached(("by_year",) + _db_signature(db_path), lambda: _by_year_impl(db_path))


def _by_year_impl(db_path: str | Path | None = None) -> list[dict]:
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
    """按品类聚合（genres 按逗号拆分），games 降序、genre 升序，取前 top（结果带缓存）。"""
    top = int(top)
    if top <= 0:
        return []
    return _cached(
        ("by_genre", top) + _db_signature(db_path), lambda: _by_genre_impl(db_path, top)
    )


def _by_genre_impl(db_path: str | Path | None = None, top: int = 10) -> list[dict]:
    with closing(_connect(db_path)) as conn:
        return _genre_stats(conn)[:top]


def price_bands(db_path: str | Path | None = None) -> list[dict]:
    """价格带分布：固定 7 档且顺序固定，0 款也保留；price 为 NULL 的行排除（结果带缓存）。"""
    return _cached(
        ("price_bands",) + _db_signature(db_path), lambda: _price_bands_impl(db_path)
    )


def _price_bands_impl(db_path: str | Path | None = None) -> list[dict]:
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
    """好评率分布：固定 5 档（左闭右开，最后一档含 100%），positive_rate 为 NULL 排除（结果带缓存）。"""
    return _cached(
        ("positive_rate_distribution",) + _db_signature(db_path),
        lambda: _positive_rate_distribution_impl(db_path),
    )


def _positive_rate_distribution_impl(db_path: str | Path | None = None) -> list[dict]:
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
    """热门标签：按 games 降序、tag 升序，取前 top（结果带缓存）。

    性能：原 SQL 需对 95k 行 game_tags 回表 95k 次（约 400ms）；改为一次读
    games(appid, positive_rate) 与 game_tags(tag, appid) 在内存聚合（约 40ms），
    口径与结果与原 SQL 完全一致（主键 (appid, tag) 保证 COUNT(*) == COUNT(DISTINCT appid)）。
    """
    top = int(top)
    if top <= 0:
        return []
    return _cached(
        ("top_tags", top) + _db_signature(db_path), lambda: _top_tags_impl(db_path, top)
    )


def _top_tags_impl(db_path: str | Path | None = None, top: int = 20) -> list[dict]:
    with closing(_connect(db_path)) as conn:
        pr_map = {
            int(appid): pr
            for appid, pr in conn.execute("SELECT appid, positive_rate FROM games")
        }
        tag_rows = conn.execute("SELECT tag, appid FROM game_tags").fetchall()
    acc: dict[str, list[float]] = {}  # tag -> [games, pr_sum, pr_n]
    for tag, appid in tag_rows:
        st = acc.get(tag)
        if st is None:
            st = [0, 0.0, 0]
            acc[tag] = st
        st[0] += 1
        pr = pr_map.get(int(appid))
        if pr is not None:
            st[1] += float(pr)
            st[2] += 1
    ordered = sorted(acc.items(), key=lambda kv: (-kv[1][0], kv[0]))[:top]
    return [
        {
            "tag": tag,
            "games": int(st[0]),
            "avg_positive_rate": _r(st[1] / st[2], 4) if st[2] else None,
        }
        for tag, st in ordered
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
    return _cached(
        ("top_games", top, by) + _db_signature(db_path),
        lambda: _top_games_impl(db_path, top, by),
    )


def _top_games_impl(
    db_path: str | Path | None = None, top: int = 10, by: str = "reviews"
) -> list[dict]:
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


_META_BUCKETS = ["<60", "60-69", "70-79", "80-89", "90+"]


def _metacritic_empty() -> dict:
    return {
        "n": 0,
        "coverage_rate": 0.0,
        "pearson": None,
        "spearman": None,
        "mean_abs_diff_pp": None,
        "median_abs_diff_pp": None,
        "buckets": [
            {"metacritic_band": b, "n": 0, "avg_positive_rate": None}
            for b in _META_BUCKETS
        ],
        "top_divergences": [],
    }


def metacritic_vs_positive_rate(db_path: str | Path | None = None) -> dict:
    """媒体评分（metacritic）与玩家好评率（positive_rate）的一致性与分歧（结果带缓存）。

    - 仅统计 metacritic > 0 且 positive_rate 非 NULL 的游戏；
    - coverage_rate = n / 游戏总数，保留 4 位；
    - pearson / spearman 基于 metacritic/100 与 positive_rate 计算（不依赖 scipy，
      spearman 为 rank 后的 pearson）；
    - diff_pp = (positive_rate - metacritic/100) * 100，单位百分点；
    - buckets 固定 5 档（<60, 60-69, 70-79, 80-89, 90+），空档保留 n=0；
    - top_divergences 按 abs(diff_pp) 降序取前 10（同值按 appid 升序）。
    """
    return _cached(
        ("metacritic_vs_positive_rate",) + _db_signature(db_path),
        lambda: _metacritic_vs_positive_rate_impl(db_path),
    )


def _metacritic_vs_positive_rate_impl(db_path: str | Path | None = None) -> dict:
    try:
        with closing(_connect(db_path)) as conn:
            total_games = int(conn.execute("SELECT COUNT(*) FROM games").fetchone()[0])
            rows = conn.execute(
                "SELECT appid, name, metacritic, positive_rate FROM games "
                "WHERE metacritic > 0 AND positive_rate IS NOT NULL"
            ).fetchall()
    except sqlite3.Error:
        return _metacritic_empty()

    if not rows:
        empty = _metacritic_empty()
        empty["coverage_rate"] = 0.0
        return empty

    import numpy as np
    import pandas as pd

    df = pd.DataFrame(rows, columns=["appid", "name", "metacritic", "positive_rate"])
    df["metacritic"] = df["metacritic"].astype(float)
    df["positive_rate"] = df["positive_rate"].astype(float)
    df["meta_rate"] = df["metacritic"] / 100.0
    df["diff_pp"] = (df["positive_rate"] - df["meta_rate"]) * 100.0

    n = int(len(df))

    def _pearson(x: pd.Series, y: pd.Series) -> float | None:
        if len(x) < 2 or x.nunique() < 2 or y.nunique() < 2:
            return None
        val = float(np.corrcoef(x.to_numpy(dtype=float), y.to_numpy(dtype=float))[0, 1])
        return _r(val, 4)

    pearson = _pearson(df["meta_rate"], df["positive_rate"])
    spearman = _pearson(
        df["meta_rate"].rank(method="average"), df["positive_rate"].rank(method="average")
    )

    abs_diff = df["diff_pp"].abs()
    mean_abs = _r(float(abs_diff.mean()), 4)
    median_abs = _r(float(abs_diff.median()), 4)

    bands = [
        ("<60", df["metacritic"] < 60),
        ("60-69", (df["metacritic"] >= 60) & (df["metacritic"] < 70)),
        ("70-79", (df["metacritic"] >= 70) & (df["metacritic"] < 80)),
        ("80-89", (df["metacritic"] >= 80) & (df["metacritic"] < 90)),
        ("90+", df["metacritic"] >= 90),
    ]
    buckets = []
    for label, mask in bands:
        sub = df.loc[mask, "positive_rate"]
        buckets.append(
            {
                "metacritic_band": label,
                "n": int(len(sub)),
                "avg_positive_rate": _r(float(sub.mean()), 4) if len(sub) else None,
            }
        )

    div = df.assign(_abs=abs_diff).sort_values(
        ["_abs", "appid"], ascending=[False, True]
    ).head(10)
    top_divergences = [
        {
            "appid": int(r.appid),
            "name": r.name,
            "metacritic": int(r.metacritic),
            "positive_rate": _r(float(r.positive_rate), 4),
            "diff_pp": _r(float(r.diff_pp), 4),
        }
        for r in div.itertuples(index=False)
    ]

    return {
        "n": n,
        "coverage_rate": _r(n / total_games, 4) if total_games else 0.0,
        "pearson": pearson,
        "spearman": spearman,
        "mean_abs_diff_pp": mean_abs,
        "median_abs_diff_pp": median_abs,
        "buckets": buckets,
        "top_divergences": top_divergences,
    }


def _publisher_empty() -> dict:
    return {
        "total_publishers": 0,
        "total_reviews": 0,
        "top_publishers": [],
        "cr5": 0.0,
        "cr10": 0.0,
        "cr20": 0.0,
        "hhi": 0.0,
    }


def publisher_concentration(db_path: str | Path | None = None) -> dict:
    """发行商评论量集中度（结果带缓存）。

    - 过滤 publisher 为 NULL / 空串 / 纯空白的行；按 publisher 原字符串分组
      （publisher 含逗号的多发行商按原字符串视为同一发行商，不做拆分）；
    - reviews = SUM(positive + negative)，games = COUNT(*)；
    - share = reviews / 全部有效行评论总量；
    - top_publishers 按 reviews 降序取前 20（同值按 publisher 升序）；
    - cr5/cr10/cr20 为前 5/10/20 发行商评论量份额（0–1，保留 4 位）；
    - hhi = SUM(share^2) * 10000（保留 1 位）。
    """
    return _cached(
        ("publisher_concentration",) + _db_signature(db_path),
        lambda: _publisher_concentration_impl(db_path),
    )


def _publisher_concentration_impl(db_path: str | Path | None = None) -> dict:
    try:
        with closing(_connect(db_path)) as conn:
            rows = conn.execute(
                "SELECT publisher, COUNT(*) AS games, "
                "COALESCE(SUM(COALESCE(positive, 0) + COALESCE(negative, 0)), 0) AS reviews "
                "FROM games WHERE publisher IS NOT NULL AND TRIM(publisher) <> '' "
                "GROUP BY publisher"
            ).fetchall()
    except sqlite3.Error:
        return _publisher_empty()

    if not rows:
        return _publisher_empty()

    items = [
        {"publisher": str(pub), "games": int(games), "reviews": int(reviews or 0)}
        for pub, games, reviews in rows
    ]
    total_reviews = sum(it["reviews"] for it in items)
    if total_reviews <= 0:
        return {
            "total_publishers": len(items),
            "total_reviews": 0,
            "top_publishers": [
                {
                    "publisher": it["publisher"],
                    "games": it["games"],
                    "reviews": it["reviews"],
                    "share": 0.0,
                }
                for it in sorted(
                    items, key=lambda d: (-d["reviews"], d["publisher"])
                )[:20]
            ],
            "cr5": 0.0,
            "cr10": 0.0,
            "cr20": 0.0,
            "hhi": 0.0,
        }

    for it in items:
        it["share_raw"] = it["reviews"] / total_reviews
    items.sort(key=lambda d: (-d["reviews"], d["publisher"]))

    shares_desc = [it["share_raw"] for it in items]

    def _cr(k: int) -> float:
        return _r(sum(shares_desc[:k]), 4) or 0.0

    hhi = _r(sum(s * s for s in shares_desc) * 10000.0, 1) or 0.0

    top_publishers = [
        {
            "publisher": it["publisher"],
            "games": it["games"],
            "reviews": it["reviews"],
            "share": _r(it["share_raw"], 4),
        }
        for it in items[:20]
    ]

    return {
        "total_publishers": len(items),
        "total_reviews": int(total_reviews),
        "top_publishers": top_publishers,
        "cr5": _cr(5),
        "cr10": _cr(10),
        "cr20": _cr(20),
        "hhi": hhi,
    }


# ---------------------------------------------------------------- v3：AI 披露 / DLC 结构 / 详情覆盖度
_DLC_BUCKETS = ["0", "1-2", "3-5", "6-20", "21+"]


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    vals = sorted(values)
    n = len(vals)
    mid = n // 2
    if n % 2:
        return float(vals[mid])
    return (vals[mid - 1] + vals[mid]) / 2.0


def ai_disclosure(db_path: str | Path | None = None) -> dict:
    """AI 使用披露统计（games.uses_ai=1 表示开发商在商店页披露使用 AI）。

    - total_games / disclosed / share；
    - review_rate：披露组 vs 未披露组（uses_ai=0，含未知）的好评率均值/中位数与均价；
    - by_year：按 release_year 的 games / disclosed / share（含全部年份，近年样本少请看 games）；
    - by_genre：按 games 降序前 10 个品类的 games / disclosed / share；
    - disclosed_games：按评论数降序前 10 款披露游戏（ai_disclosure 截断 200 字）。
    """
    return _cached(
        ("ai_disclosure",) + _db_signature(db_path),
        lambda: _ai_disclosure_impl(db_path),
    )


def _ai_disclosure_impl(db_path: str | Path | None = None) -> dict:
    with closing(_connect(db_path)) as conn:
        total = int(conn.execute("SELECT COUNT(*) FROM games").fetchone()[0])
        disclosed = int(
            conn.execute("SELECT COUNT(*) FROM games WHERE uses_ai = 1").fetchone()[0]
        )
        year_rows = conn.execute(
            "SELECT release_year, COUNT(*), "
            "COALESCE(SUM(CASE WHEN uses_ai = 1 THEN 1 ELSE 0 END), 0) "
            "FROM games WHERE release_year IS NOT NULL "
            "GROUP BY release_year ORDER BY release_year"
        ).fetchall()
        rate_rows = conn.execute(
            "SELECT uses_ai, positive_rate, price FROM games "
            "WHERE positive_rate IS NOT NULL"
        ).fetchall()
        genre_rows = conn.execute("SELECT genres, uses_ai FROM games").fetchall()
        top_rows = conn.execute(
            "SELECT appid, name, release_year, positive_rate, ai_disclosure "
            "FROM games WHERE uses_ai = 1 "
            "ORDER BY COALESCE(positive, 0) + COALESCE(negative, 0) DESC, appid ASC "
            "LIMIT 10"
        ).fetchall()

    groups: dict[int, dict[str, list[float]]] = {
        0: {"pr": [], "price": []},
        1: {"pr": [], "price": []},
    }
    for uses_ai, pr, price in rate_rows:
        g = groups[1 if int(uses_ai or 0) == 1 else 0]
        g["pr"].append(float(pr))
        if price is not None:
            g["price"].append(float(price))

    def _group_stat(g: dict[str, list[float]]) -> dict:
        pr, price = g["pr"], g["price"]
        return {
            "n": len(pr),
            "avg_positive_rate": _r(sum(pr) / len(pr), 4) if pr else None,
            "median_positive_rate": _r(_median(pr), 4),
            "avg_price": _r(sum(price) / len(price), 2) if price else None,
        }

    by_year = [
        {
            "year": int(y),
            "games": int(n),
            "disclosed": int(d),
            "share": _r(d / n, 4) if n else None,
        }
        for y, n, d in year_rows
    ]
    genre_acc: dict[str, list[int]] = {}
    for genres_raw, uses_ai in genre_rows:
        for g in _parse_genres(genres_raw):
            st = genre_acc.setdefault(g, [0, 0])
            st[0] += 1
            if int(uses_ai or 0) == 1:
                st[1] += 1
    by_genre = [
        {
            "genre": g,
            "games": st[0],
            "disclosed": st[1],
            "share": _r(st[1] / st[0], 4) if st[0] else None,
        }
        for g, st in sorted(genre_acc.items(), key=lambda kv: (-kv[1][0], kv[0]))[:10]
    ]
    return {
        "total_games": total,
        "disclosed": disclosed,
        "share": _r(disclosed / total, 4) if total else 0.0,
        "review_rate": {
            "disclosed": _group_stat(groups[1]),
            "not_disclosed": _group_stat(groups[0]),
        },
        "by_year": by_year,
        "by_genre": by_genre,
        "disclosed_games": [
            {
                "appid": int(a),
                "name": name,
                "release_year": int(y) if y is not None else None,
                "positive_rate": _r(pr, 4),
                "ai_disclosure": str(disc or "")[:200],
            }
            for a, name, y, pr, disc in top_rows
        ],
    }


def dlc_structure(db_path: str | Path | None = None) -> dict:
    """DLC 数量结构：固定 5 档（0 / 1-2 / 3-5 / 6-20 / 21+）的好评率/均价/拥有量 + 总体统计。"""
    return _cached(
        ("dlc_structure",) + _db_signature(db_path),
        lambda: _dlc_structure_impl(db_path),
    )


def _dlc_structure_impl(db_path: str | Path | None = None) -> dict:
    sql = """
        SELECT band, COUNT(*) AS games, AVG(positive_rate) AS avg_pr,
               AVG(price) AS avg_price, AVG(owners_mid) AS avg_owners
        FROM (
            SELECT CASE
                       WHEN COALESCE(dlc_count, 0) <= 0 THEN '0'
                       WHEN dlc_count <= 2 THEN '1-2'
                       WHEN dlc_count <= 5 THEN '3-5'
                       WHEN dlc_count <= 20 THEN '6-20'
                       ELSE '21+'
                   END AS band,
                   positive_rate, price, owners_mid
            FROM games
        )
        GROUP BY band
    """
    with closing(_connect(db_path)) as conn:
        stats = {
            b: (n, pr, price, ow)
            for b, n, pr, price, ow in conn.execute(sql).fetchall()
        }
        dlc_vals = [
            int(x or 0)
            for (x,) in conn.execute("SELECT COALESCE(dlc_count, 0) FROM games")
        ]
    buckets = []
    for band in _DLC_BUCKETS:
        n, pr, price, ow = stats.get(band, (0, None, None, None))
        buckets.append(
            {
                "bucket": band,
                "games": int(n),
                "avg_positive_rate": _r(pr, 4) if n else None,
                "avg_price": _r(price, 2) if n else None,
                "avg_owners_mid": _r(ow, 2) if n else None,
            }
        )
    return {
        "total_games": len(dlc_vals),
        "total_dlc": int(sum(dlc_vals)),
        "mean": _r(sum(dlc_vals) / len(dlc_vals), 2) if dlc_vals else None,
        "median": _r(_median([float(x) for x in dlc_vals]), 2),
        "max": int(max(dlc_vals)) if dlc_vals else 0,
        "games_with_dlc": int(sum(1 for x in dlc_vals if x > 0)),
        "buckets": buckets,
    }


def detail_coverage(db_path: str | Path | None = None) -> dict:
    """详情字段覆盖度：简介/官网/AI 披露文本非空占比。"""
    return _cached(
        ("detail_coverage",) + _db_signature(db_path),
        lambda: _detail_coverage_impl(db_path),
    )


def _detail_coverage_impl(db_path: str | Path | None = None) -> dict:
    with closing(_connect(db_path)) as conn:
        total = int(conn.execute("SELECT COUNT(*) FROM games").fetchone()[0])
        about = int(
            conn.execute(
                "SELECT COUNT(*) FROM games WHERE about_the_game IS NOT NULL AND TRIM(about_the_game) <> ''"
            ).fetchone()[0]
        )
        website = int(
            conn.execute(
                "SELECT COUNT(*) FROM games WHERE website IS NOT NULL AND TRIM(website) <> ''"
            ).fetchone()[0]
        )
        disclosure = int(
            conn.execute(
                "SELECT COUNT(*) FROM games WHERE ai_disclosure IS NOT NULL AND TRIM(ai_disclosure) <> ''"
            ).fetchone()[0]
        )
    return {
        "total_games": total,
        "about_non_empty": about,
        "website_non_empty": website,
        "ai_disclosure_non_empty": disclosure,
        "about_coverage": _r(about / total, 4) if total else 0.0,
        "website_coverage": _r(website / total, 4) if total else 0.0,
    }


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
    _run("metacritic_vs_positive_rate", metacritic_vs_positive_rate)
    _run("publisher_concentration", publisher_concentration)
    _run("ai_disclosure", ai_disclosure)
    _run("dlc_structure", dlc_structure)
    _run("detail_coverage", detail_coverage)
    print(f"\n全部自测完成，总耗时 {(time.perf_counter() - t_all) * 1000:.1f} ms")
