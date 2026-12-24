"""C4 相似推荐模块。

以 game_tags 的 tag 为词、每个游戏为文档构建 TF-IDF 向量（TF=词频，IDF=ln((1+N)/(1+df))+1，
L2 归一化），以余弦相似度作为 score 推荐相似游戏。

TF-IDF 矩阵与游戏元数据在模块级缓存，按 db 文件 mtime 失效。
"""

from __future__ import annotations

import math
import sqlite3
import threading
from pathlib import Path

import numpy as np

_DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "data" / "steam.db"
_MAX_TOP = 50
_COMMON_TAG_LIMIT = 3
_SHARED_TAG_LIMIT = 5

_cache_lock = threading.Lock()
_cache: dict = {"key": None, "data": None}


def _resolve_db_path(db_path) -> Path:
    if db_path is None:
        return _DEFAULT_DB_PATH
    return Path(db_path).resolve()


def _load_model(db_path: Path) -> dict:
    """从数据库加载游戏元数据、标签与 TF-IDF 矩阵。"""
    conn = sqlite3.connect(str(db_path))
    try:
        games = conn.execute(
            "SELECT appid, name, positive, negative, positive_rate, price, "
            "release_year, genres FROM games ORDER BY appid"
        ).fetchall()
        tag_rows = conn.execute(
            "SELECT appid, tag, tag_count FROM game_tags ORDER BY appid, tag"
        ).fetchall()
    finally:
        conn.close()

    appid_to_idx: dict[int, int] = {}
    appids = np.empty(len(games), dtype=np.int64)
    names: list[str] = []
    reviews_total = np.zeros(len(games), dtype=np.int64)
    positive_rate = np.full(len(games), np.nan, dtype=np.float64)
    price = np.zeros(len(games), dtype=np.float64)
    release_year: list[int | None] = []
    genres: list[str | None] = []
    tags_per_game: list[list[str]] = [[] for _ in games]
    tag_count_per_game: list[dict[str, int]] = [{} for _ in games]

    for i, (appid, name, pos, neg, pr, prc, year, gnr) in enumerate(games):
        appid_to_idx[int(appid)] = i
        appids[i] = int(appid)
        names.append(name)
        reviews_total[i] = int(pos or 0) + int(neg or 0)
        if pr is not None:
            positive_rate[i] = float(pr)
        price[i] = float(prc) if prc is not None else 0.0
        release_year.append(int(year) if year is not None else None)
        genres.append(gnr if gnr else None)

    for appid, tag, tag_count in tag_rows:
        idx = appid_to_idx.get(int(appid))
        if idx is None:
            continue
        tags_per_game[idx].append(tag)
        tag_count_per_game[idx][tag] = int(tag_count or 0)

    # 构建 TF-IDF 矩阵（文档=游戏，词=tag）
    vocab = sorted({tag for tags in tags_per_game for tag in tags})
    tag_to_col = {tag: j for j, tag in enumerate(vocab)}
    n_docs = len(games)
    n_terms = len(vocab)
    matrix = np.zeros((n_docs, n_terms), dtype=np.float32)

    row_idx: list[int] = []
    col_idx: list[int] = []
    for i, tags in enumerate(tags_per_game):
        for tag in tags:
            row_idx.append(i)
            col_idx.append(tag_to_col[tag])

    if row_idx:
        rows = np.asarray(row_idx, dtype=np.int64)
        cols = np.asarray(col_idx, dtype=np.int64)
        df = np.bincount(cols, minlength=n_terms).astype(np.float64)
        idf = np.log((1.0 + n_docs) / (1.0 + df)) + 1.0
        # 每个 (game, tag) 唯一，TF=1
        matrix[rows, cols] = idf[cols].astype(np.float32)
        norms = np.sqrt(np.sum(matrix.astype(np.float64) ** 2, axis=1))
        nonzero = norms > 0
        matrix[nonzero] /= norms[nonzero, None].astype(np.float32)

    return {
        "appid_to_idx": appid_to_idx,
        "appids": appids,
        "names": names,
        "reviews_total": reviews_total,
        "positive_rate": positive_rate,
        "price": price,
        "release_year": release_year,
        "genres": genres,
        "tags_per_game": tags_per_game,
        "tag_count_per_game": tag_count_per_game,
        "matrix": matrix,
    }


def _get_model(db_path: Path) -> dict:
    mtime = db_path.stat().st_mtime_ns
    key = (str(db_path), mtime)
    with _cache_lock:
        if _cache["key"] == key and _cache["data"] is not None:
            return _cache["data"]
    data = _load_model(db_path)
    with _cache_lock:
        _cache["key"] = key
        _cache["data"] = data
    return data


def _build_item(
    idx: int,
    score: float,
    common_tags: list[str],
    shared_tags: list[str],
    model: dict,
) -> dict:
    genres = model["genres"][idx]
    if shared_tags:
        reason = "共同标签：" + "、".join(shared_tags)
    else:
        reason = "标签相似度较低"

    pr = model["positive_rate"][idx]
    positive_rate = None if math.isnan(pr) else round(float(pr), 4)

    return {
        "appid": int(model["appids"][idx]),
        "name": model["names"][idx],
        "score": round(float(score), 4),
        "common_tags": common_tags,
        "shared_tags": shared_tags,
        "reason": reason,
        "positive_rate": positive_rate,
        "price": round(float(model["price"][idx]), 2),
        "release_year": model["release_year"][idx],
        "genres": genres,
    }


def similar_games(appid: int, top: int = 10, db_path=None) -> dict | None:
    """返回与给定 appid 最相似的 top 个游戏；appid 不存在时返回 None。"""
    path = _resolve_db_path(db_path)
    if not path.exists():
        return None
    model = _get_model(path)

    try:
        appid_int = int(appid)
    except (TypeError, ValueError):
        return None
    src_idx = model["appid_to_idx"].get(appid_int)
    if src_idx is None:
        return None

    try:
        top_n = int(top)
    except (TypeError, ValueError):
        top_n = 10
    top_n = max(0, min(top_n, _MAX_TOP))

    n_docs = len(model["names"])
    matrix = model["matrix"]
    scores = matrix @ matrix[src_idx]  # 行向量已 L2 归一化，点积即余弦相似度
    scores = np.clip(scores.astype(np.float64), 0.0, 1.0)
    scores = np.round(scores, 4)
    scores[src_idx] = -1.0  # 排除自身

    appids = model["appids"]
    reviews_total = model["reviews_total"]
    order = np.lexsort((appids, -reviews_total, -scores))

    src_tags = set(model["tags_per_game"][src_idx])

    items: list[dict] = []
    for idx in order:
        if len(items) >= top_n:
            break
        idx = int(idx)
        if idx == src_idx:
            continue
        cand_tags = model["tags_per_game"][idx]
        if src_tags:
            cand_counts = model["tag_count_per_game"][idx]
            common = [t for t in cand_tags if t in src_tags]
            # shared_tags：全部共同标签按标签名升序，取最多 5 个（确定性）
            shared_tags = sorted(common)[:_SHARED_TAG_LIMIT]
            # 按候选游戏 tag_count 降序，tag 升序保证确定性；取最多 3 个
            common.sort(key=lambda t: (-cand_counts.get(t, 0), t))
            common = common[:_COMMON_TAG_LIMIT]
        else:
            common = []
            shared_tags = []
        items.append(_build_item(idx, float(scores[idx]), common, shared_tags, model))

    return {
        "appid": appid_int,
        "name": model["names"][src_idx],
        "items": items,
    }


if __name__ == "__main__":
    import json
    import time

    test_ids = [730, 570, 105600, 1145360]
    for tid in test_ids:
        res = similar_games(tid, top=10)
        if res is None:
            print(f"[{tid}] -> None")
            continue
        print(f"\n=== {tid} {res['name']} (items={len(res['items'])}) ===")
        for item in res["items"][:3]:
            print(
                f"  {item['appid']} {item['name']} | score={item['score']} "
                f"| common_tags={item['common_tags']} | shared_tags={item['shared_tags']} "
                f"| reason={item['reason']} "
                f"| pr={item['positive_rate']} price={item['price']} "
                f"year={item['release_year']} genres={item['genres']}"
            )

    missing = similar_games(999999999, top=10)
    print(f"\n[999999999] -> {missing}")

    # JSON 可序列化检查
    sample = similar_games(730, top=10)
    json.dumps(sample, ensure_ascii=False)
    print("[json.dumps] OK")

    # 10 次平均耗时（含首次加载缓存）
    t0 = time.perf_counter()
    similar_games(730, top=10)
    first = time.perf_counter() - t0

    times = []
    for _ in range(10):
        t = time.perf_counter()
        similar_games(730, top=10)
        times.append(time.perf_counter() - t)
    avg = sum(times) / len(times)
    print(f"[perf] first_call={first * 1000:.1f} ms, avg_10={avg * 1000:.1f} ms, max_10={max(times) * 1000:.1f} ms")
