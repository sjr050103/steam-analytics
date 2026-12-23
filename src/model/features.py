"""好评率预测特征工程。

特征（禁止使用 positive / negative / positive_rate 及其直接派生）：
数值：price、initial_price、discount、average_forever、median_forever、
      ccu(log1p)、owners_mid(log1p)、release_year、is_free、has_discount、名称长度
类别：genres 多热（前 15）、tags 多热（前 50）
缺失值统一填 0。
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

TOP_GENRES = 15
TOP_TAGS = 50
MIN_REVIEWS = 20
POSITIVE_THRESHOLD = 0.8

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

    返回 {"X": DataFrame(全数值, 无 NaN), "y": Series, "appids": list[int]}。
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
    return {"X": X, "y": y, "appids": appids}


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


if __name__ == "__main__":
    data = build_features()
    print("n_samples:", len(data["X"]), "n_features:", data["X"].shape[1])
    print("positive_ratio:", round(float(data["y"].mean()), 4))
    print("columns:", list(data["X"].columns))
