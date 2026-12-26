"""D3 API 路由自动化测试（TestClient，只读 data/steam.db）。

运行（仓库根）：
    D:/anaconda3/python.exe -m pytest tests -q
"""
from __future__ import annotations

import html
import re
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api.main import app  # noqa: E402

DB_PATH = ROOT / "data" / "steam.db"
client = TestClient(app)


# ---------------------------------------------------------------- 工具
def _db_query(sql: str, params: tuple = ()) -> list[tuple]:
    """只读查询真实数据库。"""
    conn = sqlite3.connect(f"{DB_PATH.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _assert_envelope(payload: dict, code: int = 0):
    assert isinstance(payload, dict), payload
    assert {"code", "message", "data"} <= set(payload.keys()), payload
    assert payload["code"] == code, payload
    assert isinstance(payload["message"], str) and payload["message"], payload
    return payload["data"]


def _get_ok(path: str):
    resp = client.get(path)
    assert resp.status_code == 200, (path, resp.status_code, resp.text[:300])
    return _assert_envelope(resp.json(), 0)


def _assert_error(resp, http_status: int, code: int):
    assert resp.status_code == http_status, (resp.status_code, resp.text[:300])
    body = resp.json()
    assert body["code"] == code, body
    assert isinstance(body["message"], str) and body["message"], body
    assert body["data"] is None, body


# ---------------------------------------------------------------- 健康检查
def test_health():
    data = _get_ok("/api/health")
    assert data["status"] == "up"
    assert data["db_exists"] is True


# ---------------------------------------------------------------- 游戏列表 / 详情
def test_games_list_default():
    data = _get_ok("/api/games")
    assert set(data.keys()) == {"total", "page", "page_size", "items"}
    assert data["total"] == 5000
    assert data["page"] == 1
    assert data["page_size"] == 20
    assert len(data["items"]) == 20
    first = data["items"][0]
    assert {
        "appid", "name", "developer", "publisher", "positive_rate",
        "price", "release_year", "ccu", "owners_mid", "genres", "reviews_total",
    } <= set(first.keys())
    # 默认按 reviews_total 降序
    totals = [it["reviews_total"] for it in data["items"]]
    assert totals == sorted(totals, reverse=True)


def test_games_list_pagination_and_clamp():
    data = _get_ok("/api/games?page=0&page_size=500")
    assert data["page"] == 1
    assert data["page_size"] == 100
    assert len(data["items"]) == 100
    assert data["total"] == 5000

    page2 = _get_ok("/api/games?page=2&page_size=5")
    assert page2["page"] == 2 and page2["page_size"] == 5
    assert len(page2["items"]) == 5
    ids1 = [it["appid"] for it in _get_ok("/api/games?page=1&page_size=5")["items"]]
    ids2 = [it["appid"] for it in page2["items"]]
    assert set(ids1).isdisjoint(ids2)


def test_games_list_filters():
    # q 模糊搜索
    data = _get_ok("/api/games?q=Terraria")
    assert data["total"] >= 1
    assert all("terraria" in it["name"].lower() for it in data["items"])
    assert any(it["appid"] == 105600 for it in data["items"])

    # 通配符转义：% 按字面匹配，不应返回全表
    escaped = _get_ok("/api/games?q=%25")
    assert escaped["total"] < 5000
    assert all("%" in it["name"] for it in escaped["items"])

    # tag 过滤
    tagged = _get_ok("/api/games?tag=Action&page_size=10")
    assert tagged["total"] > 0
    for it in tagged["items"]:
        n = _db_query(
            "SELECT COUNT(*) FROM game_tags WHERE appid = ? AND tag = 'Action'",
            (it["appid"],),
        )[0][0]
        assert n == 1

    # 价格区间 + 最低好评率
    filtered = _get_ok(
        "/api/games?min_price=0&max_price=0&min_score=0.95&page_size=100"
    )
    assert filtered["total"] > 0
    for it in filtered["items"]:
        assert it["price"] == 0
        assert it["positive_rate"] >= 0.95


def test_game_detail_ok():
    data = _get_ok("/api/games/105600")
    assert data["appid"] == 105600
    assert data["name"] == "Terraria"
    for key in (
        "developer", "publisher", "positive", "negative", "positive_rate",
        "price", "genres", "release_year", "owners_mid", "ccu", "tags",
    ):
        assert key in data, key
    assert isinstance(data["tags"], list) and len(data["tags"]) > 0
    assert all(isinstance(t, str) for t in data["tags"])
    assert data["reviews_total"] == data["positive"] + data["negative"]
    assert 0 <= data["positive_rate"] <= 1


def test_game_detail_not_found_404():
    _assert_error(client.get("/api/games/99999999"), 404, 404)


def test_game_detail_invalid_appid_422():
    resp = client.get("/api/games/abc")
    _assert_error(resp, 422, 422)
    assert resp.json()["message"] == "参数错误：游戏编号必须是整数"


# ---------------------------------------------------------------- 相似推荐
def test_similar_ok():
    data = _get_ok("/api/recommend/similar/105600?top=3")
    assert set(data.keys()) == {"appid", "name", "items", "diversify", "lambda"}
    assert data["diversify"] is False and data["lambda"] is None
    assert data["appid"] == 105600
    assert data["name"] == "Terraria"
    assert len(data["items"]) == 3
    for it in data["items"]:
        assert {
            "appid", "name", "score", "common_tags", "reason",
            "positive_rate", "price", "release_year", "genres",
        } <= set(it.keys())
        assert it["appid"] != 105600
        assert 0 <= it["score"] <= 1
        assert isinstance(it["reason"], str) and it["reason"]
        assert isinstance(it["common_tags"], list) and len(it["common_tags"]) <= 3
    scores = [it["score"] for it in data["items"]]
    assert scores == sorted(scores, reverse=True)


def test_similar_top_clamped_to_50():
    data = _get_ok("/api/recommend/similar/105600?top=999")
    assert len(data["items"]) == 50


def test_similar_not_found_404():
    _assert_error(client.get("/api/recommend/similar/99999999"), 404, 404)


def _similar_dedup_keys(items: list[dict]) -> list[tuple[str, str]]:
    return [
        (
            " ".join(it["name"].casefold().replace("®", "").replace("™", "").split()),
            (it.get("header_image") or "").split("?", 1)[0],
        )
        for it in items
    ]


def test_similar_dedup_same_name_and_cover():
    """U13：同名同封面（含与当前游戏同名同封面的版本条目）只保留一条，返回 top 条不重复游戏。"""
    data = _get_ok("/api/recommend/similar/311210?top=10")
    assert len(data["items"]) == 10
    keys = _similar_dedup_keys(data["items"])
    assert len(keys) == len(set(keys))
    # 与 311210 同名同封面的 388520 / 366842（Top1/Top2）不再出现
    assert all(it["appid"] not in (311210, 388520, 366842) for it in data["items"])
    assert all(it["name"] != "Call of Duty®: Black Ops III" for it in data["items"])
    # diversify=true 同样去重、条数不减
    diverse = _get_ok("/api/recommend/similar/311210?top=10&diversify=true")
    assert len(diverse["items"]) == 10
    diverse_keys = _similar_dedup_keys(diverse["items"])
    assert len(diverse_keys) == len(set(diverse_keys))
    # 常规游戏（730 / 105600）条数与唯一性不回退
    for aid in (730, 105600):
        d = _get_ok(f"/api/recommend/similar/{aid}?top=10")
        assert len(d["items"]) == 10
        ks = _similar_dedup_keys(d["items"])
        assert len(ks) == len(set(ks))


# ---------------------------------------------------------------- 偏好推荐
def test_preference_ok():
    payload = {
        "tags": ["Action", "Indie"],
        "price_max": 20,
        "min_positive_rate": 0.85,
        "free_only": False,
        "top": 5,
    }
    resp = client.post("/api/recommend/preference", json=payload)
    assert resp.status_code == 200, resp.text[:300]
    data = _assert_envelope(resp.json(), 0)
    assert set(data.keys()) == {"total_candidates", "items"}
    assert isinstance(data["total_candidates"], int) and data["total_candidates"] > 0
    assert len(data["items"]) == 5
    for it in data["items"]:
        assert {
            "appid", "name", "score", "matched_tags", "reason",
            "positive_rate", "price", "release_year", "genres", "owners_mid",
        } <= set(it.keys())
        assert 0 <= it["score"] <= 1
        assert it["price"] <= 20
        assert it["positive_rate"] is not None and it["positive_rate"] >= 0.85
        assert set(it["matched_tags"]) <= {"Action", "Indie"}
        assert len(it["matched_tags"]) >= 1
        assert isinstance(it["reason"], str) and it["reason"]
    scores = [it["score"] for it in data["items"]]
    assert scores == sorted(scores, reverse=True)


def test_preference_free_only():
    resp = client.post(
        "/api/recommend/preference", json={"free_only": True, "top": 10}
    )
    assert resp.status_code == 200
    data = _assert_envelope(resp.json(), 0)
    assert len(data["items"]) == 10
    assert all(it["price"] == 0 for it in data["items"])


@pytest.mark.parametrize(
    "payload",
    [
        {"top": 0},
        {"top": 101},
        {"top": "abc"},
        {"min_positive_rate": 1.5},
        {"min_positive_rate": -0.1},
        {"price_min": -1},
        {"price_max": -5},
    ],
)
def test_preference_validation_422(payload):
    resp = client.post("/api/recommend/preference", json=payload)
    _assert_error(resp, 422, 422)


@pytest.mark.parametrize(
    "payload,expected",
    [
        ({"top": 101}, "参数错误：返回条数 top 不能大于 100"),
        ({"top": 0}, "参数错误：返回条数 top 不能小于 1"),
        ({"top": "abc"}, "参数错误：返回条数 top 必须是整数"),
        ({"min_positive_rate": 1.5}, "参数错误：最低好评率 min_positive_rate 不能大于 1.0"),
        ({"min_positive_rate": -0.1}, "参数错误：最低好评率 min_positive_rate 不能小于 0.0"),
        ({"price_min": -1}, "参数错误：价格下限 price_min 不能小于 0.0"),
        ({"price_max": -5}, "参数错误：价格上限 price_max 不能小于 0.0"),
    ],
)
def test_preference_validation_422_message_cn(payload, expected):
    resp = client.post("/api/recommend/preference", json=payload)
    _assert_error(resp, 422, 422)
    assert resp.json() == {"code": 422, "message": expected, "data": None}


# ---------------------------------------------------------------- 市场分析
def test_analytics_overview():
    data = _get_ok("/api/analytics/overview")
    assert {
        "total_games", "total_tags", "avg_positive_rate", "avg_price",
        "avg_playtime_minutes", "free_games", "paid_games",
        "year_min", "year_max", "top_genres",
    } <= set(data.keys())
    assert data["total_games"] == 5000
    assert data["total_tags"] > 0
    assert 0 <= data["avg_positive_rate"] <= 1
    assert data["avg_price"] >= 0
    assert data["free_games"] + data["paid_games"] == 5000
    assert isinstance(data["year_min"], int) and isinstance(data["year_max"], int)
    assert data["year_min"] <= data["year_max"]
    assert len(data["top_genres"]) == 10
    assert all({"genre", "games"} <= set(g.keys()) for g in data["top_genres"])
    games = [g["games"] for g in data["top_genres"]]
    assert games == sorted(games, reverse=True)


def test_analytics_tags():
    data = _get_ok("/api/analytics/tags")
    assert isinstance(data, list) and len(data) == 20
    for it in data:
        assert set(it.keys()) == {"tag", "games", "avg_positive_rate"}
        assert isinstance(it["tag"], str) and it["tag"]
        assert isinstance(it["games"], int) and it["games"] > 0
    pairs = [(-it["games"], it["tag"]) for it in data]
    assert pairs == sorted(pairs)

    top5 = _get_ok("/api/analytics/tags?top=5")
    assert len(top5) == 5

    # A-01：top 上限放开到 500，全库标签一次取全
    total_tags = _db_query("SELECT COUNT(DISTINCT tag) FROM game_tags")[0][0]
    assert total_tags == 462
    full = _get_ok("/api/analytics/tags?top=500")
    assert len(full) == 462 == total_tags
    for it in full:
        assert set(it.keys()) == {"tag", "games", "avg_positive_rate"}
        assert isinstance(it["tag"], str) and it["tag"]
        assert isinstance(it["games"], int) and it["games"] > 0
    assert len({it["tag"] for it in full}) == 462
    assert [(-it["games"], it["tag"]) for it in full] == sorted(
        (-it["games"], it["tag"]) for it in full
    )
    assert full[:20] == data

    top100 = _get_ok("/api/analytics/tags?top=100")
    assert len(top100) == 100
    assert top100 == full[:100]

    # top 静默收敛到 1–500
    for url in (
        "/api/analytics/tags?top=0",
        "/api/analytics/tags?top=-3",
        "/api/analytics/tags?top=-999",
    ):
        one = _get_ok(url)
        assert len(one) == 1, url
        assert one[0] == full[0]
    assert _get_ok("/api/analytics/tags?top=999") == full


def test_analytics_price():
    data = _get_ok("/api/analytics/price")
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
    assert sum(b["games"] for b in data) == 5000


def test_analytics_year():
    data = _get_ok("/api/analytics/year")
    assert isinstance(data, list) and len(data) > 0
    years = [it["year"] for it in data]
    assert years == sorted(years)
    assert len(years) == len(set(years))
    for it in data:
        assert set(it.keys()) == {
            "year", "games", "avg_positive_rate", "avg_price", "total_reviews",
        }
        assert it["games"] > 0
        assert it["total_reviews"] >= 0
        assert it["avg_price"] >= 0
        assert it["avg_positive_rate"] is None or 0 <= it["avg_positive_rate"] <= 1
    assert sum(it["games"] for it in data) == 5000


def test_analytics_genre():
    data = _get_ok("/api/analytics/genre?top=5")
    assert isinstance(data, list) and len(data) == 5
    for it in data:
        assert set(it.keys()) == {
            "genre", "games", "avg_positive_rate", "avg_price", "avg_playtime_minutes",
        }
        assert it["games"] > 0
        assert it["avg_price"] >= 0
    pairs = [(-it["games"], it["genre"]) for it in data]
    assert pairs == sorted(pairs)

    default = _get_ok("/api/analytics/genre")
    assert len(default) == 10


def test_analytics_positive_rate():
    data = _get_ok("/api/analytics/positive-rate")
    expected = ["0-20%", "20-40%", "40-60%", "60-80%", "80-100%"]
    assert [b["bucket"] for b in data] == expected
    for b in data:
        assert set(b.keys()) == {"bucket", "games"}
        assert isinstance(b["games"], int) and b["games"] >= 0
    assert sum(b["games"] for b in data) == 5000


def test_analytics_top_games_all_modes():
    for by in ("reviews", "positive_rate", "ccu"):
        data = _get_ok(f"/api/analytics/top-games?top=5&by={by}")
        assert len(data) == 5
        for it in data:
            assert set(it.keys()) == {
                "appid", "name", "positive_rate", "price", "release_year",
                "ccu", "reviews_total", "owners_mid", "header_image",
            }
            assert it["price"] >= 0
            assert it["ccu"] >= 0 and it["reviews_total"] >= 0
        if by == "reviews":
            vals = [it["reviews_total"] for it in data]
            assert vals == sorted(vals, reverse=True)
        elif by == "positive_rate":
            vals = [it["positive_rate"] for it in data]
            assert vals == sorted(vals, reverse=True)
        else:
            vals = [it["ccu"] for it in data]
            assert vals == sorted(vals, reverse=True)

    default = _get_ok("/api/analytics/top-games")
    assert len(default) == 10


def test_analytics_top_games_invalid_by_422():
    resp = client.get("/api/analytics/top-games?by=bad")
    _assert_error(resp, 422, 422)
    assert resp.json()["message"] == "统计维度 by 只能是 reviews / positive_rate / ccu"


def test_analytics_top_games_invalid_top_422():
    resp = client.get("/api/analytics/top-games?top=abc")
    _assert_error(resp, 422, 422)
    assert resp.json()["message"] == "参数错误：返回条数 top 必须是整数"


# ---------------------------------------------------------------- 评论口碑
def test_analytics_reviews_ok():
    appid = 105600
    data = _get_ok(f"/api/analytics/reviews?appid={appid}")
    assert set(data.keys()) == {
        "appid", "name", "sentiment_distribution", "avg_sentiment_score",
        "trend", "top_keywords", "positive_keywords", "topics",
        "vader_agreement", "length_distribution",
    }
    assert data["appid"] == appid
    assert data["name"] == "Terraria"

    db_count = _db_query("SELECT COUNT(*) FROM reviews WHERE appid = ?", (appid,))[0][0]
    assert db_count > 0

    dist = data["sentiment_distribution"]
    assert set(dist.keys()) == {"positive", "negative"}
    assert dist["positive"] + dist["negative"] == db_count

    # 长度分布：固定 4 档且顺序固定，条数之和 = 该游戏 reviews 条数
    buckets = [b["bucket"] for b in data["length_distribution"]]
    assert buckets == ["<50字", "50-149字", "150-499字", "500字+"]
    for b in data["length_distribution"]:
        assert set(b.keys()) == {"bucket", "reviews", "positive_rate"}
        assert isinstance(b["reviews"], int) and b["reviews"] >= 0
        if b["reviews"] > 0:
            assert 0 <= b["positive_rate"] <= 1
        else:
            assert b["positive_rate"] is None
    assert sum(b["reviews"] for b in data["length_distribution"]) == db_count

    # 无时间戳：趋势恒为空
    assert data["trend"] == []
    # D1 已产出 review_summary：差评词与情感分非空
    assert isinstance(data["top_keywords"], list) and len(data["top_keywords"]) > 0
    for kw in data["top_keywords"]:
        assert set(kw.keys()) == {"keyword", "count"}
        assert isinstance(kw["keyword"], str) and kw["keyword"]
        assert isinstance(kw["count"], int) and kw["count"] > 0
    assert data["avg_sentiment_score"] is not None
    assert -1 <= data["avg_sentiment_score"] <= 1

    # v2：好评关键词、差评主题、VADER 一致率
    assert isinstance(data["positive_keywords"], list) and len(data["positive_keywords"]) > 0
    assert all(isinstance(k, str) and k for k in data["positive_keywords"])
    assert isinstance(data["topics"], list) and len(data["topics"]) > 0
    for t in data["topics"]:
        assert {"topic_id", "name", "share", "top_words"} <= set(t.keys())
        assert isinstance(t["topic_id"], int)
        assert isinstance(t["name"], str) and t["name"]
        assert 0 <= t["share"] <= 1
        assert isinstance(t["top_words"], list)
    shares = [t["share"] for t in data["topics"]]
    assert abs(sum(shares) - 1.0) <= 0.01
    assert shares == sorted(shares, reverse=True)
    va = data["vader_agreement"]
    assert va is not None
    assert va["n"] == 50000
    assert 0 <= va["strict_accuracy"] <= 1 and 0 <= va["lenient_accuracy"] <= 1


def test_analytics_reviews_not_found_404():
    _assert_error(client.get("/api/analytics/reviews?appid=99999999"), 404, 404)


def test_analytics_reviews_missing_appid_422():
    resp = client.get("/api/analytics/reviews")
    _assert_error(resp, 422, 422)
    assert resp.json()["message"] == "参数错误：游戏编号缺少必填项"


def test_analytics_reviews_invalid_appid_422():
    resp = client.get("/api/analytics/reviews?appid=abc")
    _assert_error(resp, 422, 422)
    assert resp.json()["message"] == "参数错误：游戏编号必须是整数"


def test_analytics_reviews_games():
    data = _get_ok("/api/analytics/reviews/games")
    assert isinstance(data, list) and len(data) == 100
    for it in data:
        assert set(it.keys()) == {"appid", "name", "reviews", "positive_rate"}
        assert isinstance(it["appid"], int)
        assert isinstance(it["name"], str) and it["name"]
        assert isinstance(it["reviews"], int) and it["reviews"] > 0
        assert it["positive_rate"] is not None and 0 <= it["positive_rate"] <= 1

    # 按 reviews 降序、appid 升序
    keys = [(-it["reviews"], it["appid"]) for it in data]
    assert keys == sorted(keys)

    # 与 reviews 表口径一致：仅含有评论的游戏，条数一致，合计 = 50000
    db_rows = _db_query(
        "SELECT appid, COUNT(*) FROM reviews GROUP BY appid"
    )
    db_counts = {int(a): int(n) for a, n in db_rows}
    assert len(db_counts) == 100
    assert {it["appid"] for it in data} == set(db_counts.keys())
    for it in data:
        assert it["reviews"] == db_counts[it["appid"]]
    assert sum(it["reviews"] for it in data) == 50000


def test_analytics_reviews_games_limit():
    data = _get_ok("/api/analytics/reviews/games?limit=5")
    assert isinstance(data, list) and len(data) == 5


# ---------------------------------------------------------------- 预测
def test_predict_ok():
    data = _get_ok("/api/predict/105600")
    assert {
        "appid", "name", "probability", "threshold", "label",
        "predicted_class", "feature_importance",
    } <= set(data.keys())
    assert data["appid"] == 105600
    assert data["name"] == "Terraria"
    assert isinstance(data["probability"], (int, float))
    assert 0 <= data["probability"] <= 1
    assert data["threshold"] == 0.8
    assert data["decision_threshold"] == 0.5
    assert data["predicted_class"] in (0, 1)
    assert data["predicted_class"] == (
        1 if data["probability"] >= data["decision_threshold"] else 0
    )
    assert data["label"] == ("高口碑" if data["predicted_class"] == 1 else "一般")
    assert isinstance(data["feature_importance"], list)
    assert 0 < len(data["feature_importance"]) <= 10
    for fi in data["feature_importance"]:
        assert {"feature", "importance"} <= set(fi.keys())
        assert isinstance(fi["feature"], str) and fi["feature"]
        assert 0 <= fi["importance"] <= 1

    # v2：发售前模型预测（只用发售前可得信息）
    pre = data["pre_release"]
    assert pre is not None
    assert pre["appid"] == 105600
    assert 0 <= pre["probability"] <= 1
    assert pre["predicted_class"] in (0, 1)
    assert pre["label"] in ("高口碑", "一般")
    assert pre["threshold"] == 0.8
    assert pre["decision_threshold"] == 0.5
    assert pre["predicted_class"] == (
        1 if pre["probability"] >= pre["decision_threshold"] else 0
    )
    assert pre["label"] == ("高口碑" if pre["predicted_class"] == 1 else "一般")


def test_predict_decision_threshold_contract_exact():
    """A-03：阈值字段契约——threshold 仍 0.8，decision_threshold 恒 0.5，且位于 threshold 之后。"""
    data = _get_ok("/api/predict/730")
    assert data["threshold"] == 0.8
    assert data["decision_threshold"] == 0.5
    assert data["predicted_class"] == (1 if data["probability"] >= 0.5 else 0)
    keys = list(data.keys())
    assert keys.index("decision_threshold") == keys.index("threshold") + 1
    pre = data["pre_release"]
    assert pre["threshold"] == 0.8
    assert pre["decision_threshold"] == 0.5
    assert pre["predicted_class"] == (1 if pre["probability"] >= 0.5 else 0)
    pre_keys = list(pre.keys())
    assert pre_keys.index("decision_threshold") == pre_keys.index("threshold") + 1


def test_predict_not_found_404():
    _assert_error(client.get("/api/predict/99999999"), 404, 404)


def test_predict_invalid_appid_422():
    resp = client.get("/api/predict/abc")
    _assert_error(resp, 422, 422)
    assert resp.json()["message"] == "参数错误：游戏编号必须是整数"


# ---------------------------------------------------------------- v2 新增：市场扩展
def test_analytics_metacritic():
    data = _get_ok("/api/analytics/metacritic")
    assert data["n"] > 0 and data["n"] == 1930
    assert 0 < data["coverage_rate"] < 1
    assert -1 <= data["pearson"] <= 1 and -1 <= data["spearman"] <= 1
    assert data["mean_abs_diff_pp"] >= 0
    bands = [b["metacritic_band"] for b in data["buckets"]]
    assert bands == ["<60", "60-69", "70-79", "80-89", "90+"]
    assert sum(b["n"] for b in data["buckets"]) == data["n"]
    assert len(data["top_divergences"]) == 10
    for it in data["top_divergences"]:
        assert {"appid", "name", "metacritic", "positive_rate", "diff_pp"} <= set(it.keys())


def test_analytics_publishers():
    data = _get_ok("/api/analytics/publishers")
    assert data["total_publishers"] > 0 and data["total_reviews"] > 0
    assert len(data["top_publishers"]) == 20
    shares = [p["share"] for p in data["top_publishers"]]
    assert shares == sorted(shares, reverse=True)
    assert abs(sum(shares) - data["cr20"]) <= 0.001
    assert data["cr5"] <= data["cr10"] <= data["cr20"] <= 1
    assert data["hhi"] >= 0
    for p in data["top_publishers"]:
        assert {"publisher", "games", "reviews", "share"} <= set(p.keys())


# ---------------------------------------------------------------- v2 新增：推荐可解释字段
def test_similar_explainability_fields():
    data = _get_ok("/api/recommend/similar/105600?top=3")
    for it in data["items"]:
        assert isinstance(it["shared_tags"], list) and len(it["shared_tags"]) <= 5
        assert isinstance(it["reason"], str) and it["reason"]


def test_preference_explainability_fields():
    payload = {"tags": ["Action", "Indie"], "price_max": 20, "top": 5}
    resp = client.post("/api/recommend/preference", json=payload)
    data = _assert_envelope(resp.json(), 0)
    for it in data["items"]:
        sb = it["score_breakdown"]
        assert set(sb.keys()) == {"tag_match", "positive_rate", "owners"}
        assert abs(sum(sb.values()) - it["score"]) <= 0.0002


# ---------------------------------------------------------------- v2.1 服务健壮性
def test_unknown_route_404_envelope():
    resp = client.get("/api/not-exist")
    assert resp.status_code == 404
    body = resp.json()
    assert body["code"] == 404 and body["data"] is None
    assert "接口不存在" in body["message"]


def test_method_not_allowed_405_envelope():
    resp = client.put("/api/health")
    assert resp.status_code == 405
    body = resp.json()
    assert body["code"] == 405 and body["data"] is None
    assert "方法不允许" in body["message"]


def test_health_fields():
    data = _get_ok("/api/health")
    assert data["status"] == "up"
    assert data["db_exists"] is True
    assert data["model_exists"] is True
    assert data["pre_release_model_exists"] is True
    assert data["reviews"] == 50000
    assert isinstance(data["version"], str) and data["version"]


@pytest.mark.parametrize(
    "query,field",
    [
        ("sort=price&order=asc", "price"),
        ("sort=price&order=desc", "price"),
        ("sort=positive_rate&order=desc", "positive_rate"),
        ("sort=release_year&order=asc", "release_year"),
        ("sort=ccu&order=desc", "ccu"),
    ],
)
def test_games_sort_and_order(query, field):
    data = _get_ok(f"/api/games?{query}&page_size=30")
    assert len(data["items"]) == 30
    values = [it[field] for it in data["items"]]
    reverse = "order=desc" in query
    assert values == sorted(values, reverse=reverse), (query, values[:5])


def test_games_developer_filter():
    data = _get_ok("/api/games?developer=Valve&page_size=100")
    assert data["total"] > 0
    assert all("valve" in (it["developer"] or "").lower() for it in data["items"])


@pytest.mark.parametrize(
    "query",
    [
        "min_score=2",
        "min_score=-0.1",
        "min_price=-1",
        "max_price=-5",
        "min_price=10&max_price=5",
        "sort=unknown",
        "order=up",
    ],
)
def test_games_validation_422(query):
    resp = client.get(f"/api/games?{query}")
    _assert_error(resp, 422, 422)


def test_game_detail_categories_list():
    data = _get_ok("/api/games/730")
    assert isinstance(data["categories_list"], list)
    assert len(data["categories_list"]) > 0
    assert all(isinstance(c, str) and c for c in data["categories_list"])
    # 原始字符串字段保留（向后兼容）
    assert isinstance(data["categories"], str)


def test_preference_price_range_422():
    resp = client.post(
        "/api/recommend/preference", json={"price_min": 30, "price_max": 10}
    )
    _assert_error(resp, 422, 422)
    assert (
        resp.json()["message"]
        == "参数错误：价格下限 price_min 不能大于价格上限 price_max"
    )


def test_unhandled_exception_500_envelope(monkeypatch):
    from src.analysis import market as market_mod

    def _boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(market_mod, "overview", _boom)
    safe_client = TestClient(app, raise_server_exceptions=False)
    resp = safe_client.get("/api/analytics/overview")
    assert resp.status_code == 500
    body = resp.json()
    assert body["code"] == 500 and body["data"] is None
    assert "boom" not in body["message"]  # 不把内部异常信息暴露给调用方


# ---------------------------------------------------------------- v3 新增：评论样本
def test_analytics_reviews_samples():
    data = _get_ok("/api/analytics/reviews/samples?appid=105600&n=2")
    assert data["appid"] == 105600 and data["name"] == "Terraria"
    assert data["positive_total"] == 487 and data["negative_total"] == 13
    assert len(data["positive"]) == 2 and len(data["negative"]) == 2
    for key, up in (("positive", True), ("negative", False)):
        for s in data[key]:
            assert set(s.keys()) == {"review_id", "text", "voted_up"}
            assert s["voted_up"] is up
            assert isinstance(s["text"], str) and s["text"]
            assert len(s["text"]) <= 500
            # 与数据库一致
            row = _db_query(
                "SELECT voted_up, review_text FROM reviews WHERE review_id = ?",
                (s["review_id"],),
            )
            assert len(row) == 1 and row[0][0] == (1 if up else 0)
            assert html.unescape(row[0][1]).startswith(s["text"])


def test_analytics_reviews_samples_unescape_html_entities():
    """U19：评论样本正文已解码 HTML 实体（&amp; 等不再原样上屏）。"""
    data = _get_ok("/api/analytics/reviews/samples?appid=200710&n=3")
    texts = [s["text"] for s in data["positive"] + data["negative"]]
    assert texts
    assert any("Hack & Slash" in t for t in texts)
    assert all("&amp;" not in t for t in texts)
    entity_re = re.compile(r"&(amp|lt|gt|quot|#\d+|#x[0-9a-fA-F]+);")
    for aid in (730, 105600, 200710):
        d = _get_ok(f"/api/analytics/reviews/samples?appid={aid}&n=10")
        for s in d["positive"] + d["negative"]:
            assert not entity_re.search(s["text"]), s["text"][:80]


def test_analytics_reviews_samples_n_clamped():
    data = _get_ok("/api/analytics/reviews/samples?appid=105600&n=999")
    assert len(data["positive"]) <= 10 and len(data["negative"]) <= 10
    assert len(data["negative"]) == 10  # 差评共 13 条，n 上限 10


def test_analytics_reviews_samples_no_reviews():
    data = _get_ok("/api/analytics/reviews/samples?appid=730")
    assert data["positive_total"] == 0 and data["negative_total"] == 0
    assert data["positive"] == [] and data["negative"] == []


def test_analytics_reviews_samples_404():
    _assert_error(client.get("/api/analytics/reviews/samples?appid=99999999"), 404, 404)


# ---------------------------------------------------------------- v3 新增：详情字段与 AI 披露
def test_game_detail_v3_fields():
    data = _get_ok("/api/games/730")
    assert isinstance(data["about_the_game"], str) and len(data["about_the_game"]) > 50
    assert isinstance(data["website"], str) and data["website"].startswith("http")
    assert isinstance(data["dlc_count"], int) and data["dlc_count"] >= 0
    assert data["uses_ai"] in (0, 1)
    assert isinstance(data["ai_disclosure"], str)


def test_analytics_ai():
    data = _get_ok("/api/analytics/ai")
    ai = data["ai_disclosure"]
    assert ai["total_games"] == 5000 and ai["disclosed"] == 109
    assert abs(ai["share"] - 109 / 5000) <= 0.0001
    assert ai["review_rate"]["disclosed"]["n"] == 109
    assert ai["review_rate"]["not_disclosed"]["n"] == 4891
    years = [r["year"] for r in ai["by_year"]]
    assert len(years) >= 20 and years == sorted(years)
    y2025 = next(r for r in ai["by_year"] if r["year"] == 2025)
    assert y2025["games"] == 194 and y2025["disclosed"] == 16
    assert len(ai["by_genre"]) == 10
    assert all({"genre", "games", "disclosed", "share"} <= set(g.keys()) for g in ai["by_genre"])
    assert len(ai["disclosed_games"]) == 10
    for g in ai["disclosed_games"]:
        assert {"appid", "name", "release_year", "positive_rate", "ai_disclosure"} <= set(g.keys())
        assert isinstance(g["ai_disclosure"], str) and g["ai_disclosure"]

    dlc = data["dlc"]
    assert [b["bucket"] for b in dlc["buckets"]] == ["0", "1-2", "3-5", "6-20", "21+"]
    assert sum(b["games"] for b in dlc["buckets"]) == 5000
    assert dlc["games_with_dlc"] == 2907

    cov = data["detail_coverage"]
    assert cov["about_non_empty"] == 4973 and cov["website_non_empty"] == 3956
    assert cov["ai_disclosure_non_empty"] == 109


# ---------------------------------------------------------------- v3.1 新增：games 扩展筛选
def test_games_filter_uses_ai():
    disclosed = _get_ok("/api/games?uses_ai=true&page_size=100")
    assert disclosed["total"] == 109
    assert len(disclosed["items"]) == 100
    db_total = _db_query("SELECT COUNT(*) FROM games WHERE uses_ai = 1")[0][0]
    assert disclosed["total"] == db_total
    for it in disclosed["items"]:
        assert _db_query(
            "SELECT uses_ai FROM games WHERE appid = ?", (it["appid"],)
        )[0][0] == 1

    not_disclosed = _get_ok("/api/games?uses_ai=false&page_size=1")
    assert not_disclosed["total"] == 4891
    assert len(not_disclosed["items"]) == 1
    assert disclosed["total"] + not_disclosed["total"] == 5000


def test_games_filter_has_dlc():
    with_dlc = _get_ok("/api/games?has_dlc=true&page_size=100")
    assert with_dlc["total"] == 2907
    for it in with_dlc["items"]:
        assert _db_query(
            "SELECT dlc_count FROM games WHERE appid = ?", (it["appid"],)
        )[0][0] > 0

    without_dlc = _get_ok("/api/games?has_dlc=false&page_size=100")
    assert without_dlc["total"] == 2093
    for it in without_dlc["items"]:
        assert _db_query(
            "SELECT COALESCE(dlc_count, 0) FROM games WHERE appid = ?", (it["appid"],)
        )[0][0] == 0
    assert with_dlc["total"] + without_dlc["total"] == 5000


def test_games_filter_publisher():
    data = _get_ok("/api/games?publisher=Valve&page_size=100")
    assert data["total"] > 0
    assert all("valve" in (it["publisher"] or "").lower() for it in data["items"])
    # 大小写不敏感，且与数据库计数一致
    lower = _get_ok("/api/games?publisher=valve&page_size=1")
    assert lower["total"] == data["total"]
    db_total = _db_query(
        "SELECT COUNT(*) FROM games WHERE publisher LIKE '%Valve%'"
    )[0][0]
    assert data["total"] == db_total
    # 空字符串按不筛选处理
    empty = _get_ok("/api/games?publisher=&page_size=1")
    assert empty["total"] == 5000


def test_games_filter_publisher_escape():
    # % 作为字面量匹配，不应返回全表
    data = _get_ok("/api/games?publisher=%25&page_size=100")
    assert data["total"] < 5000
    assert all("%" in (it["publisher"] or "") for it in data["items"])


def test_games_filter_min_metacritic():
    data = _get_ok("/api/games?min_metacritic=85&page_size=100")
    assert data["total"] > 0
    assert data["total"] == _db_query(
        "SELECT COUNT(*) FROM games WHERE metacritic >= 85"
    )[0][0]
    assert len(data["items"]) == 100
    for it in data["items"]:
        score = _db_query(
            "SELECT metacritic FROM games WHERE appid = ?", (it["appid"],)
        )[0][0]
        assert score is not None and score >= 85

    # 边界值合法
    assert _get_ok("/api/games?min_metacritic=0&page_size=1")["total"] >= data["total"]
    assert _get_ok("/api/games?min_metacritic=100&page_size=1")["total"] <= data["total"]


@pytest.mark.parametrize("value", [101, -1])
def test_games_min_metacritic_out_of_range_422(value):
    resp = client.get(f"/api/games?min_metacritic={value}")
    _assert_error(resp, 422, 422)
    assert resp.json()["message"] == "最低媒体评分 min_metacritic 取值范围为 0–100"


def test_games_filter_combined_with_sort():
    data = _get_ok("/api/games?uses_ai=1&sort=positive_rate&page_size=30")
    assert data["total"] == 109
    assert len(data["items"]) == 30
    rates = [it["positive_rate"] for it in data["items"]]
    assert rates == sorted(rates, reverse=True)
    for it in data["items"]:
        assert _db_query(
            "SELECT uses_ai FROM games WHERE appid = ?", (it["appid"],)
        )[0][0] == 1

    # 多条件 AND：AI 披露 + 有 DLC + 发行商模糊
    combo = _get_ok("/api/games?uses_ai=true&has_dlc=true&publisher=Valve&page_size=100")
    expected = _db_query(
        "SELECT COUNT(*) FROM games WHERE uses_ai = 1 AND dlc_count > 0 "
        "AND publisher LIKE '%Valve%'"
    )[0][0]
    assert combo["total"] == expected
    assert len(combo["items"]) == min(expected, 100)


def test_openapi_metadata():
    resp = client.get("/openapi.json")
    assert resp.status_code == 200
    spec = resp.json()
    info = spec["info"]
    assert isinstance(info.get("title"), str) and info["title"]
    assert info["version"] == "0.3.0"
    assert isinstance(info.get("description"), str) and info["description"]
    paths = spec["paths"]
    assert len(paths) == 19
    for path, methods in paths.items():
        for method, operation in methods.items():
            assert isinstance(operation.get("summary"), str) and operation["summary"], (
                method,
                path,
            )
            tags = operation.get("tags")
            assert isinstance(tags, list) and tags and all(
                isinstance(t, str) and t for t in tags
            ), (method, path)



# ---------------------------------------------------------------- 相似推荐：多样性重排（v3.2）
def test_similar_diversify_ok():
    data = _get_ok("/api/recommend/similar/105600?top=5&diversify=true")
    assert data["diversify"] is True and data["lambda"] == 0.7
    assert data["appid"] == 105600 and len(data["items"]) == 5
    assert len({it["appid"] for it in data["items"]}) == 5
    assert all(it["appid"] != 105600 for it in data["items"])
    assert all(it["reason"] for it in data["items"])


def test_similar_diversify_false_same_as_default():
    default = _get_ok("/api/recommend/similar/730?top=10")
    explicit = _get_ok("/api/recommend/similar/730?top=10&diversify=false")
    assert default == explicit
    assert default["diversify"] is False and default["lambda"] is None


def test_similar_diversify_invalid_bool_422():
    resp = client.get("/api/recommend/similar/730?diversify=abc")
    _assert_error(resp, 422, 422)
    assert (
        resp.json()["message"]
        == "参数错误：多样性重排开关 diversify 必须是 true 或 false"
    )


def test_similar_diversify_not_found_404():
    _assert_error(client.get("/api/recommend/similar/99999999?diversify=true"), 404, 404)


# ---------------------------------------------------------------- 超大 appid（超出 SQLite INTEGER 范围）
@pytest.mark.parametrize(
    "url",
    [
        "/api/games/99999999999999999999",
        "/api/games/9223372036854775808",
        "/api/recommend/similar/99999999999999999999",
        "/api/analytics/reviews?appid=99999999999999999999",
        "/api/analytics/reviews/samples?appid=99999999999999999999",
        "/api/predict/99999999999999999999",
    ],
)
def test_out_of_range_appid_returns_404(url):
    _assert_error(client.get(url), 404, 404)


# ---------------------------------------------------------------- 响应头编码声明
def test_content_type_charset_utf8():
    for url in ("/api/health", "/api/nope", "/api/games/99999999999999999999"):
        resp = client.get(url)
        assert resp.headers.get("content-type") == "application/json; charset=utf-8", url


# ---------------------------------------------------------------- 偏好推荐：free_only 与 price_min 矛盾
def test_preference_free_only_conflicts_with_price_min_422():
    resp = client.post(
        "/api/recommend/preference",
        json={"free_only": True, "price_min": 5},
    )
    _assert_error(resp, 422, 422)
    assert resp.json()["message"] == (
        "参数错误：仅免费（free_only=true）时，价格下限 price_min 必须为 0 或不传"
    )

    resp10 = client.post(
        "/api/recommend/preference",
        json={"free_only": True, "price_min": 10},
    )
    _assert_error(resp10, 422, 422)
    assert "free_only" in resp10.json()["message"]

    ok_resp = client.post(
        "/api/recommend/preference",
        json={"free_only": True, "price_min": 0, "top": 5},
    )
    assert ok_resp.status_code == 200
    data = ok_resp.json()["data"]
    assert len(data["items"]) == 5
    assert all(it["price"] == 0 for it in data["items"])


# ---------------------------------------------------------------- reviews/games 列表缓存
def test_reviews_games_cache_matches_sql_and_limits():
    import src.api.main as main_mod

    main_mod._REVIEWS_GAMES_CACHE["key"] = None
    main_mod._REVIEWS_GAMES_CACHE["rows"] = None
    try:
        full = _get_ok("/api/analytics/reviews/games?limit=100")
        assert len(full) == 100
        expected = _db_query(
            "SELECT r.appid, g.name, COUNT(*) AS c, g.positive_rate "
            "FROM reviews r JOIN games g ON g.appid = r.appid "
            "GROUP BY r.appid, g.name, g.positive_rate "
            "ORDER BY c DESC, r.appid ASC LIMIT 100"
        )
        assert [it["appid"] for it in full] == [r[0] for r in expected]
        assert [it["name"] for it in full] == [r[1] for r in expected]
        assert [it["reviews"] for it in full] == [r[2] for r in expected]
        assert [it["positive_rate"] for it in full] == [
            None if r[3] is None else round(float(r[3]), 4) for r in expected
        ]
        assert main_mod._REVIEWS_GAMES_CACHE["key"] is not None

        # 任意 limit 都等于全量列表切片（含越界静默收敛）
        for limit in (0, 1, 5, 37, 100, 1000, -3):
            data = _get_ok(f"/api/analytics/reviews/games?limit={limit}")
            n = min(max(limit, 1), 100)
            assert len(data) == n
            assert data == full[:n]
    finally:
        main_mod._REVIEWS_GAMES_CACHE["key"] = None
        main_mod._REVIEWS_GAMES_CACHE["rows"] = None


def test_reviews_games_cache_invalidated_when_db_changes(tmp_path, monkeypatch):
    import os

    import src.api.main as main_mod

    db = tmp_path / "mini.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        """
        CREATE TABLE games (appid INTEGER PRIMARY KEY, name TEXT, positive_rate REAL);
        CREATE TABLE reviews (appid INTEGER, review_id TEXT);
        """
    )
    conn.executemany("INSERT INTO games VALUES (?, ?, ?)", [(1, "A", 0.9), (2, "B", 0.8)])
    conn.executemany(
        "INSERT INTO reviews VALUES (?, ?)",
        [(1, "r1"), (1, "r2"), (2, "r3")],
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(main_mod, "DB_PATH", db)
    main_mod._REVIEWS_GAMES_CACHE["key"] = None
    main_mod._REVIEWS_GAMES_CACHE["rows"] = None
    try:
        first = _get_ok("/api/analytics/reviews/games?limit=10")
        assert [(it["appid"], it["reviews"]) for it in first] == [(1, 2), (2, 1)]
        key1 = main_mod._REVIEWS_GAMES_CACHE["key"]
        assert key1 is not None

        # 写库并显式推进 mtime，缓存应失效重建
        conn = sqlite3.connect(db)
        conn.executemany(
            "INSERT INTO reviews VALUES (?, ?)",
            [(2, "r4"), (2, "r5"), (2, "r6")],
        )
        conn.commit()
        conn.close()
        st = db.stat()
        os.utime(db, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))

        second = _get_ok("/api/analytics/reviews/games?limit=10")
        assert main_mod._REVIEWS_GAMES_CACHE["key"] != key1
        assert [(it["appid"], it["reviews"]) for it in second] == [(2, 4), (1, 2)]
    finally:
        main_mod._REVIEWS_GAMES_CACHE["key"] = None
        main_mod._REVIEWS_GAMES_CACHE["rows"] = None


# ---------------------------------------------------------------- 第 4 轮边界探测修复
@pytest.mark.parametrize(
    "url",
    [
        "/api/games?page=461168601842738792&page_size=20",
        "/api/games?page=461168601842738791&page_size=20",
        "/api/games?page=9223372036854775807",
        "/api/games?page=9223372036854775808&page_size=2",
        "/api/games?page=99999999999999999999",
        "/api/games?page=999999&page_size=20",
    ],
)
def test_games_huge_page_returns_empty_200(url):
    resp = client.get(url)
    assert resp.status_code == 200, (url, resp.status_code, resp.text[:200])
    data = _assert_envelope(resp.json(), 0)
    assert data["total"] == 5000
    assert data["items"] == []
    assert data["page"] >= 461168601842738791 or data["page"] == 999999


def test_games_normal_pagination_still_works():
    p1 = _get_ok("/api/games?page=1&page_size=20")
    p2 = _get_ok("/api/games?page=2&page_size=20")
    assert len(p1["items"]) == 20 and len(p2["items"]) == 20
    ids1 = [it["appid"] for it in p1["items"]]
    ids2 = [it["appid"] for it in p2["items"]]
    assert set(ids1).isdisjoint(ids2)


@pytest.mark.parametrize(
    "url,expected",
    [
        ("/api/games?min_price=inf", "最低价格 min_price 必须是非负数"),
        ("/api/games?max_price=inf", "最高价格 max_price 必须是非负数"),
        ("/api/games?min_price=-1", "最低价格 min_price 必须是非负数"),
        ("/api/games?max_price=-5", "最高价格 max_price 必须是非负数"),
    ],
)
def test_games_non_finite_price_422(url, expected):
    resp = client.get(url)
    _assert_error(resp, 422, 422)
    assert "price" in resp.json()["message"]
    assert resp.json()["message"] == expected


def test_preference_non_finite_price_422():
    expected = {
        "price_min": "参数错误：价格下限 price_min 必须是有限数字（不能为 NaN 或 inf）",
        "price_max": "参数错误：价格上限 price_max 必须是有限数字（不能为 NaN 或 inf）",
        "min_positive_rate": (
            "参数错误：最低好评率 min_positive_rate 必须是有限数字（不能为 NaN 或 inf）"
        ),
    }
    for raw in (
        '{"price_min": 1e400}',
        '{"price_max": 1e400}',
        '{"min_positive_rate": 1e400}',
        '{"price_min": 1e400, "price_max": 10}',
    ):
        resp = client.post(
            "/api/recommend/preference",
            content=raw,
            headers={"Content-Type": "application/json"},
        )
        _assert_error(resp, 422, 422)
        field = next(k for k in expected if f'"{k}"' in raw)
        assert resp.json()["message"] == expected[field], raw


def test_preference_tags_all_blank_422():
    for body in ({"tags": [""]}, {"tags": ["", "   "]}, {"tags": [" ", ""]}):
        resp = client.post("/api/recommend/preference", json=body)
        _assert_error(resp, 422, 422)
        assert "tags" in resp.json()["message"]
        assert resp.json()["message"] == (
            "参数错误：标签 tags 不能全为空白字符串（不按标签筛选时请不传 tags 或传空数组）"
        )

    # 空数组仍表示不过滤；混合有效标签时忽略空串
    empty_tags = client.post("/api/recommend/preference", json={"tags": [], "top": 3})
    assert empty_tags.status_code == 200
    assert empty_tags.json()["data"]["total_candidates"] == 5000

    mixed = client.post(
        "/api/recommend/preference", json={"tags": ["Action", ""], "top": 3}
    )
    assert mixed.status_code == 200
    mixed_data = mixed.json()["data"]
    assert 0 < mixed_data["total_candidates"] < 5000
    assert all(it["matched_tags"] == ["Action"] for it in mixed_data["items"])


@pytest.mark.parametrize(
    "url,expected",
    [
        ("/api/games?q=%00", "搜索词 q 不能包含空字符（NUL）"),
        ("/api/games?developer=%00", "开发商 developer 不能包含空字符（NUL）"),
        ("/api/games?publisher=%00", "发行商 publisher 不能包含空字符（NUL）"),
        ("/api/games?tag=%00", "标签 tag 不能包含空字符（NUL）"),
    ],
)
def test_games_nul_char_422(url, expected):
    resp = client.get(url)
    _assert_error(resp, 422, 422)
    assert "NUL" in resp.json()["message"] or "空字符" in resp.json()["message"]
    assert resp.json()["message"] == expected


# ---------------------------------------------------------------- 第 5 轮：games 列表与 predict 结果缓存
def test_games_list_cache_hit_and_param_isolation():
    import src.api.main as main_mod

    main_mod._GAMES_LIST_CACHE.clear()
    try:
        a = _get_ok("/api/games?page=1&page_size=20")
        assert len(main_mod._GAMES_LIST_CACHE) == 1
        key = next(iter(main_mod._GAMES_LIST_CACHE))
        b = _get_ok("/api/games?page=1&page_size=20")
        assert b == a
        assert next(iter(main_mod._GAMES_LIST_CACHE)) == key
        assert len(main_mod._GAMES_LIST_CACHE) == 1

        # 不同参数（分页/筛选/排序）各自独立缓存
        c = _get_ok("/api/games?page=2&page_size=20")
        d = _get_ok("/api/games?sort=price&order=asc&page_size=20")
        e = _get_ok("/api/games?uses_ai=true&page_size=20")
        assert c != a and d != a and e != a
        assert len(main_mod._GAMES_LIST_CACHE) == 4
        # 再次命中不增加缓存项
        assert _get_ok("/api/games?sort=price&order=asc&page_size=20") == d
        assert len(main_mod._GAMES_LIST_CACHE) == 4
    finally:
        main_mod._GAMES_LIST_CACHE.clear()


def test_games_list_cache_invalidated_when_db_changes(tmp_path, monkeypatch):
    import os

    import src.api.main as main_mod

    db = tmp_path / "mini.db"
    conn = sqlite3.connect(db)
    conn.execute(
        """CREATE TABLE games (
            appid INTEGER PRIMARY KEY, name TEXT, developer TEXT, publisher TEXT,
            positive_rate REAL, price REAL, release_year INTEGER, ccu INTEGER,
            owners_mid INTEGER, genres TEXT, positive INTEGER, negative INTEGER
        )"""
    )
    conn.execute(
        "INSERT INTO games VALUES (1, 'Alpha', 'DevA', 'PubA', 0.9, 9.99, 2020, 10, 1000, 'Action', 90, 10)"
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(main_mod, "DB_PATH", db)
    main_mod._GAMES_LIST_CACHE.clear()
    try:
        first = _get_ok("/api/games?page_size=10")
        assert first["total"] == 1
        key1 = next(iter(main_mod._GAMES_LIST_CACHE))

        conn = sqlite3.connect(db)
        conn.execute(
            "INSERT INTO games VALUES (2, 'Beta', 'DevB', 'PubB', 0.8, 4.99, 2021, 20, 2000, 'Indie', 80, 20)"
        )
        conn.commit()
        conn.close()
        st = db.stat()
        os.utime(db, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))

        second = _get_ok("/api/games?page_size=10")
        assert second["total"] == 2
        new_key = next(k for k in main_mod._GAMES_LIST_CACHE if k != key1)
        assert new_key != key1
        assert main_mod._GAMES_LIST_CACHE[new_key]["total"] == 2
        assert main_mod._GAMES_LIST_CACHE[key1]["total"] == 1
    finally:
        main_mod._GAMES_LIST_CACHE.clear()


def test_predict_result_cache_hit_and_404_not_cached(monkeypatch):
    import src.api.main as main_mod
    from src.model import predict as predict_mod

    main_mod._PREDICT_CACHE.clear()
    calls = {"n": 0}
    orig = predict_mod.predict_positive_rate

    def counting(appid, *args, **kwargs):
        calls["n"] += 1
        return orig(appid, *args, **kwargs)

    monkeypatch.setattr(predict_mod, "predict_positive_rate", counting)
    try:
        a = _get_ok("/api/predict/730")
        assert calls["n"] == 1
        assert len(main_mod._PREDICT_CACHE) == 1
        b = _get_ok("/api/predict/730")
        assert calls["n"] == 1  # 命中缓存，不再走推理
        assert a == b
        assert "pre_release" in a and "pre_release" in b
        assert set(a.keys()) == set(b.keys())

        # 不同 appid 各自缓存
        c = _get_ok("/api/predict/570")
        assert calls["n"] == 2
        assert len(main_mod._PREDICT_CACHE) == 2
        assert c["appid"] == 570

        # 不存在的 appid 返回 404 且不写入缓存
        _assert_error(client.get("/api/predict/999999999"), 404, 404)
        assert len(main_mod._PREDICT_CACHE) == 2
        assert calls["n"] == 3
    finally:
        main_mod._PREDICT_CACHE.clear()


def test_games_list_cache_returns_isolated_copies():
    import copy as _copy

    import src.api.main as main_mod

    main_mod._GAMES_LIST_CACHE.clear()
    try:
        a = _get_ok("/api/games?page=1&page_size=5")
        snapshot = _copy.deepcopy(a)
        assert a["items"], "测试数据应至少返回 1 条游戏"
        # 调用方修改返回体（改字段 + 增删列表）不得污染缓存
        a["items"][0]["name"] = "__mutated__"
        a["items"].append({"appid": -1})
        a["total"] = -999
        b = _get_ok("/api/games?page=1&page_size=5")
        assert b == snapshot
        assert b["items"][0]["name"] != "__mutated__"
        assert len(main_mod._GAMES_LIST_CACHE) == 1
    finally:
        main_mod._GAMES_LIST_CACHE.clear()


def test_predict_cache_returns_isolated_copies():
    import copy as _copy

    import src.api.main as main_mod

    main_mod._PREDICT_CACHE.clear()
    try:
        a = _get_ok("/api/predict/730")
        snapshot = _copy.deepcopy(a)
        assert isinstance(a.get("pre_release"), dict), "730 应有发售前模型结果"
        a["pre_release"]["probability"] = -1.0
        a["pre_release"]["predicted_class"] = 999
        a["appid"] = -1
        b = _get_ok("/api/predict/730")
        assert b == snapshot
        assert b["appid"] == 730
        assert b["pre_release"]["probability"] != -1.0
        assert len(main_mod._PREDICT_CACHE) == 1
    finally:
        main_mod._PREDICT_CACHE.clear()


def test_games_list_cache_bounded_eviction(monkeypatch):
    import src.api.main as main_mod

    monkeypatch.setattr(main_mod, "_GAMES_LIST_CACHE_MAX", 2)
    main_mod._GAMES_LIST_CACHE.clear()
    try:
        r1 = _get_ok("/api/games?page=1&page_size=3")
        r2 = _get_ok("/api/games?page=2&page_size=3")
        assert len(main_mod._GAMES_LIST_CACHE) == 2
        # 超过上限时整表清空再写入，缓存规模不无限增长
        r3 = _get_ok("/api/games?page=3&page_size=3")
        assert len(main_mod._GAMES_LIST_CACHE) == 1
        assert r3["page"] == 3
        # 被清掉的旧查询重新计算后结果一致
        assert _get_ok("/api/games?page=1&page_size=3") == r1
        assert len(main_mod._GAMES_LIST_CACHE) == 2
        assert r2["page"] == 2
    finally:
        main_mod._GAMES_LIST_CACHE.clear()


# ---------------------------------------------------------------- 第 6 轮：reviews / reviews/samples 结果缓存
def test_reviews_detail_cache_hit_isolated_and_param_isolation():
    import copy as _copy

    import src.api.main as main_mod

    main_mod._REVIEWS_DETAIL_CACHE.clear()
    try:
        a = _get_ok("/api/analytics/reviews?appid=105600")
        assert len(main_mod._REVIEWS_DETAIL_CACHE) == 1
        snapshot = _copy.deepcopy(a)
        b = _get_ok("/api/analytics/reviews?appid=105600")
        assert b == snapshot
        assert len(main_mod._REVIEWS_DETAIL_CACHE) == 1

        # 调用方修改返回体不得污染缓存
        a["sentiment_distribution"]["positive"] = -1
        a["topics"].append({"topic_id": -1})
        a["top_keywords"].append({"keyword": "__mutated__", "count": -1})
        a["length_distribution"][0]["reviews"] = -1
        c = _get_ok("/api/analytics/reviews?appid=105600")
        assert c == snapshot
        assert c["sentiment_distribution"]["positive"] >= 0
        assert len(main_mod._REVIEWS_DETAIL_CACHE) == 1

        # 不同 appid 各自缓存
        d = _get_ok("/api/analytics/reviews?appid=730")
        assert d["appid"] == 730
        assert len(main_mod._REVIEWS_DETAIL_CACHE) == 2

        # 不存在的 appid 返回 404 且不写缓存（含超出 SQLite INTEGER 范围的 appid）
        _assert_error(client.get("/api/analytics/reviews?appid=999999999"), 404, 404)
        _assert_error(
            client.get("/api/analytics/reviews?appid=99999999999999999999"), 404, 404
        )
        assert len(main_mod._REVIEWS_DETAIL_CACHE) == 2

        # 缓存命中结果与清空缓存后的重新计算逐字段一致
        main_mod._REVIEWS_DETAIL_CACHE.clear()
        fresh = _get_ok("/api/analytics/reviews?appid=105600")
        assert fresh == snapshot
    finally:
        main_mod._REVIEWS_DETAIL_CACHE.clear()


def test_reviews_detail_cache_invalidated_when_db_changes(tmp_path, monkeypatch):
    import os

    import src.api.main as main_mod

    db = tmp_path / "mini.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE games (appid INTEGER PRIMARY KEY, name TEXT)")
    conn.execute(
        """CREATE TABLE reviews (
            appid INTEGER, review_id TEXT, voted_up INTEGER, review_text TEXT
        )"""
    )
    conn.execute(
        """CREATE TABLE review_summary (
            appid INTEGER, date TEXT, review_count INTEGER, positive_rate REAL,
            sentiment_score REAL, negative_keywords TEXT, positive_keywords TEXT,
            topics TEXT
        )"""
    )
    conn.execute("INSERT INTO games VALUES (1, 'Alpha')")
    conn.execute("INSERT INTO reviews VALUES (1, 'r1', 1, 'good game')")
    conn.execute("INSERT INTO reviews VALUES (1, 'r2', 0, 'bad')")
    conn.execute(
        "INSERT INTO review_summary VALUES (1, 'all', 2, 0.5, 0.1, NULL, NULL, NULL)"
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(main_mod, "DB_PATH", db)
    main_mod._REVIEWS_DETAIL_CACHE.clear()
    try:
        first = _get_ok("/api/analytics/reviews?appid=1")
        assert first["name"] == "Alpha"
        assert first["sentiment_distribution"] == {"positive": 1, "negative": 1}
        assert len(first["length_distribution"]) == 4
        key1 = next(iter(main_mod._REVIEWS_DETAIL_CACHE))

        conn = sqlite3.connect(db)
        conn.execute("INSERT INTO reviews VALUES (1, 'r3', 1, 'very good')")
        conn.commit()
        conn.close()
        st = db.stat()
        os.utime(db, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))

        second = _get_ok("/api/analytics/reviews?appid=1")
        assert second["sentiment_distribution"] == {"positive": 2, "negative": 1}
        new_key = next(k for k in main_mod._REVIEWS_DETAIL_CACHE if k != key1)
        assert new_key != key1
        assert main_mod._REVIEWS_DETAIL_CACHE[new_key]["sentiment_distribution"][
            "positive"
        ] == 2
    finally:
        main_mod._REVIEWS_DETAIL_CACHE.clear()


def test_reviews_samples_cache_hit_isolated_and_param_isolation():
    import copy as _copy

    import src.api.main as main_mod

    main_mod._REVIEWS_SAMPLES_CACHE.clear()
    try:
        a = _get_ok("/api/analytics/reviews/samples?appid=105600&n=3")
        assert len(main_mod._REVIEWS_SAMPLES_CACHE) == 1
        assert len(a["positive"]) <= 3 and len(a["negative"]) <= 3
        snapshot = _copy.deepcopy(a)
        b = _get_ok("/api/analytics/reviews/samples?appid=105600&n=3")
        assert b == snapshot
        assert len(main_mod._REVIEWS_SAMPLES_CACHE) == 1

        # 调用方修改返回体不得污染缓存
        a["positive"].append({"review_id": "__x__", "text": "__mutated__", "voted_up": True})
        if a["negative"]:
            a["negative"][0]["text"] = "__mutated__"
        a["positive_total"] = -1
        c = _get_ok("/api/analytics/reviews/samples?appid=105600&n=3")
        assert c == snapshot
        assert c["positive_total"] >= 0
        assert len(main_mod._REVIEWS_SAMPLES_CACHE) == 1

        # 不同 n 各自缓存；n 越界静默收敛（0→1，100→10）并复用已缓存条目
        d = _get_ok("/api/analytics/reviews/samples?appid=105600&n=5")
        assert len(d["positive"]) <= 5
        assert len(main_mod._REVIEWS_SAMPLES_CACHE) == 2
        _get_ok("/api/analytics/reviews/samples?appid=105600&n=0")
        assert len(main_mod._REVIEWS_SAMPLES_CACHE) == 3
        e = _get_ok("/api/analytics/reviews/samples?appid=105600&n=1")
        assert len(main_mod._REVIEWS_SAMPLES_CACHE) == 3  # n=0 收敛到 1，命中同一条目
        assert e == _get_ok("/api/analytics/reviews/samples?appid=105600&n=0")

        # 不存在的 appid 返回 404 且不写缓存
        _assert_error(client.get("/api/analytics/reviews/samples?appid=999999999"), 404, 404)
        _assert_error(
            client.get("/api/analytics/reviews/samples?appid=99999999999999999999"),
            404,
            404,
        )
        assert len(main_mod._REVIEWS_SAMPLES_CACHE) == 3

        # 缓存命中结果与清空缓存后的重新计算逐字段一致
        main_mod._REVIEWS_SAMPLES_CACHE.clear()
        fresh = _get_ok("/api/analytics/reviews/samples?appid=105600&n=3")
        assert fresh == snapshot
    finally:
        main_mod._REVIEWS_SAMPLES_CACHE.clear()


def test_reviews_and_samples_cache_key_normalization():
    import src.api.main as main_mod

    main_mod._REVIEWS_DETAIL_CACHE.clear()
    main_mod._REVIEWS_SAMPLES_CACHE.clear()
    try:
        # n 越界静默收敛到 1–10：n=0 与 n=1、n=100 与 n=10 共用同一缓存 key
        _get_ok("/api/analytics/reviews/samples?appid=105600&n=0")
        assert len(main_mod._REVIEWS_SAMPLES_CACHE) == 1
        _get_ok("/api/analytics/reviews/samples?appid=105600&n=1")
        assert len(main_mod._REVIEWS_SAMPLES_CACHE) == 1
        _get_ok("/api/analytics/reviews/samples?appid=105600&n=100")
        assert len(main_mod._REVIEWS_SAMPLES_CACHE) == 2
        _get_ok("/api/analytics/reviews/samples?appid=105600&n=10")
        assert len(main_mod._REVIEWS_SAMPLES_CACHE) == 2
        # 重复请求不新增条目
        _get_ok("/api/analytics/reviews?appid=105600")
        _get_ok("/api/analytics/reviews?appid=105600")
        assert len(main_mod._REVIEWS_DETAIL_CACHE) == 1
    finally:
        main_mod._REVIEWS_DETAIL_CACHE.clear()
        main_mod._REVIEWS_SAMPLES_CACHE.clear()


# ---------------------------------------------------------------- A-04：统一 422 中文报错
@pytest.mark.parametrize(
    "method,url,kwargs,expected",
    [
        ("get", "/api/games/abc", {}, "参数错误：游戏编号必须是整数"),
        ("get", "/api/predict/abc", {}, "参数错误：游戏编号必须是整数"),
        ("get", "/api/analytics/tags?top=abc", {}, "参数错误：返回条数 top 必须是整数"),
        (
            "post",
            "/api/recommend/preference",
            {"json": {"top": 101}},
            "参数错误：返回条数 top 不能大于 100",
        ),
        (
            "post",
            "/api/recommend/preference",
            {"json": {"price_min": 30, "price_max": 10}},
            "参数错误：价格下限 price_min 不能大于价格上限 price_max",
        ),
        (
            "post",
            "/api/recommend/preference",
            {"json": {"free_only": True, "price_min": 5}},
            "参数错误：仅免费（free_only=true）时，价格下限 price_min 必须为 0 或不传",
        ),
        (
            "get",
            "/api/games?min_price=200&max_price=10",
            {},
            "最低价格 min_price 不能大于最高价格 max_price",
        ),
        (
            "post",
            "/api/recommend/preference",
            {"json": {"tags": ["", "  "]}},
            "参数错误：标签 tags 不能全为空白字符串（不按标签筛选时请不传 tags 或传空数组）",
        ),
        (
            "get",
            "/api/games?sort=unknown",
            {},
            "排序字段 sort 只能是 reviews / positive_rate / price / release_year / ccu",
        ),
        ("get", "/api/games?order=up", {}, "排序方向 order 只能是 asc / desc"),
        ("get", "/api/games?min_score=2", {}, "最低好评率 min_score 取值范围为 0–1"),
        (
            "get",
            "/api/games?min_metacritic=101",
            {},
            "最低媒体评分 min_metacritic 取值范围为 0–100",
        ),
        (
            "get",
            "/api/analytics/top-games?by=bad",
            {},
            "统计维度 by 只能是 reviews / positive_rate / ccu",
        ),
        (
            "get",
            "/api/games?q=%00",
            {},
            "搜索词 q 不能包含空字符（NUL）",
        ),
    ],
)
def test_validation_422_chinese_messages(method, url, kwargs, expected):
    resp = getattr(client, method)(url, **kwargs)
    _assert_error(resp, 422, 422)
    assert resp.json() == {"code": 422, "message": expected, "data": None}


def test_validation_422_multiple_errors_joined_with_cn_semicolon():
    resp = client.get("/api/games?page=abc&page_size=xyz")
    _assert_error(resp, 422, 422)
    assert resp.json()["message"] == (
        "参数错误：页码 page 必须是整数；每页条数 page_size 必须是整数"
    )


def test_validation_422_json_invalid_body():
    resp = client.post(
        "/api/recommend/preference",
        content="{not-json",
        headers={"Content-Type": "application/json"},
    )
    _assert_error(resp, 422, 422)
    assert resp.json()["message"] == "参数错误：请求体必须是合法的 JSON"


def test_validation_422_missing_body_and_missing_query():
    missing_body = client.post("/api/recommend/preference")
    _assert_error(missing_body, 422, 422)
    assert missing_body.json()["message"] == "参数错误：请求体缺少必填项"

    missing_query = client.get("/api/analytics/reviews")
    _assert_error(missing_query, 422, 422)
    assert missing_query.json()["message"] == "参数错误：游戏编号缺少必填项"


# ---------------------------------------------------------------- A 侧复核补充（review-a 2026-12-25）：O-05 / O-06
@pytest.mark.parametrize(
    "top,expected_len",
    [
        (-1, 1),
        (0, 1),
        (1, 1),
        (500, 462),
        (501, 462),
        (10**9, 462),
    ],
)
def test_analytics_tags_top_clamp_boundaries(top, expected_len):
    """tags `top` 静默收敛到 1–500：≤1 取 1 条；≥500（含 501、10**9）取全库 462 条且不 422。"""
    full = _get_ok("/api/analytics/tags?top=500")
    data = _get_ok(f"/api/analytics/tags?top={top}")
    assert len(data) == expected_len, top
    if expected_len == 1:
        assert data == full[:1], top
    else:
        assert data == full, top


def test_analytics_tags_top_501_no_longer_422_and_equals_500():
    r500 = client.get("/api/analytics/tags?top=500")
    r501 = client.get("/api/analytics/tags?top=501")
    assert r500.status_code == 200 and r501.status_code == 200
    assert r501.json() == r500.json()
    assert len(r501.json()["data"]) == 462


def test_openapi_descriptions_match_tags_and_predict():
    """OpenAPI：tags 描述为 1–500（无 1–100 残留）；predict 描述含 decision_threshold 0.5；preference.top 仍 1–100。"""
    spec = client.get("/openapi.json").json()
    tags_desc = spec["paths"]["/api/analytics/tags"]["get"]["description"]
    assert "1–500" in tags_desc and "462" in tags_desc
    assert "1–100" not in tags_desc
    predict_desc = spec["paths"]["/api/predict/{appid}"]["get"]["description"]
    assert "decision_threshold" in predict_desc and "0.5" in predict_desc
    assert "threshold 0.8" in predict_desc
    # 偏好推荐的 top 仍为 1–100（与 tags 无关，合法口径）
    top_schema = spec["components"]["schemas"]["PreferenceRequest"]["properties"]["top"]
    assert top_schema["minimum"] == 1 and top_schema["maximum"] == 100
    assert top_schema["default"] == 20


def test_preference_unknown_fields_ignored_200():
    """请求体多传未知字段：Pydantic 默认 extra=ignore，200 且按已知字段生效（docs/API文档.md L124 口径）。"""
    resp = client.post("/api/recommend/preference", json={"foo": 1, "bar": "x", "top": 2})
    assert resp.status_code == 200, resp.text[:300]
    data = _assert_envelope(resp.json(), 0)
    assert len(data["items"]) == 2


def test_preference_string_for_int_field_422_chinese():
    resp = client.post("/api/recommend/preference", json={"top": "abc"})
    _assert_error(resp, 422, 422)
    assert resp.json()["message"] == "参数错误：返回条数 top 必须是整数"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"json": [1, 2, 3]},
        {"json": "hello"},
        {"json": 5},
        {"content": "null", "headers": {"Content-Type": "application/json"}},
        {"content": '""', "headers": {"Content-Type": "application/json"}},
        {"json": {"top": 1.5}},
    ],
)
def test_preference_non_object_body_or_float_for_int_422_chinese(kwargs):
    """非对象 JSON 体、float 给 int 字段：均为 422 中文兜底文案（不含 Pydantic 英文）。"""
    resp = client.post("/api/recommend/preference", **kwargs)
    _assert_error(resp, 422, 422)
    message = resp.json()["message"]
    assert message.startswith("参数错误："), message
    _assert_no_english_residue(message)


def test_preference_float_for_int_field_message_cn_and_no_english():
    """body 给 int 字段传 float（1.5）：Pydantic 类型为 int_from_float，映射为「必须是整数（不能带小数）」。"""
    resp = client.post("/api/recommend/preference", json={"top": 1.5})
    _assert_error(resp, 422, 422)
    message = resp.json()["message"]
    assert message == "参数错误：返回条数 top 必须是整数（不能带小数）", message
    _assert_no_english_residue(message)


@pytest.mark.parametrize("kwargs", [{"json": [1, 2, 3]}, {"json": "hello"}, {"json": 5}])
def test_preference_non_object_body_reason_cn(kwargs):
    """非对象 JSON 体：model_attributes_type 映射为「必须是对象（JSON 对象）」。"""
    resp = client.post("/api/recommend/preference", **kwargs)
    _assert_error(resp, 422, 422)
    message = resp.json()["message"]
    assert message == "参数错误：请求体必须是对象（JSON 对象）", message
    _assert_no_english_residue(message)


# 字段名 / 技术词白名单：中文提示里允许出现的 ASCII 词（按非字母字符切分后的片段）
_ALLOWED_ASCII_WORDS = {
    "top", "page", "size", "appid", "tag", "tags", "developer", "publisher",
    "uses", "has", "dlc", "min", "max", "price", "score", "metacritic",
    "sort", "order", "diversify", "by", "positive", "rate", "free", "only",
    "limit", "n", "ai", "reviews", "release", "year", "ccu",
    "asc", "desc", "json", "nul", "true", "false", "nan", "inf",
}


def _assert_no_english_residue(message: str):
    """除字段名与技术词（JSON/true/false/NaN/inf/NUL/asc/desc 等）外，422 文案不得出现英文单词。"""
    for word in re.findall(r"[A-Za-z]{2,}", message):
        assert word.lower() in _ALLOWED_ASCII_WORDS, (word, message)
    # 逐条检查 Pydantic v2 常见英文原文片段
    lowered = message.lower()
    for fragment in (
        "should be", "input should", "field required", "greater than",
        "less than", "json decode", "value error", "extra inputs",
        "valid integer", "valid number", "valid boolean", "valid list",
        "valid string", "valid dictionary", "ensure this", "none is not allowed",
    ):
        assert fragment not in lowered, (fragment, message)


# 全路由 422 英文残留扫描用例（method, url, kwargs）
_ENGLISH_RESIDUE_422_CASES = [
    ("get", "/api/games/abc", {}),
    ("get", "/api/predict/abc", {}),
    ("get", "/api/predict/1.5", {}),
    ("get", "/api/analytics/tags?top=abc", {}),
    ("get", "/api/analytics/tags?top=1.5", {}),
    ("get", "/api/analytics/tags?top=", {}),
    ("get", "/api/analytics/reviews", {}),
    ("get", "/api/analytics/reviews?appid=abc", {}),
    ("get", "/api/analytics/reviews/games?limit=abc", {}),
    ("get", "/api/analytics/reviews/samples?appid=abc&n=xyz", {}),
    ("get", "/api/analytics/genre?top=abc", {}),
    ("get", "/api/analytics/top-games?top=abc", {}),
    ("get", "/api/analytics/top-games?top=1.5", {}),
    ("get", "/api/analytics/top-games?by=bad", {}),
    ("get", "/api/recommend/similar/abc?top=xyz&diversify=bad", {}),
    ("get", "/api/recommend/similar/730?diversify=abc", {}),
    ("get", "/api/recommend/similar/730?top=1.5", {}),
    ("get", "/api/games?page=abc&page_size=xyz", {}),
    ("get", "/api/games?uses_ai=abc&has_dlc=xyz", {}),
    ("get", "/api/games?uses_ai=2", {}),
    ("get", "/api/games?min_metacritic=abc", {}),
    ("get", "/api/games?min_metacritic=1.5", {}),
    ("get", "/api/games?min_score=xyz&min_price=bad&max_price=worse", {}),
    ("get", "/api/games?min_score=nan&max_price=inf", {}),
    ("get", "/api/games?min_price=-1", {}),
    ("get", "/api/games?max_price=-5", {}),
    ("get", "/api/games?min_price=200&max_price=10", {}),
    ("get", "/api/games?min_price=nan", {}),
    ("get", "/api/games?sort=unknown", {}),
    ("get", "/api/games?order=up", {}),
    ("get", "/api/games?min_metacritic=101", {}),
    ("get", "/api/games?q=%00", {}),
    ("post", "/api/recommend/preference", {}),
    (
        "post",
        "/api/recommend/preference",
        {"content": "{not-json", "headers": {"Content-Type": "application/json"}},
    ),
    ("post", "/api/recommend/preference", {"json": [1, 2, 3]}),
    ("post", "/api/recommend/preference", {"json": "hello"}),
    ("post", "/api/recommend/preference", {"json": 5}),
    (
        "post",
        "/api/recommend/preference",
        {"content": "null", "headers": {"Content-Type": "application/json"}},
    ),
    (
        "post",
        "/api/recommend/preference",
        {"content": '""', "headers": {"Content-Type": "application/json"}},
    ),
    ("post", "/api/recommend/preference", {"json": {"top": "abc"}}),
    ("post", "/api/recommend/preference", {"json": {"top": 1.5}}),
    ("post", "/api/recommend/preference", {"json": {"top": None}}),
    ("post", "/api/recommend/preference", {"json": {"top": []}}),
    ("post", "/api/recommend/preference", {"json": {"top": 101}}),
    ("post", "/api/recommend/preference", {"json": {"top": 0}}),
    ("post", "/api/recommend/preference", {"json": {"price_min": "abc"}}),
    ("post", "/api/recommend/preference", {"json": {"price_min": []}}),
    ("post", "/api/recommend/preference", {"json": {"price_min": -1}}),
    ("post", "/api/recommend/preference", {"json": {"min_positive_rate": 1.5}}),
    ("post", "/api/recommend/preference", {"json": {"min_positive_rate": -0.1}}),
    ("post", "/api/recommend/preference", {"json": {"min_positive_rate": "abc"}}),
    ("post", "/api/recommend/preference", {"json": {"free_only": "abc"}}),
    ("post", "/api/recommend/preference", {"json": {"free_only": 2}}),
    ("post", "/api/recommend/preference", {"json": {"tags": "abc"}}),
    ("post", "/api/recommend/preference", {"json": {"tags": [1]}}),
    ("post", "/api/recommend/preference", {"json": {"tags": {}}}),
    ("post", "/api/recommend/preference", {"json": {"tags": [""]}}),
    ("post", "/api/recommend/preference", {"json": {"price_min": 30, "price_max": 10}}),
    ("post", "/api/recommend/preference", {"json": {"free_only": True, "price_min": 5}}),
    (
        "post",
        "/api/recommend/preference",
        {"content": '{"price_min": NaN}', "headers": {"Content-Type": "application/json"}},
    ),
    (
        "post",
        "/api/recommend/preference",
        {"content": '{"price_max": 1e400}', "headers": {"Content-Type": "application/json"}},
    ),
    (
        "post",
        "/api/recommend/preference",
        {"content": '{"min_positive_rate": Infinity}', "headers": {"Content-Type": "application/json"}},
    ),
]


@pytest.mark.parametrize("method,url,kwargs", _ENGLISH_RESIDUE_422_CASES)
def test_validation_422_no_english_residue(method, url, kwargs):
    """全路由 422 文案不得出现 Pydantic v2 英文原文（Input should / Field required / greater than 等）。"""
    resp = getattr(client, method)(url, **kwargs)
    _assert_error(resp, 422, 422)
    _assert_no_english_residue(resp.json()["message"])


@pytest.mark.parametrize(
    "method,url,kwargs,expected",
    [
        (
            "get",
            "/api/games?min_metacritic=abc&min_score=xyz&min_price=bad&max_price=worse",
            {},
            "参数错误：最低媒体评分 min_metacritic 必须是整数；最低价格 min_price 必须是数字；"
            "最高价格 max_price 必须是数字；最低好评率 min_score 必须是数字",
        ),
        (
            "get",
            "/api/games?uses_ai=abc&has_dlc=xyz&page=abc",
            {},
            "参数错误：是否使用 AI 的开关 uses_ai 必须是 true 或 false；"
            "是否有 DLC 的开关 has_dlc 必须是 true 或 false；页码 page 必须是整数",
        ),
        (
            "post",
            "/api/recommend/preference",
            {"json": {"top": 101, "min_positive_rate": 1.5, "price_min": -1}},
            "参数错误：价格下限 price_min 不能小于 0.0；最低好评率 min_positive_rate 不能大于 1.0；"
            "返回条数 top 不能大于 100",
        ),
    ],
)
def test_validation_422_multi_error_order_stable_and_joined_by_cn_semicolon(
    method, url, kwargs, expected
):
    """多错组合：用中文分号「；」连接（无 ASCII '; '），同一请求重复 3 次 message 逐字一致。"""
    messages = set()
    for _ in range(3):
        resp = getattr(client, method)(url, **kwargs)
        _assert_error(resp, 422, 422)
        message = resp.json()["message"]
        assert message == expected
        assert message.count("；") == expected.count("；") and message.count("；") >= 2
        assert "; " not in message
        _assert_no_english_residue(message)
        messages.add(message)
    assert len(messages) == 1


def test_validation_422_same_request_twice_no_residue_all_endpoints():
    """同一批坏请求重复发 3 次，message 必须完全一致（顺序稳定，无随机性）。"""
    for method, url, kwargs in _ENGLISH_RESIDUE_422_CASES[:33]:
        seen = []
        for _ in range(3):
            resp = getattr(client, method)(url, **kwargs)
            _assert_error(resp, 422, 422)
            seen.append(resp.json()["message"])
        assert len(set(seen)) == 1, (method, url, kwargs, seen)


# ---------------------------------------------------------------- v3.7 图片字段（header_image / screenshots）
MEDIA_URL_PREFIX = "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/"
MEDIA_URL_RE = re.compile(
    r"^https://shared\.akamai\.steamstatic\.com/store_item_assets/steam/apps/\d+/\S+$"
)


def _assert_media_url(url):
    """URL 必须是 Steam CDN 的 store_item_assets 图片地址。
    注：原始快照里有 62 款游戏的资源指向同系列其它 appid 目录（如 100 用 80 的 header.jpg），
    这是上游数据原样，不按 appid 精确匹配。"""
    assert isinstance(url, str) and MEDIA_URL_RE.match(url), url


def test_game_media_json_matches_db_and_schema():
    """data/game_media.json：与 games 表 appid 一一对应、字段合法、截图 ≤3 张、缺封面恰好 4 款。"""
    import json

    media_path = ROOT / "data" / "game_media.json"
    assert media_path.exists(), "缺少 data/game_media.json（运行 scripts/build_game_media.py 生成）"
    media = json.loads(media_path.read_text(encoding="utf-8"))
    db_ids = {str(r[0]) for r in _db_query("SELECT appid FROM games")}
    assert set(media.keys()) == db_ids
    assert len(media) == 5000
    missing_header = []
    cross_appid = []
    for appid, item in media.items():
        assert set(item.keys()) == {"header_image", "screenshots"}, appid
        assert isinstance(item["screenshots"], list) and len(item["screenshots"]) <= 3
        if item["header_image"] is None:
            missing_header.append(int(appid))
        else:
            _assert_media_url(item["header_image"])
            # 封面文件名两种：header.jpg（4833 款）与 header_alt_assets_<N>.jpg（163 款）
            assert re.search(r"/header(_alt_assets_\d+)?\.jpg$", item["header_image"].split("?")[0])
            m = re.search(r"/steam/apps/(\d+)/", item["header_image"])
            if m and m.group(1) != appid:
                cross_appid.append(int(appid))
        for s in item["screenshots"]:
            _assert_media_url(s)
    assert sorted(missing_header) == [91700, 203290, 210770, 461430]
    # 截图分布：4998 款 3 张 + 2 款 2 张 = 14,998 个 URL（文档写死的数由此兜底）
    from collections import Counter

    assert Counter(len(v["screenshots"]) for v in media.values()) == {3: 4998, 2: 2}
    assert sum(len(v["screenshots"]) for v in media.values()) == 14998
    # 上游快照原样：62 款游戏复用同系列其它 appid 目录下的封面/截图
    assert len(cross_appid) == 62, len(cross_appid)

    # scripts/build_game_media.py 解析函数的边界（--max-shots 0 必须返回空列表，不落 1 张）
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "build_game_media", ROOT / "scripts" / "build_game_media.py"
    )
    bgm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bgm)
    shot = MEDIA_URL_PREFIX + "730/ss_x.1920x1080.jpg"
    assert bgm._parse_screenshots(f"{shot},{shot}", 0) == []
    assert bgm._parse_screenshots(shot, -2) == []
    assert bgm._parse_screenshots(f"{shot},{shot},{shot}", 1) == [shot]
    assert bgm._parse_screenshots(f"{shot},{shot},", 3) == [shot]
    assert bgm._parse_screenshots(None, 3) == [] and bgm._parse_screenshots(float("nan"), 3) == []
    assert bgm._clean_url(float("nan")) is None
    assert bgm._clean_url(" https://x/a.jpg ") == "https://x/a.jpg"
    assert bgm._clean_url("javascript:alert(1)") is None


def test_games_list_items_have_header_image():
    data = _get_ok("/api/games?q=Counter-Strike&page_size=100")
    assert data["items"], "查询 Counter-Strike 应有结果"
    hit = [it for it in data["items"] if it["appid"] == 730]
    assert hit, "Counter-Strike 2（730）应在结果中"
    for it in data["items"]:
        assert "header_image" in it, it["appid"]
        if it["appid"] == 730:
            _assert_media_url(it["header_image"])
            assert it["header_image"].split("?")[0].endswith("/730/header.jpg")
        else:
            assert it["header_image"] is None or isinstance(it["header_image"], str)


def test_games_list_header_image_null_for_missing_cover():
    """4 款缺封面：header_image 返回 null（字段仍在，不省略）。"""
    for appid, kw in ((91700, "Divine Cybermancy"), (210770, "Sanctum 2"), (461430, "EmergeNYC")):
        data = _get_ok(f"/api/games?q={kw.replace(' ', '%20')}&page_size=50")
        row = [it for it in data["items"] if it["appid"] == appid]
        assert row, (appid, kw)
        assert row[0]["header_image"] is None


def test_games_list_header_image_stable_across_cached_repeat(monkeypatch, tmp_path):
    a = _get_ok("/api/games?sort=ccu&page=2&page_size=5")
    b = _get_ok("/api/games?sort=ccu&page=2&page_size=5")
    assert a == b
    assert all("header_image" in it for it in a["items"])
    assert any(it["header_image"] for it in a["items"])
    # 列表缓存 key 含 game_media.json 文件签名：media 换掉后同一请求必须拿到新结果（不能命中旧缓存）
    import src.api.main as api_main

    monkeypatch.setattr(api_main, "GAME_MEDIA_PATH", tmp_path / "not_exists.json")
    c = _get_ok("/api/games?sort=ccu&page=2&page_size=5")
    assert all(it["header_image"] is None for it in c["items"])


def test_game_detail_730_has_header_image_and_screenshots():
    data = _get_ok("/api/games/730")
    _assert_media_url(data["header_image"])
    assert data["header_image"].split("?")[0].endswith("/730/header.jpg")
    shots = data["screenshots"]
    assert isinstance(shots, list) and len(shots) == 3
    for s in shots:
        _assert_media_url(s)
        assert "/730/ss_" in s
    assert len(set(shots)) == len(shots)
    # 旧字段不受影响
    assert data["appid"] == 730 and isinstance(data["tags"], list) and data["tags"]


def test_game_detail_missing_header_image_is_null_but_screenshots_present():
    data = _get_ok("/api/games/91700")
    assert data["header_image"] is None
    assert isinstance(data["screenshots"], list) and len(data["screenshots"]) == 3
    for s in data["screenshots"]:
        _assert_media_url(s)


def test_top_games_items_have_header_image():
    data = _get_ok("/api/analytics/top-games?top=10&by=reviews")
    assert len(data) == 10
    for it in data:
        assert "header_image" in it, it["appid"]
        _assert_media_url(it["header_image"])


def test_similar_items_have_header_image():
    data = _get_ok("/api/recommend/similar/105600?top=5")
    for it in data["items"]:
        assert "header_image" in it
        assert it["header_image"] is None or it["header_image"].startswith(MEDIA_URL_PREFIX)


def test_preference_items_have_header_image():
    resp = client.post("/api/recommend/preference", json={"tags": ["Action"], "top": 5})
    assert resp.status_code == 200, resp.text[:300]
    data = _assert_envelope(resp.json(), 0)
    assert len(data["items"]) == 5
    for it in data["items"]:
        assert "header_image" in it
        assert it["header_image"] is None or it["header_image"].startswith(MEDIA_URL_PREFIX)


def test_media_file_missing_degrades_gracefully(monkeypatch, tmp_path):
    """game_media.json 不存在时：接口不报错，header_image 统一 null、screenshots 为 []。"""
    import src.api.main as api_main

    monkeypatch.setattr(api_main, "GAME_MEDIA_PATH", tmp_path / "not_exists.json")
    detail = _get_ok("/api/games/730")
    assert detail["header_image"] is None and detail["screenshots"] == []
    lst = _get_ok("/api/games?page_size=3&page=1&sort=reviews&order=desc")
    assert all(it["header_image"] is None for it in lst["items"])
    tops = _get_ok("/api/analytics/top-games?top=3")
    assert all(it["header_image"] is None for it in tops)
