"""D3 数据质量自动化测试：只读真实 data/steam.db 做完整性/一致性断言。

运行（仓库根）：
    D:/anaconda3/python.exe -m pytest tests -q
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DB_PATH = ROOT / "data" / "steam.db"

EXPECTED_GAMES = 5000
EXPECTED_GAME_TAGS = 95130
EXPECTED_REVIEWS = 50000
EXPECTED_REVIEW_SUMMARY = 100


def _connect_ro() -> sqlite3.Connection:
    """以 SQLite URI 只读模式打开数据库（任何写操作都会被拒绝）。"""
    assert DB_PATH.is_file(), f"数据库不存在: {DB_PATH}"
    return sqlite3.connect(f"{DB_PATH.resolve().as_uri()}?mode=ro", uri=True)


@pytest.fixture(scope="module")
def conn():
    c = _connect_ro()
    try:
        yield c
    finally:
        c.close()


def _scalar(conn: sqlite3.Connection, sql: str, params: tuple = ()):
    return conn.execute(sql, params).fetchone()[0]


# ---------------------------------------------------------------- 表行数
def test_games_count(conn):
    assert _scalar(conn, "SELECT COUNT(*) FROM games") == EXPECTED_GAMES


def test_game_tags_count(conn):
    assert _scalar(conn, "SELECT COUNT(*) FROM game_tags") == EXPECTED_GAME_TAGS


def test_reviews_count(conn):
    assert _scalar(conn, "SELECT COUNT(*) FROM reviews") == EXPECTED_REVIEWS


def test_review_summary_count(conn):
    assert _scalar(conn, "SELECT COUNT(*) FROM review_summary") == EXPECTED_REVIEW_SUMMARY


# ---------------------------------------------------------------- 孤儿数据
def test_no_orphan_game_tags(conn):
    orphan = _scalar(
        conn,
        """SELECT COUNT(*) FROM game_tags t
           LEFT JOIN games g ON g.appid = t.appid
           WHERE g.appid IS NULL""",
    )
    assert orphan == 0


def test_all_game_tags_appids_in_games(conn):
    missing = _scalar(
        conn,
        """SELECT COUNT(*) FROM game_tags
           WHERE appid NOT IN (SELECT appid FROM games)""",
    )
    assert missing == 0
    # 逐行核对：每个标签的 appid 都能在 games 中找到
    unmatched = _scalar(
        conn,
        """SELECT COUNT(*) FROM game_tags t
           WHERE NOT EXISTS (SELECT 1 FROM games g WHERE g.appid = t.appid)""",
    )
    assert unmatched == 0


def test_no_orphan_reviews(conn):
    orphan = _scalar(
        conn,
        """SELECT COUNT(*) FROM reviews r
           LEFT JOIN games g ON g.appid = r.appid
           WHERE g.appid IS NULL""",
    )
    assert orphan == 0


def test_all_reviews_appids_in_games(conn):
    missing = _scalar(
        conn,
        """SELECT COUNT(*) FROM reviews
           WHERE appid NOT IN (SELECT appid FROM games)""",
    )
    assert missing == 0
    unmatched = _scalar(
        conn,
        """SELECT COUNT(*) FROM reviews r
           WHERE NOT EXISTS (SELECT 1 FROM games g WHERE g.appid = r.appid)""",
    )
    assert unmatched == 0


def test_review_summary_appids_valid(conn):
    orphan = _scalar(
        conn,
        """SELECT COUNT(*) FROM review_summary rs
           LEFT JOIN games g ON g.appid = rs.appid
           WHERE g.appid IS NULL""",
    )
    assert orphan == 0


# ---------------------------------------------------------------- 唯一性
def test_no_duplicate_games(conn):
    dup = _scalar(
        conn,
        """SELECT COUNT(*) FROM (
               SELECT appid FROM games GROUP BY appid HAVING COUNT(*) > 1
           )""",
    )
    assert dup == 0
    assert _scalar(conn, "SELECT COUNT(DISTINCT appid) FROM games") == EXPECTED_GAMES


def test_no_duplicate_game_tags(conn):
    dup = _scalar(
        conn,
        """SELECT COUNT(*) FROM (
               SELECT appid, tag FROM game_tags
               GROUP BY appid, tag HAVING COUNT(*) > 1
           )""",
    )
    assert dup == 0


def test_no_duplicate_review_ids(conn):
    dup = _scalar(
        conn,
        """SELECT COUNT(*) FROM (
               SELECT review_id FROM reviews GROUP BY review_id HAVING COUNT(*) > 1
           )""",
    )
    assert dup == 0


# ---------------------------------------------------------------- 数值范围
def test_positive_rate_in_unit_interval(conn):
    out_of_range = _scalar(
        conn,
        """SELECT COUNT(*) FROM games
           WHERE positive_rate < 0 OR positive_rate > 1""",
    )
    assert out_of_range == 0
    nulls = _scalar(conn, "SELECT COUNT(*) FROM games WHERE positive_rate IS NULL")
    assert nulls == 0
    mn, mx = conn.execute(
        "SELECT MIN(positive_rate), MAX(positive_rate) FROM games"
    ).fetchone()
    assert 0 <= mn <= mx <= 1


def test_price_non_negative(conn):
    negative = _scalar(conn, "SELECT COUNT(*) FROM games WHERE price < 0")
    assert negative == 0
    nulls = _scalar(conn, "SELECT COUNT(*) FROM games WHERE price IS NULL")
    assert nulls == 0
    assert _scalar(conn, "SELECT MIN(price) FROM games") >= 0


def test_voted_up_is_binary(conn):
    bad = _scalar(conn, "SELECT COUNT(*) FROM reviews WHERE voted_up NOT IN (0, 1)")
    assert bad == 0


# ---------------------------------------------------------------- 口碑汇总一致性
def test_review_summary_dates_and_coverage(conn):
    dates = {
        row[0] for row in conn.execute("SELECT DISTINCT date FROM review_summary")
    }
    assert dates == {"all"}

    summary_appids = {
        int(r[0]) for r in conn.execute("SELECT appid FROM review_summary")
    }
    review_appids = {int(r[0]) for r in conn.execute("SELECT DISTINCT appid FROM reviews")}
    assert len(summary_appids) == EXPECTED_REVIEW_SUMMARY
    assert summary_appids == review_appids


def test_review_summary_matches_reviews(conn):
    rows = conn.execute(
        """SELECT rs.appid,
                  rs.review_count,
                  (SELECT COUNT(*) FROM reviews r WHERE r.appid = rs.appid),
                  rs.positive_rate,
                  (SELECT ROUND(AVG(r.voted_up), 4) FROM reviews r WHERE r.appid = rs.appid),
                  rs.sentiment_score,
                  rs.negative_keywords
           FROM review_summary rs"""
    ).fetchall()
    assert len(rows) == EXPECTED_REVIEW_SUMMARY
    for appid, review_count, actual_count, positive_rate, actual_rate, sentiment, keywords in rows:
        assert review_count == actual_count, appid
        assert positive_rate is not None and 0 <= positive_rate <= 1, appid
        assert positive_rate == pytest.approx(actual_rate, abs=1e-4), appid
        assert sentiment is not None and -1 <= sentiment <= 1, appid
        parsed = json.loads(keywords) if keywords else []
        assert isinstance(parsed, list), appid
        assert all(isinstance(k, str) and k for k in parsed), appid


# ---------------------------------------------------------------- 只读保护
def test_readonly_connection_rejects_write(conn):
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("CREATE TABLE __d3_should_not_exist__ (id INTEGER)")


# ---------------------------------------------------------------- v2 扩展字段
def test_games_v2_columns_populated(conn):
    """v2 新增的 8 个游戏字段已入库且取值合理。"""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(games)")}
    for col in (
        "metacritic", "achievements", "windows", "mac", "linux",
        "categories", "languages_count", "required_age",
    ):
        assert col in cols, col
    # Metacritic 只有部分游戏有分（实测 1930 款）
    assert _scalar(conn, "SELECT COUNT(*) FROM games WHERE metacritic > 0") == 1930
    assert _scalar(conn, "SELECT COUNT(*) FROM games WHERE metacritic < 0 OR metacritic > 100") == 0
    # 平台字段是 0/1；Windows 全部为 1
    for col in ("windows", "mac", "linux"):
        assert _scalar(conn, f"SELECT COUNT(*) FROM games WHERE {col} NOT IN (0, 1)") == 0
    assert _scalar(conn, "SELECT COUNT(*) FROM games WHERE windows = 1") == EXPECTED_GAMES
    # 类别：实测仅 11 款为空（占 0.2%），允许极少量缺失
    assert _scalar(conn, "SELECT COUNT(*) FROM games WHERE categories IS NULL OR TRIM(categories) = ''") <= 50
    assert _scalar(conn, "SELECT COUNT(*) FROM games WHERE languages_count < 0") == 0
    assert _scalar(conn, "SELECT COUNT(*) FROM games WHERE achievements < 0") == 0
    assert _scalar(conn, "SELECT COUNT(*) FROM games WHERE required_age < 0") == 0


def test_reviews_per_app_is_500(conn):
    rows = conn.execute(
        "SELECT appid, COUNT(*) FROM reviews GROUP BY appid"
    ).fetchall()
    assert len(rows) == EXPECTED_REVIEW_SUMMARY
    assert all(cnt == 500 for _appid, cnt in rows)
    assert sum(cnt for _appid, cnt in rows) == EXPECTED_REVIEWS


def test_review_summary_v2_fields(conn):
    """positive_keywords / topics 均已写入；主题占比每款合计≈1（无差评游戏除外）。"""
    rows = conn.execute(
        "SELECT appid, negative_keywords, positive_keywords, topics FROM review_summary"
    ).fetchall()
    assert len(rows) == EXPECTED_REVIEW_SUMMARY
    for appid, neg, pos, topics in rows:
        assert neg is not None and pos is not None, appid
        parsed_pos = json.loads(pos)
        assert isinstance(parsed_pos, list), appid
        assert all(isinstance(k, str) and k for k in parsed_pos), appid
        assert topics is not None, appid
        parsed_topics = json.loads(topics)
        assert isinstance(parsed_topics, list) and len(parsed_topics) == 10, appid
        for t in parsed_topics:
            assert {"topic_id", "name", "share"} <= set(t.keys()), appid
            assert isinstance(t["name"], str) and t["name"], appid
            assert 0 <= t["share"] <= 1, appid
        shares = [t["share"] for t in parsed_topics]
        assert shares == sorted(shares, reverse=True), appid
        neg_count = _scalar(
            conn, "SELECT COUNT(*) FROM reviews WHERE appid = ? AND voted_up = 0", (appid,)
        )
        if neg_count > 0:
            assert abs(sum(shares) - 1.0) <= 0.01, appid
        else:
            assert sum(shares) == 0, appid


def test_processed_v2_artifacts():
    """v2 处理产物齐全且结构符合约定。"""
    processed = ROOT / "data" / "processed"
    topics = json.loads((processed / "review_topics.json").read_text(encoding="utf-8"))
    assert topics["k"] == 10 and len(topics["topics"]) == 10
    assert len(topics["by_app"]) == EXPECTED_REVIEW_SUMMARY
    assert abs(sum(t["share"] for t in topics["topics"]) - 1.0) <= 0.01

    vader = json.loads((processed / "vader_validation.json").read_text(encoding="utf-8"))
    assert vader["n"] == EXPECTED_REVIEWS
    assert 0 <= vader["strict"]["accuracy"] <= 1
    assert 0 <= vader["lenient"]["accuracy"] <= 1
    assert len(vader["by_app"]) == EXPECTED_REVIEW_SUMMARY

    metrics = json.loads((processed / "model_metrics.json").read_text(encoding="utf-8"))
    pre = metrics["pre_release"]
    assert pre["n_samples"] == EXPECTED_GAMES
    assert {"cv", "temporal_2023", "rolling", "model_comparison"} <= set(pre.keys())
    assert pre["temporal_2023"]["train_n"] == 3987
    assert pre["temporal_2023"]["test_n"] == 1013
    assert [r["test_year"] for r in pre["rolling"]] == [2022, 2023, 2024, 2025]

    ev = json.loads((processed / "recommend_eval.json").read_text(encoding="utf-8"))
    assert {"hit_rate_at_10", "random_baseline", "genre_jaccard", "rare_genre_hit"} <= set(ev.keys())
    assert ev["n_games_evaluated"] > 0


# ---------------------------------------------------------------- v3 扩展字段与产物
def test_games_v3_columns_populated(conn):
    """v3 新增的详情/AI 披露字段已入库且取值合理。"""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(games)")}
    for col in ("about_the_game", "website", "dlc_count", "uses_ai", "ai_disclosure"):
        assert col in cols, col
    assert _scalar(conn, "SELECT COUNT(*) FROM games WHERE TRIM(about_the_game) <> ''") == 4973
    assert _scalar(conn, "SELECT COUNT(*) FROM games WHERE TRIM(website) <> ''") == 3956
    assert _scalar(conn, "SELECT COUNT(*) FROM games WHERE uses_ai = 1") == 109
    assert _scalar(conn, "SELECT COUNT(*) FROM games WHERE uses_ai NOT IN (0, 1)") == 0
    assert _scalar(conn, "SELECT COUNT(*) FROM games WHERE dlc_count < 0") == 0
    assert _scalar(conn, "SELECT COUNT(*) FROM games WHERE dlc_count > 0") == 2907
    # uses_ai=1 必有披露文本，=0 必无
    assert _scalar(conn, "SELECT COUNT(*) FROM games WHERE uses_ai = 1 AND TRIM(ai_disclosure) = ''") == 0
    assert _scalar(conn, "SELECT COUNT(*) FROM games WHERE uses_ai = 0 AND TRIM(ai_disclosure) <> ''") == 0
    # 简介文本不应残留 HTML 标签
    assert _scalar(conn, "SELECT COUNT(*) FROM games WHERE about_the_game LIKE '%<%>%'") == 0


def test_processed_v3_artifacts():
    """v3 评估产物齐全且结构符合约定。"""
    processed = ROOT / "data" / "processed"
    cal = json.loads((processed / "model_calibration.json").read_text(encoding="utf-8"))
    strict = cal["full_model"]["strict_holdout"]
    assert strict["n"] == 1000
    assert {"brier", "log_loss", "ece", "bins"} <= set(strict.keys())
    assert len(strict["bins"]) == 10
    assert 0 < strict["ece"] < 0.05
    pre = cal["pre_release"]["temporal_2023"]
    assert pre["n"] == 1013
    assert {"has_history", "no_history"} <= set(pre["by_developer_history"].keys())
    assert {"2023", "2024", "2025", "2026"} == set(pre["by_year"].keys())

    rec = json.loads((processed / "recommend_eval_v3.json").read_text(encoding="utf-8"))
    assert rec["n_evaluated"] == 4987
    assert {"similar", "diversity", "cold_start", "preference"} <= set(rec.keys())
    assert rec["preference"]["filter_violation_rate"] == 0.0
    assert rec["preference"]["reason_empty_rate"] == 0.0
    assert rec["preference"]["breakdown_max_err"] <= 0.0002

    m3 = json.loads((processed / "market_v3.json").read_text(encoding="utf-8"))
    assert {"ai_disclosure", "dlc", "detail_coverage"} <= set(m3.keys())
    assert m3["ai_disclosure"]["total_games"] == EXPECTED_GAMES
    assert m3["ai_disclosure"]["disclosed"] == 109
    assert len(m3["dlc"]["buckets"]) == 5
    assert sum(b["games"] for b in m3["dlc"]["buckets"]) == EXPECTED_GAMES
