"""FastAPI 入口：统一返回 {code, message, data}。

启动（在仓库根 steam-analytics/ 下）：
    D:/anaconda3/python.exe -m uvicorn src.api.main:app --reload --port 8000

约定（v2.1）：
- 成功：HTTP 200，{"code": 0, "message": "ok", "data": ...}
- 业务错误：HTTP 404/422/500，{"code": 404|422|500, "message": "...", "data": null}
- 未匹配路由 / 方法不允许 / 未捕获异常也走同一返回包（由全局异常处理器兜底）
"""
from __future__ import annotations

import ast
import json
import logging
import math
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, model_validator
from starlette.exceptions import HTTPException as StarletteHTTPException

APP_VERSION = "0.3.0"
ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "data" / "steam.db"
MODEL_PATH = ROOT / "data" / "processed" / "model_positive_rate.joblib"
PRE_RELEASE_MODEL_PATH = ROOT / "data" / "processed" / "model_pre_release.joblib"
REVIEW_TOPICS_PATH = ROOT / "data" / "processed" / "review_topics.json"
VADER_VALIDATION_PATH = ROOT / "data" / "processed" / "vader_validation.json"

logger = logging.getLogger("steam.api")

app = FastAPI(title="Steam 游戏市场分析与智能推荐系统 API", version=APP_VERSION)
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


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    """未匹配路由(404) / 方法不允许(405) 等也统一成 {code, message, data} 返回包。"""
    code = int(exc.status_code)
    if code == 404:
        message = f"接口不存在：{request.method} {request.url.path}"
    elif code == 405:
        message = f"方法不允许：{request.method} {request.url.path}"
    else:
        message = str(exc.detail) if exc.detail else "请求错误"
    return JSONResponse(
        status_code=code,
        content={"code": code, "message": message, "data": None},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """兜底：未捕获异常返回统一 500 返回包，并记录日志，不把堆栈暴露给调用方。"""
    logger.exception("未处理异常 %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "code": 500,
            "message": f"服务内部错误：{type(exc).__name__}",
            "data": None,
        },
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

    @model_validator(mode="after")
    def _check_price_range(self):
        if (
            self.price_min is not None
            and self.price_max is not None
            and self.price_min > self.price_max
        ):
            raise ValueError("price_min 不能大于 price_max")
        return self


def _parse_categories(raw: Any) -> list[str]:
    """把 categories 原始字符串（如 "['Multi-player', 'Co-op']"）解析成字符串列表。"""
    if not raw:
        return []
    text = str(raw).strip()
    if not text:
        return []
    try:
        parsed = ast.literal_eval(text)
        if isinstance(parsed, (list, tuple)):
            return [str(x).strip() for x in parsed if str(x).strip()]
    except (ValueError, SyntaxError):
        pass
    return [x.strip() for x in text.split(",") if x.strip()]


# ---------------------------------------------------------------- 健康检查
@app.get("/api/health")
def health():
    """部署探活：数据库、评论数、两个模型文件是否就绪。"""
    db_ok = DB_PATH.exists()
    reviews = 0
    if db_ok:
        try:
            conn = get_conn()
            try:
                reviews = int(conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0])
            finally:
                conn.close()
        except sqlite3.Error:
            db_ok = False
            reviews = 0
    model_ok = MODEL_PATH.is_file()
    pre_ok = PRE_RELEASE_MODEL_PATH.is_file()
    return ok(
        {
            "status": "up" if (db_ok and model_ok) else "degraded",
            "version": APP_VERSION,
            "db_exists": db_ok,
            "model_exists": model_ok,
            "pre_release_model_exists": pre_ok,
            "reviews": reviews,
        }
    )


# ---------------------------------------------------------------- 游戏列表 / 详情
_GAMES_SORT_COLUMNS = {
    "reviews": "reviews_total",
    "positive_rate": "positive_rate",
    "price": "price",
    "release_year": "release_year",
    "ccu": "ccu",
}


@app.get("/api/games")
def list_games(
    q: Optional[str] = None,
    tag: Optional[str] = None,
    developer: Optional[str] = None,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    min_score: Optional[float] = None,
    sort: str = "reviews",
    order: str = "desc",
    page: int = 1,
    page_size: int = 20,
):
    """游戏列表：搜索(q 名称) / 筛选(tag、developer、价格、最低好评率) / 排序 / 分页。

    - min_score 为 0–1 小数（好评率下限）；min_price/max_price 单位美元；
    - sort ∈ reviews / positive_rate / price / release_year / ccu；order ∈ asc / desc；
    - page/page_size 自动收敛到合法范围（page≥1，page_size 1–100）。
    """
    if sort not in _GAMES_SORT_COLUMNS:
        return fail(422, "sort 只能是 " + " / ".join(_GAMES_SORT_COLUMNS))
    order = (order or "").lower()
    if order not in ("asc", "desc"):
        return fail(422, "order 只能是 asc / desc")
    if min_price is not None and (math.isnan(min_price) or min_price < 0):
        return fail(422, "min_price 不能为负")
    if max_price is not None and (math.isnan(max_price) or max_price < 0):
        return fail(422, "max_price 不能为负")
    if min_price is not None and max_price is not None and min_price > max_price:
        return fail(422, "min_price 不能大于 max_price")
    if min_score is not None and not (0 <= min_score <= 1):
        return fail(422, "min_score 取值范围为 0–1（好评率下限）")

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
    if developer:
        where.append("g.developer LIKE ? ESCAPE '\\'")
        kw = developer.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params.append(f"%{kw}%")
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
    order_sql = f"{_GAMES_SORT_COLUMNS[sort]} {order.upper()}, g.appid ASC"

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
                ORDER BY {order_sql}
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
    data["categories_list"] = _parse_categories(data.get("categories"))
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


@app.get("/api/analytics/ai")
def analytics_ai():
    """AI 使用披露洞察（uses_ai=1 的占比、按年份/品类、披露组与未披露组好评率对比）。

    另附 DLC 数量结构（dlc）与详情字段覆盖度（detail_coverage），均来自 games 表 v3 新列。
    """
    try:
        from src.analysis import market
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"分析模块未就绪：{exc}")
    return ok(
        {
            "ai_disclosure": market.ai_disclosure(),
            "dlc": market.dlc_structure(),
            "detail_coverage": market.detail_coverage(),
        }
    )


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


@lru_cache(maxsize=8)
def _load_json_cached(path_str: str, mtime_ns: int, size: int) -> Any:
    """按 (路径, mtime, 大小) 缓存 JSON 文件内容；文件更新自动失效。"""
    return json.loads(Path(path_str).read_text(encoding="utf-8"))


def _load_json_file(path: Path) -> Any | None:
    """读取 JSON 文件（带缓存）；文件不存在或解析失败返回 None。"""
    try:
        st = path.stat()
    except OSError:
        return None
    try:
        return _load_json_cached(str(path), st.st_mtime_ns, st.st_size)
    except Exception:  # noqa: BLE001
        return None


def _load_topics_meta() -> dict[int, dict]:
    """读取 review_topics.json 的全局主题元信息（名称、代表词、全局占比）。"""
    payload = _load_json_file(REVIEW_TOPICS_PATH)
    if not isinstance(payload, dict):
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
    payload = _load_json_file(VADER_VALIDATION_PATH)
    if not isinstance(payload, dict):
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


@app.get("/api/analytics/reviews/samples")
def analytics_reviews_samples(appid: int, n: int = 3):
    """代表性评论样本：好评/差评各最多 n 条（优先 80–400 字符的短评，便于页面展示）。

    - n 自动收敛到 1–10；
    - 返回 positive/negative 两个数组，每条含 review_id / text / voted_up；
    - 优先取长度 80–400 的评论；不足 n 条时按长度升序补齐（最多截断到 500 字符）。
    """
    n = min(max(n, 1), 10)
    conn = get_conn()
    try:
        game = conn.execute(
            "SELECT appid, name FROM games WHERE appid = ?", (appid,)
        ).fetchone()
        if game is None:
            return fail(404, f"游戏 {appid} 不存在")
        result: dict[str, Any] = {}
        for label, up in (("positive", 1), ("negative", 0)):
            rows = conn.execute(
                """SELECT review_id, review_text FROM reviews
                   WHERE appid = ? AND voted_up = ?
                     AND LENGTH(review_text) BETWEEN 80 AND 400
                   ORDER BY review_id LIMIT ?""",
                (appid, up, n),
            ).fetchall()
            if len(rows) < n:
                rows = conn.execute(
                    """SELECT review_id, review_text FROM reviews
                       WHERE appid = ? AND voted_up = ?
                       ORDER BY LENGTH(review_text) ASC, review_id LIMIT ?""",
                    (appid, up, n),
                ).fetchall()
            result[label] = [
                {
                    "review_id": r["review_id"],
                    "text": str(r["review_text"])[:500],
                    "voted_up": bool(up),
                }
                for r in rows
            ]
        counts = conn.execute(
            """SELECT SUM(CASE WHEN voted_up = 1 THEN 1 ELSE 0 END) AS pos,
                      SUM(CASE WHEN voted_up = 0 THEN 1 ELSE 0 END) AS neg
               FROM reviews WHERE appid = ?""",
            (appid,),
        ).fetchone()
    finally:
        conn.close()
    return ok(
        {
            "appid": appid,
            "name": game["name"],
            "positive_total": int(counts["pos"] or 0),
            "negative_total": int(counts["neg"] or 0),
            "positive": result["positive"],
            "negative": result["negative"],
        }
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
