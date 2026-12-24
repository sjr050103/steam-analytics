"""FastAPI 入口：统一返回 {code, message, data}。

启动（在仓库根 steam-analytics/ 下）：
    D:/anaconda3/python.exe -m uvicorn src.api.main:app --reload --port 8000
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "data" / "steam.db"
REVIEW_TOPICS_PATH = ROOT / "data" / "processed" / "review_topics.json"
VADER_VALIDATION_PATH = ROOT / "data" / "processed" / "vader_validation.json"

app = FastAPI(title="Steam 游戏市场分析与智能推荐系统 API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc: RequestValidationError):
    """把 FastAPI 默认的 422 detail 也统一成 {code, message, data} 返回包。"""
    parts = []
    for err in exc.errors():
        loc = ".".join(str(x) for x in err.get("loc", []) if x not in ("query", "path", "body"))
        parts.append(f"{loc}: {err.get('msg', 'invalid')}" if loc else str(err.get("msg", "invalid")))
    return JSONResponse(
        status_code=422,
        content={"code": 422, "message": "参数错误：" + "; ".join(parts), "data": None},
    )


# ---------------------------------------------------------------- 基础工具
def ok(data: Any = None, message: str = "ok") -> dict:
    return {"code": 0, "message": message, "data": data}


def fail(code: int, message: str) -> JSONResponse:
    return JSONResponse(status_code=code, content={"code": code, "message": message, "data": None})


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def rows_to_dicts(rows) -> list[dict]:
    return [dict(r) for r in rows]


def _round(value, ndigits: int = 4):
    return None if value is None else round(float(value), ndigits)


# ---------------------------------------------------------------- 请求体
class PreferenceRequest(BaseModel):
    tags: Optional[list[str]] = None
    price_min: Optional[float] = Field(default=None, ge=0)
    price_max: Optional[float] = Field(default=None, ge=0)
    min_positive_rate: Optional[float] = Field(default=None, ge=0, le=1)
    free_only: bool = False
    top: int = Field(default=20, ge=1, le=100)


# ---------------------------------------------------------------- 健康检查
@app.get("/api/health")
def health():
    return ok({"status": "up", "db_exists": DB_PATH.exists()})


# ---------------------------------------------------------------- 游戏列表 / 详情
@app.get("/api/games")
def list_games(
    q: Optional[str] = None,
    tag: Optional[str] = None,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    min_score: Optional[float] = None,
    page: int = 1,
    page_size: int = 20,
):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)
    where = ["1=1"]
    params: list[Any] = []
    if q:
        where.append("g.name LIKE ? ESCAPE '\\'")
        kw = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params.append(f"%{kw}%")
    if tag:
        where.append(
            "EXISTS (SELECT 1 FROM game_tags t WHERE t.appid = g.appid AND t.tag = ?)"
        )
        params.append(tag)
    if min_price is not None:
        where.append("g.price >= ?")
        params.append(min_price)
    if max_price is not None:
        where.append("g.price <= ?")
        params.append(max_price)
    if min_score is not None:
        where.append("g.positive_rate >= ?")
        params.append(min_score)
    where_sql = " AND ".join(where)

    conn = get_conn()
    try:
        total = conn.execute(
            f"SELECT COUNT(*) AS n FROM games g WHERE {where_sql}", params
        ).fetchone()["n"]
        rows = conn.execute(
            f"""SELECT g.appid, g.name, g.developer, g.publisher, g.positive_rate,
                       g.price, g.release_year, g.ccu, g.owners_mid, g.genres,
                       (g.positive + g.negative) AS reviews_total
                FROM games g
                WHERE {where_sql}
                ORDER BY reviews_total DESC, g.appid ASC
                LIMIT ? OFFSET ?""",
            params + [page_size, (page - 1) * page_size],
        ).fetchall()
    finally:
        conn.close()
    return ok(
        {
            "total": total,
            "page": page,
            "page_size": page_size,
            "items": rows_to_dicts(rows),
        }
    )


@app.get("/api/games/{appid}")
def game_detail(appid: int):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM games WHERE appid = ?", (appid,)).fetchone()
        if row is None:
            return fail(404, f"游戏 {appid} 不存在")
        tags = conn.execute(
            "SELECT tag FROM game_tags WHERE appid = ? ORDER BY tag_count DESC, tag ASC",
            (appid,),
        ).fetchall()
    finally:
        conn.close()
    data = dict(row)
    data["tags"] = [t["tag"] for t in tags]
    data["reviews_total"] = (data.get("positive") or 0) + (data.get("negative") or 0)
    return ok(data)


# ---------------------------------------------------------------- 推荐
@app.get("/api/recommend/similar/{appid}")
def recommend_similar(appid: int, top: int = 10):
    top = min(max(top, 1), 50)
    try:
        from src.recommend import similar
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"推荐模块未就绪：{exc}")
    result = similar.similar_games(appid, top=top)
    if result is None:
        return fail(404, f"游戏 {appid} 不存在")
    return ok(result)


@app.post("/api/recommend/preference")
def recommend_preference(req: PreferenceRequest):
    try:
        from src.recommend import preference
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"推荐模块未就绪：{exc}")
    result = preference.recommend_by_preference(
        tags=req.tags,
        price_min=req.price_min,
        price_max=req.price_max,
        min_positive_rate=req.min_positive_rate,
        free_only=req.free_only,
        top=req.top,
    )
    return ok(result)


# ---------------------------------------------------------------- 市场分析
@app.get("/api/analytics/overview")
def analytics_overview():
    try:
        from src.analysis import market
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"分析模块未就绪：{exc}")
    return ok(market.overview())


@app.get("/api/analytics/tags")
def analytics_tags(top: int = 20):
    try:
        from src.analysis import market
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"分析模块未就绪：{exc}")
    return ok(market.top_tags(top=min(max(top, 1), 100)))


@app.get("/api/analytics/price")
def analytics_price():
    try:
        from src.analysis import market
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"分析模块未就绪：{exc}")
    return ok(market.price_bands())


@app.get("/api/analytics/year")
def analytics_year():
    try:
        from src.analysis import market
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"分析模块未就绪：{exc}")
    return ok(market.by_year())


@app.get("/api/analytics/genre")
def analytics_genre(top: int = 10):
    try:
        from src.analysis import market
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"分析模块未就绪：{exc}")
    return ok(market.by_genre(top=min(max(top, 1), 50)))


@app.get("/api/analytics/positive-rate")
def analytics_positive_rate():
    try:
        from src.analysis import market
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"分析模块未就绪：{exc}")
    return ok(market.positive_rate_distribution())


@app.get("/api/analytics/top-games")
def analytics_top_games(top: int = 10, by: str = "reviews"):
    if by not in ("reviews", "positive_rate", "ccu"):
        return fail(422, "by 只能是 reviews / positive_rate / ccu")
    try:
        from src.analysis import market
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"分析模块未就绪：{exc}")
    return ok(market.top_games(top=min(max(top, 1), 50), by=by))


@app.get("/api/analytics/metacritic")
def analytics_metacritic():
    """Metacritic 专业评分 vs Steam 玩家好评率（仅统计有媒体评分的游戏）。"""
    try:
        from src.analysis import market
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"分析模块未就绪：{exc}")
    return ok(market.metacritic_vs_positive_rate())


@app.get("/api/analytics/publishers")
def analytics_publishers():
    """发行商集中度（按评论量份额，Top20 + CR5/CR10/CR20 + HHI）。"""
    try:
        from src.analysis import market
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"分析模块未就绪：{exc}")
    return ok(market.publisher_concentration())


# ---------------------------------------------------------------- 评论口碑（读 review_summary，B 产出）
def _parse_keywords(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, list):
        return [str(x) for x in value]
    text = str(value).strip()
    if not text:
        return []
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [str(x) for x in parsed]
    except Exception:  # noqa: BLE001
        pass
    return [x.strip() for x in text.split(",") if x.strip()]


_LENGTH_BUCKETS = ("<50字", "50-149字", "150-499字", "500字+")


def _load_topics_meta() -> dict[int, dict]:
    """读取 review_topics.json 的全局主题元信息（名称、代表词、全局占比）。"""
    if not REVIEW_TOPICS_PATH.is_file():
        return {}
    try:
        payload = json.loads(REVIEW_TOPICS_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    return {
        int(t.get("topic_id", i)): {
            "name": t.get("name", ""),
            "top_words": t.get("top_words", []),
            "share": t.get("share"),
        }
        for i, t in enumerate(payload.get("topics") or [])
    }


def _parse_topics(value: Any, meta: dict[int, dict]) -> list[dict]:
    if not value:
        return []
    try:
        items = json.loads(value) if isinstance(value, str) else value
    except Exception:  # noqa: BLE001
        return []
    if not isinstance(items, list):
        return []
    out = []
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            continue
        tid = int(it.get("topic_id", i))
        m = meta.get(tid, {})
        out.append(
            {
                "topic_id": tid,
                "name": it.get("name") or m.get("name", ""),
                "share": _round(it.get("share")),
                "top_words": m.get("top_words", []),
            }
        )
    out.sort(key=lambda x: (-(x["share"] or 0), x["topic_id"]))
    return out


def _vader_agreement() -> dict | None:
    """全局 VADER 与玩家点赞一致率（来自 data/processed/vader_validation.json）。"""
    if not VADER_VALIDATION_PATH.is_file():
        return None
    try:
        payload = json.loads(VADER_VALIDATION_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
    return {
        "n": payload.get("n"),
        "strict_accuracy": _round((payload.get("strict") or {}).get("accuracy")),
        "lenient_accuracy": _round((payload.get("lenient") or {}).get("accuracy")),
        "note": "VADER 词典法与玩家点赞的一致率（严格口径：中性算未命中），仅供参考",
    }


def _length_distribution(conn: sqlite3.Connection, appid: int) -> list[dict]:
    """按 review_text 字符数分固定 4 档（左闭右开，最后一档含 500 及以上）。"""
    rows = conn.execute(
        """SELECT CASE
                      WHEN LENGTH(review_text) < 50 THEN 0
                      WHEN LENGTH(review_text) < 150 THEN 1
                      WHEN LENGTH(review_text) < 500 THEN 2
                      ELSE 3
                  END AS idx,
                  COUNT(*) AS n,
                  SUM(voted_up) AS up
           FROM reviews
           WHERE appid = ? AND review_text IS NOT NULL
           GROUP BY idx""",
        (appid,),
    ).fetchall()
    stats = {int(r["idx"]): (int(r["n"]), int(r["up"] or 0)) for r in rows}
    result = []
    for idx, bucket in enumerate(_LENGTH_BUCKETS):
        n, up = stats.get(idx, (0, 0))
        result.append(
            {
                "bucket": bucket,
                "reviews": n,
                "positive_rate": round(up / n, 4) if n else None,
            }
        )
    return result


@app.get("/api/analytics/reviews")
def analytics_reviews(appid: int):
    conn = get_conn()
    try:
        game = conn.execute(
            "SELECT appid, name FROM games WHERE appid = ?", (appid,)
        ).fetchone()
        if game is None:
            return fail(404, f"游戏 {appid} 不存在")
        votes = conn.execute(
            """SELECT SUM(CASE WHEN voted_up = 1 THEN 1 ELSE 0 END) AS positive,
                      SUM(CASE WHEN voted_up = 0 THEN 1 ELSE 0 END) AS negative
               FROM reviews WHERE appid = ?""",
            (appid,),
        ).fetchone()
        summary_rows = conn.execute(
            """SELECT date, review_count, positive_rate, sentiment_score,
                      negative_keywords, positive_keywords, topics
               FROM review_summary WHERE appid = ? ORDER BY date ASC""",
            (appid,),
        ).fetchall()
        length_distribution = _length_distribution(conn, appid)
    finally:
        conn.close()

    trend = []
    keyword_counter: dict[str, int] = {}
    keyword_order: dict[str, int] = {}
    sentiments: list[float] = []
    positive_keywords: list[str] = []
    topics: list[dict] = []
    topics_meta = _load_topics_meta()
    for r in summary_rows:
        # 评论数据无时间戳：review_summary 的 date 固定为 'all'，不作为时间趋势返回
        if str(r["date"]) != "all":
            trend.append(
                {
                    "date": r["date"],
                    "review_count": r["review_count"],
                    "positive_rate": _round(r["positive_rate"]),
                    "sentiment_score": _round(r["sentiment_score"]),
                }
            )
        if r["sentiment_score"] is not None:
            sentiments.append(float(r["sentiment_score"]))
        for kw in _parse_keywords(r["negative_keywords"]):
            keyword_counter[kw] = keyword_counter.get(kw, 0) + 1
            keyword_order.setdefault(kw, len(keyword_order))
        if not positive_keywords:
            positive_keywords = _parse_keywords(r["positive_keywords"])
        if not topics:
            topics = _parse_topics(r["topics"], topics_meta)

    # 同分时保持 review_summary 中关键词的原始顺序（即 TF-IDF 权重顺序），不按字母排
    top_keywords = [
        {"keyword": k, "count": v}
        for k, v in sorted(
            keyword_counter.items(), key=lambda kv: (-kv[1], keyword_order[kv[0]])
        )[:15]
    ]
    positive = int(votes["positive"] or 0) if votes else 0
    negative = int(votes["negative"] or 0) if votes else 0
    return ok(
        {
            "appid": appid,
            "name": game["name"],
            "sentiment_distribution": {"positive": positive, "negative": negative},
            "avg_sentiment_score": round(sum(sentiments) / len(sentiments), 4)
            if sentiments
            else None,
            "trend": trend,
            "top_keywords": top_keywords,
            "positive_keywords": positive_keywords,
            "topics": topics,
            "vader_agreement": _vader_agreement(),
            "length_distribution": length_distribution,
        }
    )


@app.get("/api/analytics/reviews/games")
def analytics_reviews_games(limit: int = 100):
    conn = get_conn()
    try:
        rows = conn.execute(
            """SELECT r.appid AS appid,
                      g.name AS name,
                      COUNT(*) AS reviews,
                      g.positive_rate AS positive_rate
               FROM reviews r
               JOIN games g ON g.appid = r.appid
               GROUP BY r.appid, g.name, g.positive_rate
               ORDER BY reviews DESC, r.appid ASC
               LIMIT ?""",
            (min(max(limit, 1), 100),),
        ).fetchall()
    finally:
        conn.close()
    return ok(
        [
            {
                "appid": int(r["appid"]),
                "name": r["name"],
                "reviews": int(r["reviews"]),
                "positive_rate": _round(r["positive_rate"]),
            }
            for r in rows
        ]
    )


# ---------------------------------------------------------------- 好评率预测
@app.get("/api/predict/{appid}")
def predict(appid: int):
    try:
        from src.model import predict as predict_mod
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"模型模块未就绪：{exc}")
    try:
        result = predict_mod.predict_positive_rate(appid)
    except FileNotFoundError as exc:
        return fail(500, f"模型未训练：{exc}")
    if result is None:
        return fail(404, f"游戏 {appid} 不存在")
    # 发售前模型：只用发售前可得信息（价格/类型/标签/年份/成就等 + 开发商历史口碑）
    try:
        result["pre_release"] = predict_mod.predict_pre_release(appid)
    except FileNotFoundError:
        result["pre_release"] = None
    return ok(result)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("src.api.main:app", host="127.0.0.1", port=8000, reload=False)
