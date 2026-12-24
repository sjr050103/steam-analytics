"""好评率预测特征工程。

特征（禁止使用 positive / negative / positive_rate 及其直接派生）：
数值：price、initial_price、discount、average_forever、median_forever、
      ccu(log1p)、owners_mid(log1p)、release_year、is_free、has_discount、名称长度
类别：genres 多热（前 15）、tags 多热（前 50）
缺失值统一填 0。
"""

from __future__ import annotations

import bisect
import re
import sqlite3
import threading
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

TOP_GENRES = 15
TOP_TAGS = 50
TOP_CATEGORIES = 12
MIN_REVIEWS = 20
POSITIVE_THRESHOLD = 0.8

PRE_NUMERIC_FEATURES = [
    "price",
    "initial_price",
    "is_free",
    "release_year",
    "name_length",
    "name_words",
    "achievements",
    "platforms_count",
    "categories_count",
    "languages_count",
    "required_age",
    "developer_prior_positive_rate",
    "developer_history_count",
]

NUMERIC_FEATURES = [
    "price",
    "initial_price",
    "discount",
    "average_forever",
    "median_forever",
    "ccu_log",
    "owners_mid_log",
    "release_year",
    "is_free",
    "has_discount",
    "name_length",
]


def default_db_path() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "steam.db"


def _sanitize(name: str) -> str:
    return re.sub(r"[^0-9a-zA-Z]+", "_", str(name)).strip("_")


def _split_genres(raw: Any) -> list[str]:
    if raw is None or (isinstance(raw, float) and np.isnan(raw)):
        return []
    return [g.strip() for g in str(raw).split(",") if g.strip()]


def _to_float(value: Any) -> float:
    if value is None:
        return 0.0
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0
    return 0.0 if np.isnan(v) or np.isinf(v) else v


def _numeric_row(rec: dict[str, Any]) -> dict[str, float]:
    price = _to_float(rec.get("price"))
    initial_price = _to_float(rec.get("initial_price"))
    discount = _to_float(rec.get("discount"))
    return {
        "price": price,
        "initial_price": initial_price,
        "discount": discount,
        "average_forever": _to_float(rec.get("average_forever")),
        "median_forever": _to_float(rec.get("median_forever")),
        "ccu_log": float(np.log1p(max(_to_float(rec.get("ccu")), 0.0))),
        "owners_mid_log": float(np.log1p(max(_to_float(rec.get("owners_mid")), 0.0))),
        "release_year": _to_float(rec.get("release_year")),
        "is_free": 1.0 if price == 0 else 0.0,
        "has_discount": 1.0 if discount > 0 else 0.0,
        "name_length": float(len(str(rec.get("name") or ""))),
    }


def _build_frame(
    records: list[dict[str, Any]],
    tags_map: dict[int, list[str]],
    top_genres: list[str],
    top_tags: list[str],
) -> pd.DataFrame:
    genre_cols = {f"genre_{_sanitize(g)}": g for g in top_genres}
    tag_cols = {f"tag_{_sanitize(t)}": t for t in top_tags}
    rows: list[dict[str, float]] = []
    for rec in records:
        row = _numeric_row(rec)
        appid = int(rec["appid"])
        genres = set(_split_genres(rec.get("genres")))
        tags = set(tags_map.get(appid, []))
        for col, g in genre_cols.items():
            row[col] = 1.0 if g in genres else 0.0
        for col, t in tag_cols.items():
            row[col] = 1.0 if t in tags else 0.0
        rows.append(row)
    columns = NUMERIC_FEATURES + list(genre_cols) + list(tag_cols)
    df = pd.DataFrame(rows, columns=columns).astype(float).fillna(0.0)
    return df


def _fetch_sample(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT appid, name, positive_rate, owners_mid, price, initial_price,
               discount, average_forever, median_forever, ccu, genres, release_year
        FROM games
        WHERE (COALESCE(positive, 0) + COALESCE(negative, 0)) >= ?
          AND positive_rate IS NOT NULL
        ORDER BY appid
        """,
        (MIN_REVIEWS,),
    )
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def _fetch_tags(conn: sqlite3.Connection, appids: set[int] | None = None) -> dict[int, list[str]]:
    tags_map: dict[int, list[str]] = {}
    for appid, tag in conn.execute("SELECT appid, tag FROM game_tags"):
        if appids is not None and appid not in appids:
            continue
        tags_map.setdefault(int(appid), []).append(str(tag))
    return tags_map


def _top_values(series: list[str], k: int) -> list[str]:
    counts: dict[str, int] = {}
    for v in series:
        counts[v] = counts.get(v, 0) + 1
    return [k_ for k_, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:k]]


def compute_top_lists(db_path: str | Path | None = None) -> tuple[list[str], list[str]]:
    """按与 build_features 相同的口径返回 (top_genres, top_tags) 原始字符串列表。"""
    path = Path(db_path) if db_path is not None else default_db_path()
    conn = sqlite3.connect(str(path))
    try:
        records = _fetch_sample(conn)
        appids_set = {int(r["appid"]) for r in records}
        tags_map = _fetch_tags(conn, appids_set)
    finally:
        conn.close()

    all_genres: list[str] = []
    for r in records:
        all_genres.extend(_split_genres(r.get("genres")))
    all_tags: list[str] = []
    for appid in appids_set:
        all_tags.extend(tags_map.get(appid, []))
    return _top_values(all_genres, TOP_GENRES), _top_values(all_tags, TOP_TAGS)


def build_features(db_path: str | Path | None = None) -> dict:
    """构建训练特征。

    返回 {"X": DataFrame(全数值, 无 NaN), "y": Series, "appids": list[int], "feature_names": list[str]}。
    """
    path = Path(db_path) if db_path is not None else default_db_path()
    conn = sqlite3.connect(str(path))
    try:
        records = _fetch_sample(conn)
        appids_set = {int(r["appid"]) for r in records}
        tags_map = _fetch_tags(conn, appids_set)
    finally:
        conn.close()

    all_genres: list[str] = []
    for r in records:
        all_genres.extend(_split_genres(r.get("genres")))
    all_tags: list[str] = []
    for appid in appids_set:
        all_tags.extend(tags_map.get(appid, []))

    top_genres = _top_values(all_genres, TOP_GENRES)
    top_tags = _top_values(all_tags, TOP_TAGS)

    X = _build_frame(records, tags_map, top_genres, top_tags)
    y = pd.Series(
        [1 if _to_float(r["positive_rate"]) >= POSITIVE_THRESHOLD else 0 for r in records],
        name="y",
        dtype=int,
    )
    appids = [int(r["appid"]) for r in records]
    return {"X": X, "y": y, "appids": appids, "feature_names": list(X.columns)}


def build_single_features(
    appid: int,
    top_genres: list[str],
    top_tags: list[str],
    feature_names: list[str] | None = None,
    db_path: str | Path | None = None,
) -> dict | None:
    """为单个 appid 构建特征行；appid 不存在返回 None。"""
    path = Path(db_path) if db_path is not None else default_db_path()
    conn = sqlite3.connect(str(path))
    try:
        cur = conn.execute(
            """
            SELECT appid, name, owners_mid, price, initial_price, discount,
                   average_forever, median_forever, ccu, genres, release_year
            FROM games WHERE appid = ?
            """,
            (int(appid),),
        )
        cols = [d[0] for d in cur.description]
        row = cur.fetchone()
        if row is None:
            return None
        rec = dict(zip(cols, row))
        tags = [str(t) for (t,) in conn.execute("SELECT tag FROM game_tags WHERE appid = ?", (int(appid),))]
    finally:
        conn.close()

    df = _build_frame([rec], {int(appid): tags}, top_genres, top_tags)
    if feature_names is not None:
        df = df.reindex(columns=feature_names, fill_value=0.0)
    return {"name": str(rec.get("name") or ""), "features": df}


def _fetch_pre_release_sample(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT appid, name, developer, positive_rate, price, initial_price,
               release_year, achievements, windows, mac, linux, categories,
               languages_count, required_age, genres
        FROM games
        WHERE (COALESCE(positive, 0) + COALESCE(negative, 0)) >= ?
          AND positive_rate IS NOT NULL
        ORDER BY appid
        """,
        (MIN_REVIEWS,),
    )
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def _fetch_prior_records(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT appid, developer, release_year, positive_rate
        FROM games
        WHERE (COALESCE(positive, 0) + COALESCE(negative, 0)) >= ?
          AND positive_rate IS NOT NULL
        ORDER BY appid
        """,
        (MIN_REVIEWS,),
    )
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def _year_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if np.isnan(v) or np.isinf(v):
        return None
    return int(v)


def _dev_key(rec: dict[str, Any]) -> str:
    dev = rec.get("developer")
    return "" if dev is None else str(dev)


def _build_prior_context(records: list[dict[str, Any]]) -> dict[str, Any]:
    """构建开发商历史口碑与全站历史均值的查询上下文（严格按 release_year < 当前年）。"""
    rates = [_to_float(r.get("positive_rate")) for r in records]
    global_mean = float(np.mean(rates)) if rates else 0.0
    dev_map: dict[str, list[tuple[int, float]]] = {}
    year_pairs: list[tuple[int, float]] = []
    for rec, rate in zip(records, rates):
        year = _year_int(rec.get("release_year"))
        if year is None:
            continue
        year_pairs.append((year, rate))
        dev_map.setdefault(_dev_key(rec), []).append((year, rate))
    year_pairs.sort(key=lambda p: p[0])
    years = [p[0] for p in year_pairs]
    prefix = [0.0]
    for _, rate in year_pairs:
        prefix.append(prefix[-1] + rate)
    return {
        "global_mean": global_mean,
        "dev_map": dev_map,
        "years": years,
        "prefix": prefix,
    }


# 开发商历史上下文缓存：key=(db 绝对路径, mtime_ns, size)，库更新自动失效
_PRIOR_CTX_CACHE: dict[tuple[str, int, int], dict[str, Any]] = {}
_PRIOR_CTX_LOCK = threading.Lock()
_PRIOR_CTX_MAX = 8


def _prior_context_cached(path: Path, conn: sqlite3.Connection) -> dict[str, Any]:
    """按 db 文件 (路径, mtime, 大小) 缓存开发商历史上下文，避免单款推理每次全表扫描。"""
    key = None
    try:
        st = path.stat()
        key = (str(path.resolve()), st.st_mtime_ns, st.st_size)
    except OSError:
        pass
    if key is not None:
        with _PRIOR_CTX_LOCK:
            cached = _PRIOR_CTX_CACHE.get(key)
        if cached is not None:
            return cached
    ctx = _build_prior_context(_fetch_prior_records(conn))
    if key is not None:
        with _PRIOR_CTX_LOCK:
            if len(_PRIOR_CTX_CACHE) >= _PRIOR_CTX_MAX:
                _PRIOR_CTX_CACHE.clear()
            _PRIOR_CTX_CACHE[key] = ctx
    return ctx


def _developer_prior(rec: dict[str, Any], ctx: dict[str, Any]) -> tuple[float, int]:
    year = _year_int(rec.get("release_year"))
    if year is None:
        return ctx["global_mean"], 0
    dev_rates = [rate for (y, rate) in ctx["dev_map"].get(_dev_key(rec), []) if y < year]
    if dev_rates:
        return float(np.mean(dev_rates)), len(dev_rates)
    idx = bisect.bisect_left(ctx["years"], year)
    if idx > 0:
        return float(ctx["prefix"][idx] / idx), 0
    return ctx["global_mean"], 0


def _pre_release_numeric_row(
    rec: dict[str, Any], prior_rate: float, prior_count: int
) -> dict[str, float]:
    price = _to_float(rec.get("price"))
    initial_price = _to_float(rec.get("initial_price"))
    name = str(rec.get("name") or "")
    categories = _split_genres(rec.get("categories"))
    platforms = sum(
        1 for key in ("windows", "mac", "linux") if _to_float(rec.get(key)) > 0
    )
    return {
        "price": price,
        "initial_price": initial_price,
        "is_free": 1.0 if price == 0 else 0.0,
        "release_year": _to_float(rec.get("release_year")),
        "name_length": float(len(name)),
        "name_words": float(len(name.split())),
        "achievements": _to_float(rec.get("achievements")),
        "platforms_count": float(platforms),
        "categories_count": float(len(categories)),
        "languages_count": _to_float(rec.get("languages_count")),
        "required_age": _to_float(rec.get("required_age")),
        "developer_prior_positive_rate": float(prior_rate),
        "developer_history_count": float(prior_count),
    }


def _build_pre_release_frame(
    records: list[dict[str, Any]],
    tags_map: dict[int, list[str]],
    top_genres: list[str],
    top_tags: list[str],
    top_categories: list[str],
    ctx: dict[str, Any],
) -> pd.DataFrame:
    genre_cols = {f"genre_{_sanitize(g)}": g for g in top_genres}
    tag_cols = {f"tag_{_sanitize(t)}": t for t in top_tags}
    category_cols = {f"category_{_sanitize(c)}": c for c in top_categories}
    rows: list[dict[str, float]] = []
    for rec in records:
        prior_rate, prior_count = _developer_prior(rec, ctx)
        row = _pre_release_numeric_row(rec, prior_rate, prior_count)
        appid = int(rec["appid"])
        genres = set(_split_genres(rec.get("genres")))
        tags = set(tags_map.get(appid, []))
        categories = set(_split_genres(rec.get("categories")))
        for col, g in genre_cols.items():
            row[col] = 1.0 if g in genres else 0.0
        for col, t in tag_cols.items():
            row[col] = 1.0 if t in tags else 0.0
        for col, c in category_cols.items():
            row[col] = 1.0 if c in categories else 0.0
        rows.append(row)
    columns = (
        PRE_NUMERIC_FEATURES + list(genre_cols) + list(tag_cols) + list(category_cols)
    )
    return pd.DataFrame(rows, columns=columns).astype(float).fillna(0.0)


def _pre_release_top_lists(
    records: list[dict[str, Any]], tags_map: dict[int, list[str]]
) -> tuple[list[str], list[str], list[str]]:
    all_genres: list[str] = []
    all_categories: list[str] = []
    for r in records:
        all_genres.extend(_split_genres(r.get("genres")))
        all_categories.extend(_split_genres(r.get("categories")))
    all_tags: list[str] = []
    for r in records:
        all_tags.extend(tags_map.get(int(r["appid"]), []))
    return (
        _top_values(all_genres, TOP_GENRES),
        _top_values(all_tags, TOP_TAGS),
        _top_values(all_categories, TOP_CATEGORIES),
    )


def compute_pre_release_top_lists(
    db_path: str | Path | None = None,
) -> tuple[list[str], list[str], list[str]]:
    """返回发售前特征的 (top_genres, top_tags, top_categories)。"""
    path = Path(db_path) if db_path is not None else default_db_path()
    conn = sqlite3.connect(str(path))
    try:
        records = _fetch_pre_release_sample(conn)
        appids_set = {int(r["appid"]) for r in records}
        tags_map = _fetch_tags(conn, appids_set)
    finally:
        conn.close()
    return _pre_release_top_lists(records, tags_map)


def build_pre_release_features(db_path: str | Path | None = None) -> dict:
    """构建仅使用发售前信息的特征。

    返回 {"X", "y", "appids", "release_years", "feature_names"}。
    """
    path = Path(db_path) if db_path is not None else default_db_path()
    conn = sqlite3.connect(str(path))
    try:
        records = _fetch_pre_release_sample(conn)
        appids_set = {int(r["appid"]) for r in records}
        tags_map = _fetch_tags(conn, appids_set)
    finally:
        conn.close()

    top_genres, top_tags, top_categories = _pre_release_top_lists(records, tags_map)
    ctx = _build_prior_context(records)
    X = _build_pre_release_frame(
        records, tags_map, top_genres, top_tags, top_categories, ctx
    )
    y = pd.Series(
        [
            1 if _to_float(r["positive_rate"]) >= POSITIVE_THRESHOLD else 0
            for r in records
        ],
        name="y",
        dtype=int,
    )
    appids = [int(r["appid"]) for r in records]
    release_years = [_year_int(r.get("release_year")) for r in records]
    return {
        "X": X,
        "y": y,
        "appids": appids,
        "release_years": release_years,
        "feature_names": list(X.columns),
    }


def build_single_pre_release_features(
    appid: int,
    top_genres: list[str],
    top_tags: list[str],
    top_categories: list[str],
    feature_names: list[str] | None = None,
    db_path: str | Path | None = None,
) -> dict | None:
    """为单个 appid 构建发售前特征行（开发商口碑从 DB 现算）；不存在返回 None。"""
    path = Path(db_path) if db_path is not None else default_db_path()
    conn = sqlite3.connect(str(path))
    try:
        cur = conn.execute(
            """
            SELECT appid, name, developer, price, initial_price, release_year,
                   achievements, windows, mac, linux, categories,
                   languages_count, required_age, genres
            FROM games WHERE appid = ?
            """,
            (int(appid),),
        )
        cols = [d[0] for d in cur.description]
        row = cur.fetchone()
        if row is None:
            return None
        rec = dict(zip(cols, row))
        tags = [
            str(t)
            for (t,) in conn.execute(
                "SELECT tag FROM game_tags WHERE appid = ?", (int(appid),)
            )
        ]
        ctx = _prior_context_cached(path, conn)
    finally:
        conn.close()

    df = _build_pre_release_frame(
        [rec],
        {int(appid): tags},
        top_genres,
        top_tags,
        top_categories,
        ctx,
    )
    if feature_names is not None:
        df = df.reindex(columns=feature_names, fill_value=0.0)
    return {"name": str(rec.get("name") or ""), "features": df}


if __name__ == "__main__":
    data = build_features()
    print("n_samples:", len(data["X"]), "n_features:", data["X"].shape[1])
    print("positive_ratio:", round(float(data["y"].mean()), 4))
    print("columns:", list(data["X"].columns))
