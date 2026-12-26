"""C5 偏好推荐模块。

按用户偏好（标签、价格区间、免费、最低好评率）做硬过滤，再按
``0.5 * tag_ratio + 0.3 * positive_rate + 0.2 * owners_norm`` 打分排序。

全库快照（games 行 + 标签倒排 + max(owners_mid)）按 db 文件 (绝对路径, mtime_ns, size)
在模块级缓存，db 更新自动失效；过滤/打分在内存完成，结果与逐次 SQL 查询一致。
"""

from __future__ import annotations

import math
import sqlite3
import threading
from pathlib import Path

# 默认数据库路径：仓库根 / data / steam.db
_DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "data" / "steam.db"
_MAX_TOP = 100

# 全库快照缓存（games 全部行 + 标签倒排 + max(owners_mid)），按 db 文件签名失效。
# 偏好推荐每次请求都要扫描全库候选，缓存后热请求从约 70ms 降到个位数 ms（冷请求一次性建快照）。
_snapshot_lock = threading.Lock()
_snapshot_cache: dict = {"key": None, "data": None}


def _load_snapshot(db_file: Path) -> dict:
    """一次读取全库 games 行与 game_tags 倒排（tag -> [(appid, tag_count), ...]）。"""
    conn = sqlite3.connect(str(db_file))
    try:
        cur = conn.cursor()
        row = cur.execute("SELECT MAX(owners_mid) FROM games").fetchone()
        max_owners_mid = row[0] if row and row[0] is not None else 0
        max_owners_mid = max(0, int(max_owners_mid))
        games = cur.execute(
            "SELECT appid, name, positive_rate, price, release_year, genres, "
            "owners_mid, positive, negative FROM games ORDER BY appid"
        ).fetchall()
        tag_rows = cur.execute(
            "SELECT appid, tag, tag_count FROM game_tags ORDER BY appid, tag"
        ).fetchall()
    finally:
        conn.close()

    tags_by_name: dict[str, list[tuple[int, int]]] = {}
    for appid, tag, tag_count in tag_rows:
        tags_by_name.setdefault(str(tag), []).append(
            (int(appid), int(tag_count) if tag_count is not None else 0)
        )
    return {
        "max_owners_mid": max_owners_mid,
        "games": games,
        "tags_by_name": tags_by_name,
    }


def _get_snapshot(db_file: Path) -> dict:
    """按 (绝对路径, mtime_ns, size) 缓存全库快照；db 更新后自动重建。"""
    stat = db_file.stat()
    key = (str(db_file.resolve()), stat.st_mtime_ns, stat.st_size)
    with _snapshot_lock:
        if _snapshot_cache["key"] == key and _snapshot_cache["data"] is not None:
            return _snapshot_cache["data"]
    data = _load_snapshot(db_file)
    with _snapshot_lock:
        _snapshot_cache["key"] = key
        _snapshot_cache["data"] = data
    return data


def _resolve_db_path(db_path) -> Path:
    if db_path is None:
        return _DEFAULT_DB_PATH
    return Path(db_path)


def _format_positive_rate(positive_rate) -> str:
    """好评率文案，如 0.98 -> '好评率 98.0%'（1 位小数，与页面 pct() 口径一致）。"""
    if positive_rate is None:
        return "好评率暂无"
    return f"好评率 {float(positive_rate) * 100:.1f}%"


def _format_owners(owners_mid) -> str:
    """拥有量文案：>=1 亿用「亿」，>=1 万用「万」，均去尾零，如 150000000 -> '约 1.5 亿玩家拥有'。"""
    if owners_mid is None:
        return "拥有量未知"
    owners = int(owners_mid)
    if owners >= 100_000_000:
        yi = f"{owners / 100_000_000:.2f}".rstrip("0").rstrip(".")
        return f"约 {yi} 亿玩家拥有"
    if owners >= 10000:
        wan = f"{owners / 10000:.1f}".rstrip("0").rstrip(".")
        return f"约 {wan} 万玩家拥有"
    return f"约 {owners} 玩家拥有"


def recommend_by_preference(
    tags: list[str] | None = None,
    price_min: float | None = None,
    price_max: float | None = None,
    min_positive_rate: float | None = None,
    free_only: bool = False,
    top: int = 20,
    db_path=None,
) -> dict:
    """根据偏好推荐游戏。

    返回 ``{"total_candidates": int, "items": [dict, ...]}``。
    """
    db_file = _resolve_db_path(db_path)
    if not db_file.exists():
        raise FileNotFoundError(f"数据库不存在：{db_file}")

    # 清理标签入参：去空白、去空串、去重（保持输入顺序）
    clean_tags: list[str] = []
    if tags is not None:
        if isinstance(tags, str):
            raw_tags = [tags]
        else:
            raw_tags = list(tags)
        seen: set[str] = set()
        for t in raw_tags:
            if t is None:
                continue
            s = str(t).strip()
            if s and s not in seen:
                seen.add(s)
                clean_tags.append(s)

    # top 上限 100，非法值按 0 处理
    try:
        limit = int(top)
    except (TypeError, ValueError):
        limit = 0
    limit = max(0, min(limit, _MAX_TOP))

    snap = _get_snapshot(db_file)
    max_owners_mid = snap["max_owners_mid"]
    owners_denom = math.log10(max_owners_mid + 1) if max_owners_mid > 0 else 0.0

    # 硬过滤（与 SQL 口径一致：price / positive_rate 为 NULL 时任何比较条件都不通过）
    rows = []
    for row in snap["games"]:
        price = row[3]
        if free_only and (price is None or float(price) != 0.0):
            continue
        if price_min is not None and (price is None or float(price) < float(price_min)):
            continue
        if price_max is not None and (price is None or float(price) > float(price_max)):
            continue
        if min_positive_rate is not None and (
            row[2] is None or float(row[2]) < float(min_positive_rate)
        ):
            continue
        rows.append(row)

    # 命中标签（仅当用户给了标签）：从标签倒排直接取，等价于 SQL WHERE tag IN (...)
    tag_hits: dict[int, list[tuple[str, int]]] = {}
    if clean_tags:
        for tag in clean_tags:
            for appid_i, tag_count_i in snap["tags_by_name"].get(tag, ()):
                tag_hits.setdefault(appid_i, []).append((tag, tag_count_i))

    n_tags = len(clean_tags)
    # 第一阶段：只算排序键与必要字段（不构造 dict / 不拼接文案），降低全量候选的开销
    scored: list[tuple] = []

    for row in rows:
        (
            appid,
            name,
            positive_rate,
            price,
            release_year,
            genres,
            owners_mid,
            positive,
            negative,
        ) = row
        appid = int(appid)

        if n_tags > 0:
            hits = tag_hits.get(appid)
            if not hits:
                # OR 语义：一个标签都没命中则淘汰
                continue
            # 按候选游戏 tag_count 降序；同计数按标签名升序保证确定性
            hits_sorted = sorted(hits, key=lambda x: (-x[1], x[0]))
            matched_tags = [t for t, _ in hits_sorted]
        else:
            matched_tags = []

        tag_ratio = (len(matched_tags) / n_tags) if n_tags > 0 else 0.0

        pr = float(positive_rate) if positive_rate is not None else None
        pr_for_score = pr if pr is not None else 0.0

        owners_int = int(owners_mid) if owners_mid is not None else None
        if owners_int is not None and owners_int > 0 and owners_denom > 0:
            owners_norm = math.log10(owners_int + 1) / owners_denom
        else:
            owners_norm = 0.0

        score = round(0.5 * tag_ratio + 0.3 * pr_for_score + 0.2 * owners_norm, 4)
        reviews_total = int(positive or 0) + int(negative or 0)
        scored.append(
            (
                score,
                reviews_total,
                appid,
                matched_tags,
                tag_ratio,
                pr,
                pr_for_score,
                price,
                release_year,
                genres,
                owners_int,
                owners_norm,
                str(name),
            )
        )

    total_candidates = len(scored)

    # 排序：score 降序、reviews_total 降序、appid 升序（与历史实现一致）
    scored.sort(key=lambda x: (-x[0], -x[1], x[2]))
    top_rows = scored[:limit]

    # 第二阶段：只为最终 top 构造返回 dict 与推荐理由文案
    top_items: list[dict] = []
    for (
        score,
        _reviews_total,
        appid,
        matched_tags,
        tag_ratio,
        pr,
        pr_for_score,
        price,
        release_year,
        genres,
        owners_int,
        owners_norm,
        name,
    ) in top_rows:
        score_breakdown = {
            "tag_match": round(0.5 * tag_ratio, 4),
            "positive_rate": round(0.3 * pr_for_score, 4),
            "owners": round(0.2 * owners_norm, 4),
        }
        # 推荐理由：有命中标签 -> 标签段；否则省略；好评率与拥有量段始终存在
        parts: list[str] = []
        if matched_tags:
            parts.append("匹配标签：" + " / ".join(matched_tags))
        parts.append(_format_positive_rate(pr))
        parts.append(_format_owners(owners_int))
        reason = "；".join(parts)

        price_val = round(float(price), 2) if price is not None else None

        top_items.append(
            {
                "appid": appid,
                "name": name,
                "score": score,
                "score_breakdown": score_breakdown,
                "matched_tags": matched_tags,
                "reason": reason,
                "positive_rate": round(pr, 4) if pr is not None else None,
                "price": price_val,
                "release_year": int(release_year) if release_year is not None else None,
                "genres": str(genres) if genres is not None else None,
                "owners_mid": owners_int,
            }
        )

    return {"total_candidates": int(total_candidates), "items": top_items}


if __name__ == "__main__":
    import json
    import time

    def _show(title: str, result: dict, expect_max: int | None = None) -> None:
        items = result["items"]
        print(f"\n=== {title} ===")
        print(f"total_candidates={result['total_candidates']}, returned={len(items)}")
        if expect_max is not None:
            assert len(items) <= expect_max, f"返回条数 {len(items)} 超过上限 {expect_max}"
        for it in items[:3]:
            print(
                f"  appid={it['appid']} name={it['name']!r} score={it['score']} "
                f"breakdown={it['score_breakdown']} "
                f"matched_tags={it['matched_tags']} reason={it['reason']}"
            )
        # 纯 Python 可 JSON 序列化 + 字段齐全检查
        json.dumps(result, ensure_ascii=False)
        for it in items:
            assert set(it.keys()) == {
                "appid", "name", "score", "score_breakdown", "matched_tags", "reason",
                "positive_rate", "price", "release_year", "genres", "owners_mid",
            }, it.keys()
            assert it["reason"], "reason 不能为空"
            assert isinstance(it["appid"], int)
            assert isinstance(it["score"], float)
            assert isinstance(it["matched_tags"], list)

    t0 = time.perf_counter()

    # ① 标签 + 价格上限 + 最低好评率
    r1 = recommend_by_preference(
        tags=["Roguelike", "Indie"], price_max=20, min_positive_rate=0.85, top=20
    )
    _show("① tags=['Roguelike','Indie'], price_max=20, min_positive_rate=0.85, top=20", r1, 20)

    # ② 仅免费
    r2 = recommend_by_preference(free_only=True, top=10)
    _show("② free_only=True, top=10", r2, 10)
    for it in r2["items"]:
        assert it["price"] == 0.0, it

    # ③ 无条件
    r3 = recommend_by_preference(tags=None, top=5)
    _show("③ tags=None, top=5", r3, 5)
    for it in r3["items"]:
        assert it["matched_tags"] == [], it

    # ④ 空结果
    r4 = recommend_by_preference(price_min=99999)
    _show("④ price_min=99999（空结果）", r4)
    assert r4["total_candidates"] == 0 and r4["items"] == [], r4

    # ⑤ top 上限 100
    r5 = recommend_by_preference(top=500)
    _show("⑤ top=500（应截到 100）", r5, 100)
    assert len(r5["items"]) == 100, f"期望 100 条，实际 {len(r5['items'])}"

    elapsed = time.perf_counter() - t0
    print(f"\n全部自测通过，总耗时 {elapsed:.3f}s")
