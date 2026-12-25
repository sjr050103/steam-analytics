"""D3 业务模块自动化测试：market / similar / preference / predict。

只读 data/steam.db；不写库、不发网络请求；每个测试独立可跑。
运行（仓库根）：
    D:/anaconda3/python.exe -m pytest tests -q
"""
from __future__ import annotations

import inspect
import json
import math
import os
import sqlite3
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.analysis import market  # noqa: E402
from src.model import predict as predict_mod  # noqa: E402
from src.recommend import preference, similar  # noqa: E402

DB_PATH = ROOT / "data" / "steam.db"
DB_STR = str(DB_PATH)


# ---------------------------------------------------------------- 工具
def _db_query(sql: str, params: tuple = ()) -> list[tuple]:
    """只读查询真实数据库。"""
    conn = sqlite3.connect(f"{DB_PATH.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _db_scalar(sql: str, params: tuple = ()):
    return _db_query(sql, params)[0][0]


def _assert_jsonable(obj):
    json.dumps(obj, ensure_ascii=False)


# ================================================================ market
def test_market_signatures():
    expected = {
        "overview": [("db_path", None)],
        "by_year": [("db_path", None)],
        "by_genre": [("db_path", None), ("top", 10)],
        "price_bands": [("db_path", None)],
        "positive_rate_distribution": [("db_path", None)],
        "top_tags": [("db_path", None), ("top", 20)],
        "top_games": [("db_path", None), ("top", 10), ("by", "reviews")],
    }
    for name, params_expected in expected.items():
        fn = getattr(market, name)
        assert callable(fn), name
        params = list(inspect.signature(fn).parameters.values())
        assert [(p.name, p.default) for p in params] == params_expected, name


def test_market_overview():
    data = market.overview()
    assert set(data.keys()) == {
        "total_games", "total_tags", "avg_positive_rate", "avg_price",
        "avg_playtime_minutes", "free_games", "paid_games",
        "year_min", "year_max", "top_genres",
    }
    assert data["total_games"] == 5000
    assert data["total_tags"] == _db_scalar("SELECT COUNT(DISTINCT tag) FROM game_tags")
    assert data["free_games"] + data["paid_games"] == data["total_games"]
    assert data["free_games"] == _db_scalar("SELECT COUNT(*) FROM games WHERE price = 0")
    assert 0 <= data["avg_positive_rate"] <= 1
    assert data["avg_price"] >= 0
    assert data["avg_playtime_minutes"] >= 0
    assert isinstance(data["year_min"], int) and isinstance(data["year_max"], int)
    assert data["year_min"] <= data["year_max"]
    assert isinstance(data["top_genres"], list) and len(data["top_genres"]) == 10
    for g in data["top_genres"]:
        assert set(g.keys()) == {"genre", "games"}
        assert isinstance(g["genre"], str) and g["genre"]
        assert isinstance(g["games"], int) and g["games"] > 0
    pairs = [(-g["games"], g["genre"]) for g in data["top_genres"]]
    assert pairs == sorted(pairs)


def test_market_by_year():
    data = market.by_year()
    assert isinstance(data, list) and len(data) > 0
    years = [it["year"] for it in data]
    assert years == sorted(years)
    assert len(years) == len(set(years))
    for it in data:
        assert set(it.keys()) == {
            "year", "games", "avg_positive_rate", "avg_price", "total_reviews",
        }
        assert isinstance(it["year"], int)
        assert isinstance(it["games"], int) and it["games"] > 0
        assert it["avg_positive_rate"] is None or 0 <= it["avg_positive_rate"] <= 1
        assert it["avg_price"] >= 0
        assert isinstance(it["total_reviews"], int) and it["total_reviews"] >= 0
    # year 为 NULL 的行排除，其余全部计入
    non_null_years = _db_scalar(
        "SELECT COUNT(*) FROM games WHERE release_year IS NOT NULL"
    )
    assert sum(it["games"] for it in data) == non_null_years == 5000


def test_market_by_genre():
    default = market.by_genre()
    assert isinstance(default, list) and len(default) == 10
    top3 = market.by_genre(top=3)
    assert len(top3) == 3
    assert top3 == default[:3]
    for it in default:
        assert set(it.keys()) == {
            "genre", "games", "avg_positive_rate", "avg_price", "avg_playtime_minutes",
        }
        assert isinstance(it["genre"], str) and it["genre"]
        assert isinstance(it["games"], int) and it["games"] > 0
        assert it["avg_positive_rate"] is None or 0 <= it["avg_positive_rate"] <= 1
        assert it["avg_price"] >= 0
        assert it["avg_playtime_minutes"] >= 0
    pairs = [(-it["games"], it["genre"]) for it in default]
    assert pairs == sorted(pairs)
    assert market.by_genre(top=0) == []
    assert market.by_genre(top=-1) == []


def test_market_price_bands_fixed_7():
    data = market.price_bands()
    expected_bands = [
        "免费", "$0-4.99", "$5-9.99", "$10-19.99",
        "$20-39.99", "$40-99.99", "$100+",
    ]
    assert [b["band"] for b in data] == expected_bands
    for b in data:
        assert set(b.keys()) == {"band", "games", "avg_positive_rate", "avg_owners_mid"}
        assert isinstance(b["games"], int) and b["games"] >= 0
        if b["games"] > 0:
            assert 0 <= b["avg_positive_rate"] <= 1
            assert b["avg_owners_mid"] >= 0
        else:
            assert b["avg_positive_rate"] is None
            assert b["avg_owners_mid"] is None
    assert sum(b["games"] for b in data) == 5000
    assert data[0]["games"] == _db_scalar("SELECT COUNT(*) FROM games WHERE price = 0")


def test_market_positive_rate_distribution_fixed_5():
    data = market.positive_rate_distribution()
    expected = ["0-20%", "20-40%", "40-60%", "60-80%", "80-100%"]
    assert [b["bucket"] for b in data] == expected
    for b in data:
        assert set(b.keys()) == {"bucket", "games"}
        assert isinstance(b["games"], int) and b["games"] >= 0
    # positive_rate 非 NULL 的全部游戏均被计入，合计 5000
    non_null = _db_scalar(
        "SELECT COUNT(*) FROM games WHERE positive_rate IS NOT NULL"
    )
    assert sum(b["games"] for b in data) == non_null == 5000


def test_market_top_tags():
    default = market.top_tags()
    assert isinstance(default, list) and len(default) == 20
    for it in default:
        assert set(it.keys()) == {"tag", "games", "avg_positive_rate"}
        assert isinstance(it["tag"], str) and it["tag"]
        assert isinstance(it["games"], int) and it["games"] > 0
        assert it["avg_positive_rate"] is None or 0 <= it["avg_positive_rate"] <= 1
    pairs = [(-it["games"], it["tag"]) for it in default]
    assert pairs == sorted(pairs)
    assert len(market.top_tags(top=5)) == 5
    assert market.top_tags(top=0) == []


def test_market_top_games():
    expected_keys = {
        "appid", "name", "positive_rate", "price", "release_year",
        "ccu", "reviews_total", "owners_mid",
    }
    default = market.top_games()
    assert isinstance(default, list) and len(default) == 10
    for it in default:
        assert set(it.keys()) == expected_keys
        assert isinstance(it["appid"], int)
        assert isinstance(it["name"], str) and it["name"]
        assert it["price"] >= 0
        assert it["ccu"] >= 0 and it["reviews_total"] >= 0
        assert it["positive_rate"] is None or 0 <= it["positive_rate"] <= 1

    # by=reviews
    by_reviews = market.top_games(top=5, by="reviews")
    assert len(by_reviews) == 5
    vals = [it["reviews_total"] for it in by_reviews]
    assert vals == sorted(vals, reverse=True)
    assert [(-it["reviews_total"], it["appid"]) for it in by_reviews] == sorted(
        (-it["reviews_total"], it["appid"]) for it in by_reviews
    )

    # by=positive_rate：好评率降序，其次 reviews_total 降序
    by_pr = market.top_games(top=10, by="positive_rate")
    assert len(by_pr) == 10
    keys = [(-it["positive_rate"], -it["reviews_total"], it["appid"]) for it in by_pr]
    assert keys == sorted(keys)

    # by=ccu
    by_ccu = market.top_games(top=5, by="ccu")
    assert len(by_ccu) == 5
    vals = [it["ccu"] for it in by_ccu]
    assert vals == sorted(vals, reverse=True)

    assert market.top_games(top=0) == []
    with pytest.raises(ValueError):
        market.top_games(by="bad")


def test_market_results_json_serializable():
    for name in market.__all__:
        result = getattr(market, name)()
        _assert_jsonable(result)


def test_market_explicit_db_path_and_missing_db(tmp_path):
    assert market.overview(db_path=DB_STR) == market.overview()
    assert market.top_tags(db_path=DB_PATH, top=3) == market.top_tags(top=3)
    with pytest.raises(FileNotFoundError):
        market.overview(db_path=str(tmp_path / "not_exists.db"))


# ================================================================ similar
def test_similar_signature():
    params = list(inspect.signature(similar.similar_games).parameters.values())
    assert [(p.name, p.default) for p in params] == [
        ("appid", inspect.Parameter.empty),
        ("top", 10),
        ("db_path", None),
        ("diversify", False),
        ("lambda_", 0.7),
    ]


def test_similar_structure():
    appid = 105600
    result = similar.similar_games(appid, top=5)
    assert result is not None
    assert set(result.keys()) == {"appid", "name", "items", "diversify", "lambda"}
    assert result["diversify"] is False and result["lambda"] is None
    assert result["appid"] == appid
    assert result["name"] == "Terraria"
    assert isinstance(result["items"], list) and len(result["items"]) == 5

    item_keys = {
        "appid", "name", "score", "common_tags", "shared_tags", "reason",
        "positive_rate", "price", "release_year", "genres",
    }
    for it in result["items"]:
        assert set(it.keys()) == item_keys
        assert isinstance(it["appid"], int) and it["appid"] != appid
        assert isinstance(it["name"], str) and it["name"]
        assert 0 <= it["score"] <= 1
        assert isinstance(it["common_tags"], list) and len(it["common_tags"]) <= 3
        assert all(isinstance(t, str) for t in it["common_tags"])
        assert isinstance(it["shared_tags"], list) and len(it["shared_tags"]) <= 5
        assert all(isinstance(t, str) for t in it["shared_tags"])
        # shared_tags 是全部共同标签（最多 5 个），common_tags 是其中按热度取的前 3 个
        assert set(it["common_tags"]) <= set(it["shared_tags"])
        assert isinstance(it["reason"], str) and it["reason"].strip()
        if it["shared_tags"]:
            assert "共同标签" in it["reason"]
        assert it["positive_rate"] is None or 0 <= it["positive_rate"] <= 1
        assert it["price"] >= 0
        assert it["release_year"] is None or isinstance(it["release_year"], int)
        assert it["genres"] is None or isinstance(it["genres"], str)

    scores = [it["score"] for it in result["items"]]
    assert scores == sorted(scores, reverse=True)
    _assert_jsonable(result)


def test_similar_deterministic():
    first = similar.similar_games(730, top=10)
    second = similar.similar_games(730, top=10)
    assert first is not None and second is not None
    assert first == second


def test_similar_excludes_self():
    for appid in (730, 570, 105600, 550):
        result = similar.similar_games(appid, top=20)
        assert result is not None
        assert all(it["appid"] != appid for it in result["items"]), appid


def test_similar_top_handling():
    assert len(similar.similar_games(730, top=0)["items"]) == 0
    assert len(similar.similar_games(730, top=999)["items"]) == 50
    default = similar.similar_games(730)
    assert len(default["items"]) == 10
    assert len(similar.similar_games(730, top=3)["items"]) == 3


def test_similar_nonexistent_returns_none():
    assert similar.similar_games(99999999) is None
    assert similar.similar_games(99999999, top=10, db_path=DB_STR) is None


def test_similar_single_call_under_one_second():
    # 先预热缓存（首次加载 TF-IDF 矩阵），再测单次调用耗时
    similar.similar_games(105600, top=10)
    t0 = time.perf_counter()
    result = similar.similar_games(105600, top=10)
    elapsed = time.perf_counter() - t0
    assert result is not None
    assert elapsed < 1.0, f"similar_games 单次耗时 {elapsed:.3f}s，超过 1s"


def _pairwise_genre_jaccard(items):
    """Top10 列表内部两两类型 Jaccard 的均值（越低越多样）。"""
    sets = [
        {g.strip() for g in (it["genres"] or "").split(",") if g.strip()}
        for it in items
    ]
    vals = []
    for i in range(len(sets)):
        for j in range(i + 1, len(sets)):
            union = sets[i] | sets[j]
            vals.append(len(sets[i] & sets[j]) / len(union) if union else 0.0)
    return sum(vals) / len(vals) if vals else 0.0


def test_similar_diversify_structure_and_determinism():
    div = similar.similar_games(105600, top=10, diversify=True)
    assert div is not None
    assert div["diversify"] is True and div["lambda"] == 0.7
    assert len(div["items"]) == 10
    assert len({it["appid"] for it in div["items"]}) == 10
    assert all(it["appid"] != 105600 for it in div["items"])
    assert div == similar.similar_games(105600, top=10, diversify=True)
    _assert_jsonable(div)


def test_similar_diversify_lambda_one_equals_plain():
    for appid in (730, 105600, 1145360):
        plain = similar.similar_games(appid, top=10)
        same = similar.similar_games(appid, top=10, diversify=True, lambda_=1.0)
        assert [it["appid"] for it in same["items"]] == [it["appid"] for it in plain["items"]]
        assert [it["score"] for it in same["items"]] == [it["score"] for it in plain["items"]]


def test_similar_diversify_lowers_genre_overlap():
    # 取 20 款游戏分别作为源，比较默认 Top10 与 diversify=True 的列表内类型两两 Jaccard 均值
    appids = [it["appid"] for it in similar.similar_games(730, top=20)["items"]]
    base, div = [], []
    for aid in appids:
        base.append(_pairwise_genre_jaccard(similar.similar_games(aid, top=10)["items"]))
        div.append(_pairwise_genre_jaccard(similar.similar_games(aid, top=10, diversify=True)["items"]))
    assert sum(div) / len(div) < sum(base) / len(base)


def test_similar_diversify_edge_cases():
    assert similar.similar_games(730, top=0, diversify=True)["items"] == []
    assert len(similar.similar_games(730, top=3, diversify=True)["items"]) == 3
    assert len(similar.similar_games(730, top=999, diversify=True)["items"]) == 50
    # 越界 lambda 收敛到 [0, 1]
    assert similar.similar_games(730, top=5, diversify=True, lambda_=5)["lambda"] == 1.0
    assert similar.similar_games(730, top=5, diversify=True, lambda_=-1)["lambda"] == 0.0
    assert similar.similar_games(99999999, diversify=True) is None


# ================================================================ preference
def test_preference_signature():
    params = list(
        inspect.signature(preference.recommend_by_preference).parameters.values()
    )
    assert [(p.name, p.default) for p in params] == [
        ("tags", None),
        ("price_min", None),
        ("price_max", None),
        ("min_positive_rate", None),
        ("free_only", False),
        ("top", 20),
        ("db_path", None),
    ]


def test_preference_structure_and_no_filter():
    result = preference.recommend_by_preference()
    assert set(result.keys()) == {"total_candidates", "items"}
    assert result["total_candidates"] == 5000
    assert isinstance(result["items"], list) and len(result["items"]) == 20

    item_keys = {
        "appid", "name", "score", "score_breakdown", "matched_tags", "reason",
        "positive_rate", "price", "release_year", "genres", "owners_mid",
    }
    for it in result["items"]:
        assert set(it.keys()) == item_keys
        assert "_reviews_total" not in it
        assert isinstance(it["appid"], int)
        assert isinstance(it["name"], str) and it["name"]
        assert 0 <= it["score"] <= 1
        assert it["matched_tags"] == []
        assert isinstance(it["reason"], str) and it["reason"].strip()
        assert "匹配标签" not in it["reason"]
        assert "好评率" in it["reason"]
        assert "玩家拥有" in it["reason"]
        # score_breakdown 三项加权贡献之和 ≈ score
        sb = it["score_breakdown"]
        assert set(sb.keys()) == {"tag_match", "positive_rate", "owners"}
        assert all(isinstance(v, (int, float)) and v >= 0 for v in sb.values())
        assert abs(sum(sb.values()) - it["score"]) <= 0.0002
    scores = [it["score"] for it in result["items"]]
    assert scores == sorted(scores, reverse=True)
    _assert_jsonable(result)


def test_preference_hard_filter_free_only():
    result = preference.recommend_by_preference(free_only=True, top=100)
    expected = _db_scalar("SELECT COUNT(*) FROM games WHERE price = 0")
    assert result["total_candidates"] == expected
    assert len(result["items"]) == min(expected, 100)
    assert all(it["price"] == 0 for it in result["items"])


def test_preference_hard_filter_price_range_closed():
    result = preference.recommend_by_preference(price_min=5, price_max=10, top=100)
    expected = _db_scalar(
        "SELECT COUNT(*) FROM games WHERE price >= 5 AND price <= 10"
    )
    assert result["total_candidates"] == expected
    assert all(5 <= it["price"] <= 10 for it in result["items"])

    # 闭区间：price_min == price_max 命中该价位（若存在）
    exact = preference.recommend_by_preference(price_min=10, price_max=10, top=100)
    expected_exact = _db_scalar(
        "SELECT COUNT(*) FROM games WHERE price >= 10 AND price <= 10"
    )
    assert exact["total_candidates"] == expected_exact
    assert all(it["price"] == 10 for it in exact["items"])


def test_preference_hard_filter_min_positive_rate():
    result = preference.recommend_by_preference(min_positive_rate=0.9, top=100)
    expected = _db_scalar(
        "SELECT COUNT(*) FROM games WHERE positive_rate IS NOT NULL AND positive_rate >= 0.9"
    )
    assert result["total_candidates"] == expected
    assert all(
        it["positive_rate"] is not None and it["positive_rate"] >= 0.9
        for it in result["items"]
    )


def test_preference_tags_or_semantics_and_score_formula():
    tags = ["Action", "Indie"]
    result = preference.recommend_by_preference(tags=tags, top=100)
    expected = _db_scalar(
        "SELECT COUNT(DISTINCT appid) FROM game_tags WHERE tag IN ('Action', 'Indie')"
    )
    assert result["total_candidates"] == expected
    assert len(result["items"]) == 100

    max_owners = _db_scalar("SELECT MAX(owners_mid) FROM games")
    denom = math.log10(max_owners + 1)

    for it in result["items"]:
        assert set(it["matched_tags"]) <= set(tags)
        assert len(it["matched_tags"]) >= 1
        # matched_tags 无重复
        assert len(it["matched_tags"]) == len(set(it["matched_tags"]))
        assert "匹配标签：" in it["reason"]

        # 验证打分公式：0.5*tag_ratio + 0.3*pr + 0.2*owners_norm
        tag_ratio = len(it["matched_tags"]) / len(tags)
        pr = it["positive_rate"] if it["positive_rate"] is not None else 0.0
        owners = it["owners_mid"]
        owners_norm = (
            math.log10(owners + 1) / denom
            if owners is not None and owners > 0 and denom > 0
            else 0.0
        )
        expected_score = round(0.5 * tag_ratio + 0.3 * pr + 0.2 * owners_norm, 4)
        assert it["score"] == pytest.approx(expected_score, abs=1e-6), it

    # 排序：score 降序
    scores = [it["score"] for it in result["items"]]
    assert scores == sorted(scores, reverse=True)


def test_preference_matched_tags_sorted_by_tag_count():
    tags = ["Action", "Indie"]
    result = preference.recommend_by_preference(tags=tags, top=50)
    for it in result["items"]:
        if len(it["matched_tags"]) < 2:
            continue
        rows = _db_query(
            "SELECT tag, tag_count FROM game_tags WHERE appid = ? AND tag IN (?, ?)",
            (it["appid"], "Action", "Indie"),
        )
        counts = {t: c for t, c in rows}
        ordered = sorted(it["matched_tags"], key=lambda t: (-counts.get(t, 0), t))
        assert it["matched_tags"] == ordered, it


def test_preference_empty_results():
    no_price = preference.recommend_by_preference(price_min=99999)
    assert no_price == {"total_candidates": 0, "items": []}

    no_tag = preference.recommend_by_preference(tags=["__不存在的标签__"])
    assert no_tag == {"total_candidates": 0, "items": []}

    conflict = preference.recommend_by_preference(
        free_only=True, price_min=1, top=10
    )
    assert conflict == {"total_candidates": 0, "items": []}


def test_preference_top_truncation():
    big = preference.recommend_by_preference(top=500)
    assert big["total_candidates"] == 5000
    assert len(big["items"]) == 100  # 上限 100

    zero = preference.recommend_by_preference(top=0)
    assert zero["total_candidates"] == 5000
    assert zero["items"] == []


def test_preference_missing_db_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        preference.recommend_by_preference(db_path=tmp_path / "not_exists.db")


# ---------------------------------------------------------------- 快照缓存与两阶段打分
def _reset_pref_cache():
    preference._snapshot_cache["key"] = None
    preference._snapshot_cache["data"] = None


def test_preference_cache_snapshot_reuse_and_isolated_results():
    _reset_pref_cache()
    try:
        kwargs = dict(tags=["Action", "Indie"], price_max=20, top=30)
        first = preference.recommend_by_preference(**kwargs)
        key1 = preference._snapshot_cache["key"]
        assert key1 is not None and preference._snapshot_cache["data"] is not None

        # 第二次调用命中同一快照，结果一致
        second = preference.recommend_by_preference(**kwargs)
        assert preference._snapshot_cache["key"] == key1
        assert second == first

        # 修改返回结果（含嵌套 list）不污染快照与后续结果
        first["items"][0]["score"] = -1
        first["items"][0]["matched_tags"].append("__x__")
        third = preference.recommend_by_preference(**kwargs)
        assert third == second

        # 清空缓存后重建快照，结果逐字节一致
        _reset_pref_cache()
        fresh = preference.recommend_by_preference(**kwargs)
        assert fresh == second
        assert preference._snapshot_cache["key"] == key1
    finally:
        _reset_pref_cache()


def test_preference_cache_invalidated_when_db_changes(tmp_path):
    db = tmp_path / "mini.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        """
        CREATE TABLE games (
            appid INTEGER PRIMARY KEY, name TEXT, positive_rate REAL, price REAL,
            release_year INTEGER, genres TEXT, owners_mid INTEGER,
            positive INTEGER, negative INTEGER
        );
        CREATE TABLE game_tags (appid INTEGER, tag TEXT, tag_count INTEGER);
        """
    )
    conn.executemany(
        "INSERT INTO games VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (1, "Alpha", 0.80, 0.0, 2020, "Action", 1000, 80, 20),
            (2, "Beta", 0.95, 9.99, 2021, "Indie", 5000, 190, 10),
        ],
    )
    conn.executemany(
        "INSERT INTO game_tags VALUES (?, ?, ?)",
        [(1, "Indie", 10), (2, "Indie", 500)],
    )
    conn.commit()
    conn.close()

    _reset_pref_cache()
    try:
        before = preference.recommend_by_preference(
            tags=["Indie"], top=10, db_path=db
        )
        assert before["total_candidates"] == 2
        assert [it["appid"] for it in before["items"]] == [2, 1]
        key_before = preference._snapshot_cache["key"]

        # 写入新游戏并显式推进 mtime，确保文件签名变化
        conn = sqlite3.connect(db)
        conn.execute(
            "INSERT INTO games VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (3, "Gamma", 0.99, 4.99, 2024, "Indie", 9999, 990, 10),
        )
        conn.execute("INSERT INTO game_tags VALUES (?, ?, ?)", (3, "Indie", 900))
        conn.commit()
        conn.close()
        st = db.stat()
        os.utime(db, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))

        after = preference.recommend_by_preference(
            tags=["Indie"], top=10, db_path=db
        )
        assert preference._snapshot_cache["key"] != key_before
        assert after["total_candidates"] == 3
        assert [it["appid"] for it in after["items"]] == [3, 2, 1]
    finally:
        _reset_pref_cache()


def test_preference_combined_filters_and_tiebreak():
    result = preference.recommend_by_preference(
        tags=["Action"], price_max=15, min_positive_rate=0.8, top=50
    )
    expected = _db_scalar(
        "SELECT COUNT(*) FROM games g WHERE g.price <= 15 AND g.positive_rate >= 0.8 "
        "AND EXISTS (SELECT 1 FROM game_tags t WHERE t.appid = g.appid AND t.tag = 'Action')"
    )
    assert result["total_candidates"] == expected
    assert all(
        it["price"] <= 15
        and it["positive_rate"] is not None
        and it["positive_rate"] >= 0.8
        and it["matched_tags"] == ["Action"]
        for it in result["items"]
    )

    # 排序键：score 降序、评论总数降序、appid 升序
    def _sort_key(it):
        rev = _db_scalar(
            "SELECT COALESCE(positive, 0) + COALESCE(negative, 0) FROM games WHERE appid = ?",
            (it["appid"],),
        )
        return (-it["score"], -rev, it["appid"])

    keys = [_sort_key(it) for it in result["items"]]
    assert keys == sorted(keys)


# ================================================================ predict
def test_predict_signatures():
    params = list(
        inspect.signature(predict_mod.predict_positive_rate).parameters.values()
    )
    assert [(p.name, p.default) for p in params] == [
        ("appid", inspect.Parameter.empty),
        ("db_path", None),
        ("model_path", None),
    ]
    params = list(
        inspect.signature(predict_mod.get_model_metrics).parameters.values()
    )
    assert [(p.name, p.default) for p in params] == [("model_path", None)]


def test_predict_probability_and_label():
    for appid in (105600, 730, 570):
        result = predict_mod.predict_positive_rate(appid)
        assert result is not None
        assert set(result.keys()) == {
            "appid", "name", "probability", "threshold", "decision_threshold",
            "label", "predicted_class", "feature_importance",
        }
        assert result["appid"] == appid
        assert isinstance(result["name"], str) and result["name"]
        assert isinstance(result["probability"], (int, float))
        assert 0 <= result["probability"] <= 1
        assert result["threshold"] == 0.8
        assert result["decision_threshold"] == 0.5
        assert predict_mod.DECISION_THRESHOLD == 0.5
        assert result["predicted_class"] in (0, 1)
        expected_class = 1 if result["probability"] >= predict_mod.DECISION_THRESHOLD else 0
        assert result["predicted_class"] == expected_class
        expected_label = "高口碑" if expected_class == 1 else "一般"
        assert result["label"] == expected_label
        assert isinstance(result["feature_importance"], list)
        assert 0 < len(result["feature_importance"]) <= 10
        for fi in result["feature_importance"]:
            assert set(fi.keys()) == {"feature", "importance"}
            assert isinstance(fi["feature"], str) and fi["feature"]
            assert 0 <= fi["importance"] <= 1
        _assert_jsonable(result)


def test_predict_nonexistent_returns_none():
    assert predict_mod.predict_positive_rate(99999999) is None


def test_predict_missing_model_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        predict_mod.predict_positive_rate(
            730, model_path=tmp_path / "not_trained.joblib"
        )


def test_get_model_metrics_fields():
    metrics = predict_mod.get_model_metrics()
    assert {
        "model", "n_samples", "n_features", "positive_ratio",
        "cv", "holdout", "feature_importance",
    } <= set(metrics.keys())
    assert metrics["n_samples"] == 5000
    assert isinstance(metrics["n_features"], int) and metrics["n_features"] >= 70
    assert 0 < metrics["positive_ratio"] < 1

    cv = metrics["cv"]
    assert {"folds", "auc_mean", "auc_std", "f1_mean", "f1_std", "accuracy_mean"} <= set(
        cv.keys()
    )
    assert cv["folds"] == 5
    for key in ("auc_mean", "f1_mean", "accuracy_mean"):
        assert 0 <= cv[key] <= 1, key
    assert cv["auc_std"] >= 0 and cv["f1_std"] >= 0

    holdout = metrics["holdout"]
    assert {"auc", "f1", "accuracy"} <= set(holdout.keys())
    for key in ("auc", "f1", "accuracy"):
        assert 0 <= holdout[key] <= 1, key

    fi = metrics["feature_importance"]
    assert isinstance(fi, list) and 0 < len(fi) <= 15
    for it in fi:
        assert set(it.keys()) == {"feature", "importance"}
        assert isinstance(it["feature"], str) and it["feature"]
        assert it["importance"] >= 0
    # importance 归一化到和为 1，降序
    assert sum(it["importance"] for it in fi) == pytest.approx(1.0, abs=0.01)
    values = [it["importance"] for it in fi]
    assert values == sorted(values, reverse=True)
    _assert_jsonable(metrics)


def test_get_model_metrics_missing_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        predict_mod.get_model_metrics(model_path=tmp_path / "not_trained.joblib")


# ================================================================ v2：发售前模型
def test_predict_pre_release_ok():
    result = predict_mod.predict_pre_release(105600)
    assert result is not None
    assert {
        "appid", "name", "probability", "threshold", "decision_threshold",
        "label", "predicted_class",
    } <= set(result.keys())
    assert result["appid"] == 105600
    assert result["name"] == "Terraria"
    assert 0 <= result["probability"] <= 1
    assert result["threshold"] == 0.8
    assert result["decision_threshold"] == 0.5
    assert result["predicted_class"] == (
        1 if result["probability"] >= predict_mod.DECISION_THRESHOLD else 0
    )
    assert result["label"] == ("高口碑" if result["predicted_class"] == 1 else "一般")
    _assert_jsonable(result)


def test_predict_pre_release_nonexistent_returns_none():
    assert predict_mod.predict_pre_release(99999999) is None


def test_predict_pre_release_missing_model_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        predict_mod.predict_pre_release(730, model_path=tmp_path / "not_trained.joblib")


def test_pre_release_metrics_fields():
    metrics = predict_mod.get_model_metrics()
    pre = metrics["pre_release"]
    assert pre["n_samples"] == 5000
    assert pre["n_features"] >= 80
    assert pre["temporal_2023"]["train_n"] == 3987
    assert pre["temporal_2023"]["test_n"] == 1013
    for key in ("auc", "f1", "accuracy"):
        assert 0 <= pre["temporal_2023"][key] <= 1
    assert [r["test_year"] for r in pre["rolling"]] == [2022, 2023, 2024, 2025]
    for r in pre["rolling"]:
        assert r["train_n"] > 0 and r["test_n"] > 0
        assert 0 <= r["auc"] <= 1
    cmp_ = pre["model_comparison"]
    assert set(cmp_.keys()) == {"logistic_regression", "random_forest", "lightgbm"}
    for m in cmp_.values():
        assert {"auc_mean", "f1_mean", "accuracy_mean"} <= set(m.keys())
        for key in ("auc_mean", "f1_mean", "accuracy_mean"):
            assert 0 <= m[key] <= 1
    # 发售前模型不应使用任何发售后字段
    names = set(pre["feature_names"])
    forbidden = {
        "positive", "negative", "positive_rate", "ccu", "owners_mid",
        "average_forever", "median_forever", "discount", "metacritic",
    }
    assert not (names & forbidden), names & forbidden
    assert "developer_prior_positive_rate" in names


# ================================================================ v2：市场扩展
def test_market_metacritic_vs_positive_rate():
    data = market.metacritic_vs_positive_rate()
    assert data["n"] == 1930
    assert 0 < data["coverage_rate"] < 1
    assert -1 <= data["pearson"] <= 1 and -1 <= data["spearman"] <= 1
    assert data["mean_abs_diff_pp"] >= 0
    assert [b["metacritic_band"] for b in data["buckets"]] == ["<60", "60-69", "70-79", "80-89", "90+"]
    assert sum(b["n"] for b in data["buckets"]) == data["n"]
    assert len(data["top_divergences"]) == 10
    _assert_jsonable(data)


def test_market_publisher_concentration():
    data = market.publisher_concentration()
    assert data["total_publishers"] > 0 and data["total_reviews"] > 0
    assert len(data["top_publishers"]) == 20
    assert data["cr5"] <= data["cr10"] <= data["cr20"] <= 1
    assert data["hhi"] >= 0
    shares = [p["share"] for p in data["top_publishers"]]
    assert shares == sorted(shares, reverse=True)
    assert sum(shares) == pytest.approx(data["cr20"], abs=1e-3)
    _assert_jsonable(data)


# ---------------------------------------------------------------- v3 新增：AI 披露 / DLC / 缓存
def test_market_v3_functions():
    ai = market.ai_disclosure()
    assert ai["total_games"] == 5000 and ai["disclosed"] == 109
    assert ai["review_rate"]["disclosed"]["n"] == 109
    assert ai["review_rate"]["not_disclosed"]["n"] == 4891
    assert ai["by_year"] == sorted(ai["by_year"], key=lambda r: r["year"])
    assert len(ai["by_genre"]) == 10
    assert len(ai["disclosed_games"]) == 10
    _assert_jsonable(ai)

    dlc = market.dlc_structure()
    assert [b["bucket"] for b in dlc["buckets"]] == ["0", "1-2", "3-5", "6-20", "21+"]
    assert sum(b["games"] for b in dlc["buckets"]) == 5000
    assert dlc["games_with_dlc"] == 2907
    _assert_jsonable(dlc)

    cov = market.detail_coverage()
    assert cov["about_non_empty"] == 4973 and cov["website_non_empty"] == 3956
    assert cov["ai_disclosure_non_empty"] == 109
    _assert_jsonable(cov)


def test_market_cache_returns_copy_and_matches_sql():
    market._clear_cache()
    a = market.overview()
    a["total_games"] = -1
    b = market.overview()
    assert b["total_games"] == 5000  # 修改返回值不污染缓存

    conn = sqlite3.connect(DB_STR)
    try:
        rows = conn.execute(
            "SELECT t.tag, COUNT(DISTINCT t.appid), AVG(g.positive_rate) "
            "FROM game_tags t LEFT JOIN games g ON g.appid = t.appid "
            "GROUP BY t.tag ORDER BY 2 DESC, 1 ASC LIMIT 20"
        ).fetchall()
    finally:
        conn.close()
    tags = market.top_tags(top=20)
    assert [t["tag"] for t in tags] == [r[0] for r in rows]
    assert [t["games"] for t in tags] == [r[1] for r in rows]
    for t, r in zip(tags, rows):
        assert abs(t["avg_positive_rate"] - round(r[2], 4)) <= 1e-9


# ================================================================ A 侧复核补充（review-a 2026-12-25）：O-05 / O-06
def test_market_top_tags_full_and_beyond_462():
    """A-01 数据层：全库 462 个标签，top=462/500/501 均返回全部 462 条且顺序一致，top=100 为前 100。"""
    total = _db_scalar("SELECT COUNT(DISTINCT tag) FROM game_tags")
    assert total == 462
    full = market.top_tags(top=462)
    assert len(full) == 462 and len({t["tag"] for t in full}) == 462
    assert market.top_tags(top=500) == full
    assert market.top_tags(top=501) == full
    assert market.top_tags(top=100) == full[:100]


class _FakeProbaModel:
    """predict_proba 只返回预设正类概率的假模型（验证判定阈值逻辑，不依赖真实模型文件与特征）。"""

    def __init__(self, proba: float):
        self._proba = proba

    def predict_proba(self, X):  # noqa: N803
        import numpy as np

        return np.array([[1.0 - self._proba, self._proba]])


def _fake_bundle(proba: float) -> dict:
    return {
        "model": _FakeProbaModel(proba),
        "top_genres": [],
        "top_tags": [],
        "top_categories": [],
        "feature_names": [],
        "feature_importance": [],
        "positive_threshold": 0.8,
    }


def test_decision_threshold_constant():
    assert isinstance(predict_mod.DECISION_THRESHOLD, float)
    assert predict_mod.DECISION_THRESHOLD == 0.5


@pytest.mark.parametrize(
    "proba,expected_class,expected_label",
    [
        (0.0, 0, "一般"),
        (0.49, 0, "一般"),
        (0.4999, 0, "一般"),
        (0.5, 1, "高口碑"),
        (0.5001, 1, "高口碑"),
        (0.7999, 1, "高口碑"),  # 0.5 ≤ p < 0.8 仍判正类：threshold 0.8 只是正类定义，不参与判档
        (1.0, 1, "高口碑"),
    ],
)
def test_predict_decision_boundary_full_model(monkeypatch, proba, expected_class, expected_label):
    """判定分界：p<0.5 → 0/一般；p≥0.5 → 1/高口碑（含 0.49→0、0.50→1）。"""
    monkeypatch.setattr(predict_mod, "_load_bundle", lambda *a, **k: _fake_bundle(proba))
    monkeypatch.setattr(
        predict_mod, "build_single_features", lambda *a, **k: {"name": "虚拟游戏", "features": [[0.0]]}
    )
    result = predict_mod.predict_positive_rate(1)
    assert result["probability"] == round(proba, 4)
    assert result["threshold"] == 0.8
    assert result["decision_threshold"] == 0.5
    assert result["predicted_class"] == expected_class
    assert result["label"] == expected_label


@pytest.mark.parametrize(
    "proba,expected_class,expected_label",
    [
        (0.49, 0, "一般"),
        (0.4999, 0, "一般"),
        (0.5, 1, "高口碑"),
        (0.7999, 1, "高口碑"),
    ],
)
def test_predict_decision_boundary_pre_release(monkeypatch, proba, expected_class, expected_label):
    """pre_release 与全特征同口径：decision_threshold=0.5 判档，threshold 仍 0.8。"""
    monkeypatch.setattr(predict_mod, "_load_bundle", lambda *a, **k: _fake_bundle(proba))
    monkeypatch.setattr(
        predict_mod,
        "build_single_pre_release_features",
        lambda *a, **k: {"name": "虚拟游戏", "features": [[0.0]]},
    )
    result = predict_mod.predict_pre_release(1)
    assert result["probability"] == round(proba, 4)
    assert result["threshold"] == 0.8
    assert result["decision_threshold"] == 0.5
    assert result["predicted_class"] == expected_class
    assert result["label"] == expected_label


def test_predict_rounding_before_threshold_stays_self_consistent(monkeypatch):
    """概率先 round(4) 再与 0.5 比较：原始 0.49996 → 返回 0.5 → 判 1；返回的 probability 与 predicted_class 始终自洽。"""
    monkeypatch.setattr(predict_mod, "_load_bundle", lambda *a, **k: _fake_bundle(0.49996))
    monkeypatch.setattr(
        predict_mod, "build_single_features", lambda *a, **k: {"name": "虚拟游戏", "features": [[0.0]]}
    )
    result = predict_mod.predict_positive_rate(1)
    assert result["probability"] == 0.5
    assert result["predicted_class"] == 1
    assert result["predicted_class"] == (
        1 if result["probability"] >= result["decision_threshold"] else 0
    )


def test_predict_field_order_threshold_then_decision_threshold():
    """字段顺序契约：顶层与 pre_release 的 decision_threshold 均紧跟在 threshold 之后，旧字段顺序不变。"""
    result = predict_mod.predict_positive_rate(730)
    assert list(result.keys()) == [
        "appid", "name", "probability", "threshold", "decision_threshold",
        "label", "predicted_class", "feature_importance",
    ]
    pre = predict_mod.predict_pre_release(730)
    assert list(pre.keys()) == [
        "appid", "name", "probability", "threshold", "decision_threshold",
        "label", "predicted_class",
    ]


def test_predict_real_data_both_sides_of_decision_threshold():
    """真实模型两侧：730/PUBG(578080)/Unturned(304930) 覆盖 0.5 以上与以下两个分界方向。"""
    r730 = predict_mod.predict_positive_rate(730)
    assert r730["probability"] >= 0.5
    assert r730["predicted_class"] == 1 and r730["label"] == "高口碑"

    low = predict_mod.predict_positive_rate(578080)  # PUBG：p≈0.22 < 0.5
    assert low is not None and low["probability"] < 0.5
    assert low["predicted_class"] == 0 and low["label"] == "一般"

    mid = predict_mod.predict_positive_rate(304930)  # Unturned：0.5 ≤ p < 0.8 → 仍判 1/高口碑
    assert mid is not None and 0.5 <= mid["probability"] < 0.8
    assert mid["predicted_class"] == 1 and mid["label"] == "高口碑"

    # pre_release 同样覆盖两侧
    pre_low = predict_mod.predict_pre_release(578080)
    assert pre_low["probability"] < 0.5
    assert pre_low["predicted_class"] == 0 and pre_low["label"] == "一般"
    pre_730 = predict_mod.predict_pre_release(730)
    assert pre_730["probability"] >= 0.5
    assert pre_730["predicted_class"] == 1 and pre_730["label"] == "高口碑"

    for r in (r730, low, mid, pre_low, pre_730):
        assert r["decision_threshold"] == 0.5
        assert r["predicted_class"] == (
            1 if r["probability"] >= r["decision_threshold"] else 0
        )
        assert r["label"] == ("高口碑" if r["predicted_class"] == 1 else "一般")
