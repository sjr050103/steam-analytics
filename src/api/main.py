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
import copy
import html
import json
import logging
import math
import sqlite3
import threading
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
# 封面/截图索引（appid -> {header_image, screenshots}），由 scripts/build_game_media.py 生成；不进 steam.db
GAME_MEDIA_PATH = ROOT / "data" / "game_media.json"

logger = logging.getLogger("steam.api")


class UTF8JSONResponse(JSONResponse):
    """统一 JSON 响应类：Content-Type 带 charset=utf-8（JSON 本身按 UTF-8 编码，中文不转义）。"""

    media_type = "application/json; charset=utf-8"


app = FastAPI(
    title="Steam 游戏市场分析与智能推荐系统 API",
    description=(
        "基于 Steam 游戏市场快照数据（`data/steam.db`，games 5000 款 / reviews 50000 条抽样评论）"
        "提供的市场分析、相似/偏好推荐与好评率预测服务。\n\n"
        "- **统一返回包**：所有接口（含错误）均返回 `{code, message, data}`，`code=0` 表示成功；"
        "错误时 HTTP 状态码与 `code` 一致（404 / 405 / 422 / 500），`data` 为 `null`。\n"
        "- **错误包**：`{code: 404, message: \"...\", data: null}`，`message` 为中文说明；"
        "参数校验失败统一为 `参数错误：<中文说明>`，多字段用「；」连接。\n"
        "- **版本**：`0.3.0`。\n"
        "- 交互文档见 `/docs`，OpenAPI 描述见 `/openapi.json`。"
    ),
    version=APP_VERSION,
    default_response_class=UTF8JSONResponse,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# 参数校验错误中文字典：字段名 → 中文标签（含字段名，便于定位）；未收录字段回退原字段名
_FIELD_LABELS: dict[str, str] = {
    "appid": "游戏编号",
    "top": "返回条数 top",
    "page": "页码 page",
    "page_size": "每页条数 page_size",
    "n": "样本数 n",
    "limit": "返回条数 limit",
    "q": "搜索词 q",
    "tag": "标签 tag",
    "developer": "开发商 developer",
    "publisher": "发行商 publisher",
    "uses_ai": "是否使用 AI 的开关 uses_ai",
    "has_dlc": "是否有 DLC 的开关 has_dlc",
    "min_price": "最低价格 min_price",
    "max_price": "最高价格 max_price",
    "min_score": "最低好评率 min_score",
    "min_metacritic": "最低媒体评分 min_metacritic",
    "sort": "排序字段 sort",
    "order": "排序方向 order",
    "diversify": "多样性重排开关 diversify",
    "by": "统计维度 by",
    "price_min": "价格下限 price_min",
    "price_max": "价格上限 price_max",
    "min_positive_rate": "最低好评率 min_positive_rate",
    "free_only": "仅免费开关 free_only",
    "tags": "标签 tags",
}

# Pydantic 错误类型 → 中文原因；带 ctx 阈值的类型用 format 传入
_ERROR_REASONS: dict[str, str] = {
    "missing": "缺少必填项",
    "int_parsing": "必须是整数",
    "int_type": "必须是整数",
    "int_from_float": "必须是整数（不能带小数）",
    "float_parsing": "必须是数字",
    "float_type": "必须是数字",
    "model_attributes_type": "必须是对象（JSON 对象）",
    "dict_type": "必须是对象（JSON 对象）",
    "bool_parsing": "必须是 true 或 false",
    "bool_type": "必须是 true 或 false",
    "string_type": "必须是字符串",
    "list_type": "必须是数组",
    "greater_than_equal": "不能小于 {ge}",
    "less_than_equal": "不能大于 {le}",
    "greater_than": "必须大于 {gt}",
    "less_than": "必须小于 {lt}",
    "finite_number": "必须是有限数字（不能为 NaN 或 inf）",
    "json_invalid": "必须是合法的 JSON",
}


def _has_cjk(text: str) -> bool:
    """是否含中日韩统一表意文字（用于判断自定义校验器文案是否已是中文）。"""
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def _validation_error_reason(err: dict) -> str:
    """把单条 Pydantic 校验错误转成中文原因。

    自定义校验器（value_error）抛出的中文整句原样使用；若是英文/空文案则回退
    「取值不合法」，避免 Pydantic 内置校验器的英文消息泄漏到 422 文案里。
    """
    msg = str(err.get("msg", "取值不合法"))
    etype = str(err.get("type", ""))
    if etype == "value_error" or msg.startswith("Value error, "):
        if msg.startswith("Value error, "):
            msg = msg[len("Value error, "):]
        return msg if _has_cjk(msg) else "取值不合法"
    template = _ERROR_REASONS.get(etype)
    if template is None:
        return "取值不合法"
    ctx = err.get("ctx") or {}
    try:
        return template.format(**ctx)
    except (KeyError, IndexError, ValueError):
        return "取值不合法"


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc: RequestValidationError):
    """把 FastAPI 默认的 422 detail 统一成中文 {code, message, data} 返回包。

    每条错误拼成「中文字段标签 + 中文原因」，多条用「；」连接，整体前缀「参数错误：」。
    """
    parts = []
    for err in exc.errors():
        raw_loc = list(err.get("loc", []))
        loc = [x for x in raw_loc if x not in ("query", "path", "body")]
        field = next((str(x) for x in loc if isinstance(x, str)), None)
        reason = _validation_error_reason(err)
        is_value_error = err.get("type") == "value_error" or str(
            err.get("msg", "")
        ).startswith("Value error, ")
        if field is not None:
            label = _FIELD_LABELS.get(field, field)
            # 标签以 ASCII 字段名结尾时与原因之间留一个空格（如「返回条数 top 不能大于 100」）
            sep = " " if label and label[-1].isascii() else ""
            parts.append(f"{label}{sep}{reason}")
        elif is_value_error:
            # 自定义校验器（如 model_validator）写的整句中文，原样使用，不再加前缀
            parts.append(reason)
        elif raw_loc and raw_loc[0] == "body":
            parts.append(f"请求体{reason}")
        else:
            parts.append(reason)
    return UTF8JSONResponse(
        status_code=422,
        content={"code": 422, "message": "参数错误：" + "；".join(parts), "data": None},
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
    return UTF8JSONResponse(
        status_code=code,
        content={"code": code, "message": message, "data": None},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """兜底：未捕获异常返回统一 500 返回包，并记录日志，不把堆栈暴露给调用方。"""
    logger.exception("未处理异常 %s %s", request.method, request.url.path)
    return UTF8JSONResponse(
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
    return UTF8JSONResponse(status_code=code, content={"code": code, "message": message, "data": None})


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
    price_min: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    price_max: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    min_positive_rate: Optional[float] = Field(
        default=None, ge=0, le=1, allow_inf_nan=False
    )
    free_only: bool = False
    top: int = Field(default=20, ge=1, le=100)

    @model_validator(mode="after")
    def _check_price_range(self):
        if (
            self.price_min is not None
            and self.price_max is not None
            and self.price_min > self.price_max
        ):
            raise ValueError("价格下限 price_min 不能大于价格上限 price_max")
        if self.free_only and self.price_min is not None and self.price_min > 0:
            raise ValueError("仅免费（free_only=true）时，价格下限 price_min 必须为 0 或不传")
        if self.tags is not None and len(self.tags) > 0:
            if all(str(t).strip() == "" for t in self.tags):
                raise ValueError(
                    "标签 tags 不能全为空白字符串（不按标签筛选时请不传 tags 或传空数组）"
                )
        return self


_SQLITE_INT_MIN = -(2**63)
_SQLITE_INT_MAX = 2**63 - 1


def _appid_out_of_range(appid: int) -> bool:
    """appid 超出 SQLite INTEGER 范围时直接视为不存在，避免绑定参数抛 OverflowError。"""
    return appid < _SQLITE_INT_MIN or appid > _SQLITE_INT_MAX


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
@app.get(
    "/api/health",
    tags=["系统"],
    summary="健康检查",
    description="部署探活：返回服务状态、版本号、数据库与模型文件是否就绪、评论总数。",
)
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


_GAMES_LIST_CACHE_LOCK = threading.Lock()
_GAMES_LIST_CACHE: dict = {}
_GAMES_LIST_CACHE_MAX = 128


def _games_list_cache_key(
    q, tag, developer, publisher, uses_ai, has_dlc, min_metacritic,
    min_price, max_price, min_score, sort, order, page, page_size,
) -> tuple | None:
    """按 db 文件签名 + 全部查询参数生成列表缓存 key；db 文件不可访问时返回 None（跳过缓存）。"""
    try:
        st = DB_PATH.stat()
    except OSError:
        return None
    return (
        str(DB_PATH.resolve()), st.st_mtime_ns, st.st_size,
        q, tag, developer, publisher, uses_ai, has_dlc, min_metacritic,
        min_price, max_price, min_score, sort, order, page, page_size,
        _game_media_signature(),
    )


@app.get(
    "/api/games",
    tags=["游戏"],
    summary="游戏列表（搜索 / 筛选 / 排序 / 分页）",
    description=(
        "按游戏名搜索、按标签/开发商/发行商/价格/好评率/AI 披露/DLC/媒体评分筛选，"
        "支持排序与分页。返回 `total` 为满足筛选条件的总数，`items` 为当前页数据；"
        "`page`/`page_size` 静默收敛到合法范围，其余非法参数返回 422。"
        "每个 `items[i]` 含 `header_image`（Steam 封面 URL，缺失时为 `null`，v3.7）。"
    ),
)
def list_games(
    q: Optional[str] = None,
    tag: Optional[str] = None,
    developer: Optional[str] = None,
    publisher: Optional[str] = None,
    uses_ai: Optional[bool] = None,
    has_dlc: Optional[bool] = None,
    min_metacritic: Optional[int] = None,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    min_score: Optional[float] = None,
    sort: str = "reviews",
    order: str = "desc",
    page: int = 1,
    page_size: int = 20,
):
    """游戏列表：搜索(q 名称) / 筛选(tag、developer、publisher、uses_ai、has_dlc、价格、最低好评率、最低媒体评分) / 排序 / 分页。

    - min_score 为 0–1 小数（好评率下限）；min_metacritic 为 0–100 整数（媒体评分下限）；
    - min_price/max_price 单位美元；uses_ai / has_dlc 为布尔筛选；
    - sort ∈ reviews / positive_rate / price / release_year / ccu；order ∈ asc / desc；
    - page/page_size 自动收敛到合法范围（page≥1，page_size 1–100）。
    """
    if sort not in _GAMES_SORT_COLUMNS:
        return fail(422, "排序字段 sort 只能是 reviews / positive_rate / price / release_year / ccu")
    order = (order or "").lower()
    if order not in ("asc", "desc"):
        return fail(422, "排序方向 order 只能是 asc / desc")
    if min_price is not None and (not math.isfinite(min_price) or min_price < 0):
        return fail(422, "最低价格 min_price 必须是非负数")
    if max_price is not None and (not math.isfinite(max_price) or max_price < 0):
        return fail(422, "最高价格 max_price 必须是非负数")
    if min_price is not None and max_price is not None and min_price > max_price:
        return fail(422, "最低价格 min_price 不能大于最高价格 max_price")
    if min_score is not None and not (0 <= min_score <= 1):
        return fail(422, "最低好评率 min_score 取值范围为 0–1")
    if min_metacritic is not None and not (0 <= min_metacritic <= 100):
        return fail(422, "最低媒体评分 min_metacritic 取值范围为 0–100")
    for _label, _val in (
        ("搜索词 q", q),
        ("标签 tag", tag),
        ("开发商 developer", developer),
        ("发行商 publisher", publisher),
    ):
        if _val is not None and "\x00" in _val:
            return fail(422, f"{_label} 不能包含空字符（NUL）")

    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)
    offset = (page - 1) * page_size
    cache_key = _games_list_cache_key(
        q, tag, developer, publisher, uses_ai, has_dlc, min_metacritic,
        min_price, max_price, min_score, sort, order, page, page_size,
    )
    if cache_key is not None:
        with _GAMES_LIST_CACHE_LOCK:
            cached = _GAMES_LIST_CACHE.get(cache_key)
        if cached is not None:
            return ok(copy.deepcopy(cached))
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
    if publisher:
        where.append("g.publisher LIKE ? ESCAPE '\\'")
        kw = publisher.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params.append(f"%{kw}%")
    if uses_ai is not None:
        where.append("g.uses_ai = ?")
        params.append(1 if uses_ai else 0)
    if has_dlc is not None:
        if has_dlc:
            where.append("g.dlc_count > 0")
        else:
            where.append("COALESCE(g.dlc_count, 0) = 0")
    if min_metacritic is not None:
        where.append("g.metacritic >= ?")
        params.append(min_metacritic)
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
        if offset > _SQLITE_INT_MAX or offset >= total:
            # 超出总页数（含 page 极大导致 OFFSET 超出 SQLite INTEGER 范围）直接返回空页，
            # 不把超大整数绑定到 OFFSET，避免 OverflowError → 500
            rows = []
        else:
            rows = conn.execute(
                f"""SELECT g.appid, g.name, g.developer, g.publisher, g.positive_rate,
                           g.price, g.release_year, g.ccu, g.owners_mid, g.genres,
                           (g.positive + g.negative) AS reviews_total
                    FROM games g
                    WHERE {where_sql}
                    ORDER BY {order_sql}
                    LIMIT ? OFFSET ?""",
                params + [page_size, offset],
            ).fetchall()
    finally:
        conn.close()
    payload = {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": _with_header_image(rows_to_dicts(rows)),
    }
    if cache_key is not None:
        with _GAMES_LIST_CACHE_LOCK:
            if len(_GAMES_LIST_CACHE) >= _GAMES_LIST_CACHE_MAX:
                _GAMES_LIST_CACHE.clear()
            _GAMES_LIST_CACHE[cache_key] = copy.deepcopy(payload)
    return ok(payload)


@app.get(
    "/api/games/{appid}",
    tags=["游戏"],
    summary="游戏详情",
    description="返回指定游戏的整行字段（含 v3 新增字段）、标签列表、解析后的分类数组与评论总数，以及 v3.7 的 `header_image`（封面 URL 或 null）与 `screenshots`（截图 URL 数组，最多 3 张）；不存在返回 404。",
)
def game_detail(appid: int):
    if _appid_out_of_range(appid):
        return fail(404, f"游戏 {appid} 不存在")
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
    media_item = _game_media().get(str(appid))
    if not isinstance(media_item, dict):
        media_item = {}
    header = media_item.get("header_image")
    shots = media_item.get("screenshots")
    data["header_image"] = header if isinstance(header, str) and header else None
    data["screenshots"] = list(shots) if isinstance(shots, list) else []
    return ok(data)


# ---------------------------------------------------------------- 推荐
@app.get(
    "/api/recommend/similar/{appid}",
    tags=["推荐"],
    summary="相似游戏推荐",
    description=(
        "基于标签 TF-IDF 相似度推荐与指定游戏最相近的若干款游戏，`top` 静默收敛到 1–50。"
        "`diversify=true` 时先取更大候选池再做 MMR 多样性重排（冗余度=标签 Jaccard，λ=0.7），"
        "降低推荐列表内部题材重叠；默认关闭，关闭时与历史结果完全一致。"
        "结果按「同名同封面」（名称忽略大小写/商标符，封面忽略 `?t=` 版本参数）去重，"
        "与当前游戏同名同封面的条目不再推荐；去重后按原相似度顺序返回至多 `top` 条不重复游戏。"
        "每个 `items[i]` 含 `header_image`（v3.7）。"
    ),
)
def recommend_similar(appid: int, top: int = 10, diversify: bool = False):
    top = min(max(top, 1), 50)
    try:
        from src.recommend import similar
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"推荐模块未就绪：{exc}")
    # 先多取候选（接口上限 50，与原有 MMR 候选池口径一致），附加封面后再去重并截到 top
    result = similar.similar_games(appid, top=50, diversify=diversify)
    if result is None:
        return fail(404, f"游戏 {appid} 不存在")
    payload = _with_images_payload(result)
    media = _game_media().get(str(appid))
    own_cover = media.get("header_image") if isinstance(media, dict) else None
    payload["items"] = _dedupe_similar_items(
        payload.get("items") or [], payload.get("name"), own_cover, top
    )
    return ok(payload)


@app.post(
    "/api/recommend/preference",
    tags=["推荐"],
    summary="偏好推荐",
    description="按标签、价格区间、最低好评率、是否免费等偏好条件推荐游戏，返回带可解释分数拆解的候选列表；每个 `items[i]` 含 `header_image`（v3.7）。",
)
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
    return ok(_with_images_payload(result))


# ---------------------------------------------------------------- 市场分析
@app.get(
    "/api/analytics/overview",
    tags=["市场分析"],
    summary="市场总览",
    description="全库游戏数、标签数、平均好评率/价格/时长、免费与付费数量、年份范围及 Top 品类。",
)
def analytics_overview():
    try:
        from src.analysis import market
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"分析模块未就绪：{exc}")
    return ok(market.overview())


@app.get(
    "/api/analytics/tags",
    tags=["市场分析"],
    summary="热门标签",
    description=(
        "按游戏数降序返回热门标签及对应平均好评率，`top` 静默收敛到 1–500"
        "（全库 462 个标签，`top=500` 可一次取全）。"
    ),
)
def analytics_tags(top: int = 20):
    try:
        from src.analysis import market
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"分析模块未就绪：{exc}")
    return ok(market.top_tags(top=min(max(top, 1), 500)))


@app.get(
    "/api/analytics/price",
    tags=["市场分析"],
    summary="价格带分布",
    description="按固定 7 个价格带统计游戏数量、平均好评率与平均拥有量。",
)
def analytics_price():
    try:
        from src.analysis import market
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"分析模块未就绪：{exc}")
    return ok(market.price_bands())


@app.get(
    "/api/analytics/year",
    tags=["市场分析"],
    summary="按发行年份统计",
    description="按发行年份统计游戏数、平均好评率、平均价格与评论总数。",
)
def analytics_year():
    try:
        from src.analysis import market
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"分析模块未就绪：{exc}")
    return ok(market.by_year())


@app.get(
    "/api/analytics/genre",
    tags=["市场分析"],
    summary="按品类统计",
    description="按品类统计游戏数、平均好评率、平均价格与平均游戏时长，`top` 静默收敛到 1–50。",
)
def analytics_genre(top: int = 10):
    try:
        from src.analysis import market
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"分析模块未就绪：{exc}")
    return ok(market.by_genre(top=min(max(top, 1), 50)))


@app.get(
    "/api/analytics/positive-rate",
    tags=["市场分析"],
    summary="好评率分布",
    description="按 5 个固定好评率区间统计游戏数量。",
)
def analytics_positive_rate():
    try:
        from src.analysis import market
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"分析模块未就绪：{exc}")
    return ok(market.positive_rate_distribution())


@app.get(
    "/api/analytics/top-games",
    tags=["市场分析"],
    summary="游戏榜单",
    description="按评论总数 / 好评率 / 在线人数返回 Top N 游戏，`by` 非法返回 422，`top` 静默收敛到 1–50；每项含 `header_image`（v3.7）。",
)
def analytics_top_games(top: int = 10, by: str = "reviews"):
    if by not in ("reviews", "positive_rate", "ccu"):
        return fail(422, "统计维度 by 只能是 reviews / positive_rate / ccu")
    try:
        from src.analysis import market
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"分析模块未就绪：{exc}")
    return ok(_with_images_payload(market.top_games(top=min(max(top, 1), 50), by=by)))


@app.get(
    "/api/analytics/metacritic",
    tags=["市场分析"],
    summary="媒体评分 vs 玩家好评率",
    description="Metacritic 专业评分与 Steam 好评率的相关性分析，仅统计有媒体评分的游戏。",
)
def analytics_metacritic():
    """Metacritic 专业评分 vs Steam 玩家好评率（仅统计有媒体评分的游戏）。"""
    try:
        from src.analysis import market
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"分析模块未就绪：{exc}")
    return ok(market.metacritic_vs_positive_rate())


@app.get(
    "/api/analytics/publishers",
    tags=["市场分析"],
    summary="发行商集中度",
    description="按评论量份额统计发行商集中度：Top20 份额、CR5/CR10/CR20 与 HHI。",
)
def analytics_publishers():
    """发行商集中度（按评论量份额，Top20 + CR5/CR10/CR20 + HHI）。"""
    try:
        from src.analysis import market
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"分析模块未就绪：{exc}")
    return ok(market.publisher_concentration())


@app.get(
    "/api/analytics/ai",
    tags=["市场分析"],
    summary="AI 使用披露 / DLC 结构 / 详情覆盖度",
    description="返回三个子对象：AI 披露占比与分组好评率（ai_disclosure）、DLC 数量结构（dlc）、详情字段覆盖度（detail_coverage）。",
)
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


def _game_media() -> dict:
    """读取 game_media.json（appid -> {header_image, screenshots}）；文件缺失/损坏返回 {}。"""
    payload = _load_json_file(GAME_MEDIA_PATH)
    return payload if isinstance(payload, dict) else {}


def _game_media_signature() -> tuple | None:
    """game_media.json 的文件签名（供列表缓存 key 使用）；文件缺失返回 None。"""
    try:
        st = GAME_MEDIA_PATH.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def _with_header_image(items: list[dict]) -> list[dict]:
    """给每个带 appid 的条目附加 header_image（封面 URL 或 null）；浅拷贝条目，不改入参。"""
    media = _game_media()
    out: list[dict] = []
    for it in items:
        m = media.get(str(it.get("appid")))
        header = m.get("header_image") if isinstance(m, dict) else None
        row = dict(it)
        row["header_image"] = header if isinstance(header, str) and header else None
        out.append(row)
    return out


def _with_images_payload(payload):
    """dict 含 items 列表（或 payload 本身是列表）时浅拷贝并给条目附加 header_image；其余原样返回。"""
    if isinstance(payload, dict) and isinstance(payload.get("items"), list):
        merged = dict(payload)
        merged["items"] = _with_header_image(payload["items"])
        return merged
    if isinstance(payload, list):
        return _with_header_image(payload)
    return payload


def _normalize_title_for_dedup(name: Any) -> str:
    """相似推荐去重用的标题归一化：小写、去掉商标符、压缩空白（不改原字段）。"""
    s = str(name or "").casefold()
    for ch in "®™©":
        s = s.replace(ch, "")
    return " ".join(s.split())


def _cover_key(header_image: Any) -> str:
    """封面去重键：去掉 ?t= 版本参数后的 URL（空值返回空串）。"""
    if not isinstance(header_image, str):
        return ""
    return header_image.strip().split("?", 1)[0].split("#", 1)[0]


def _dedupe_similar_items(
    items: list[dict], own_name: Any, own_cover: Any, limit: int
) -> list[dict]:
    """相似推荐去重：同名同封面（忽略封面 URL 的版本参数）只保留相似度最高的一条；
    与当前游戏同名同封面的条目（不同包体/版本条目）不推荐；保持原顺序，最多保留 limit 条。"""
    seen = {(_normalize_title_for_dedup(own_name), _cover_key(own_cover))}
    out: list[dict] = []
    for it in items:
        key = (
            _normalize_title_for_dedup(it.get("name")),
            _cover_key(it.get("header_image")),
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
        if len(out) >= limit:
            break
    return out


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


_REVIEWS_DETAIL_CACHE_LOCK = threading.Lock()
_REVIEWS_DETAIL_CACHE: dict = {}
_REVIEWS_DETAIL_CACHE_MAX = 128
_REVIEWS_SAMPLES_CACHE_LOCK = threading.Lock()
_REVIEWS_SAMPLES_CACHE: dict = {}
_REVIEWS_SAMPLES_CACHE_MAX = 256


def _reviews_cache_key(appid: int, n: Optional[int] = None) -> tuple | None:
    """按 db 文件签名 + appid（+ 样本数 n）生成评论结果缓存 key；db 不可访问时返回 None。"""
    try:
        st = DB_PATH.stat()
    except OSError:
        return None
    base = (str(DB_PATH.resolve()), st.st_mtime_ns, st.st_size, appid)
    return base if n is None else base + (n,)


@app.get(
    "/api/analytics/reviews",
    tags=["评论"],
    summary="单款游戏评论口碑",
    description="返回指定游戏的评论正负分布、好评关键词、差评主题、VADER 一致率与评论长度分布；游戏不存在返回 404。",
)
def analytics_reviews(appid: int):
    if _appid_out_of_range(appid):
        return fail(404, f"游戏 {appid} 不存在")
    cache_key = _reviews_cache_key(appid)
    if cache_key is not None:
        with _REVIEWS_DETAIL_CACHE_LOCK:
            cached = _REVIEWS_DETAIL_CACHE.get(cache_key)
        if cached is not None:
            return ok(copy.deepcopy(cached))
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
    payload = {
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
    if cache_key is not None:
        with _REVIEWS_DETAIL_CACHE_LOCK:
            if len(_REVIEWS_DETAIL_CACHE) >= _REVIEWS_DETAIL_CACHE_MAX:
                _REVIEWS_DETAIL_CACHE.clear()
            _REVIEWS_DETAIL_CACHE[cache_key] = copy.deepcopy(payload)
    return ok(payload)


_REVIEWS_GAMES_CACHE_LOCK = threading.Lock()
_REVIEWS_GAMES_CACHE: dict = {"key": None, "rows": None}


def _reviews_games_rows() -> list[tuple]:
    """有评论游戏列表全量（最多 100 条），按 db 文件签名缓存。

    列表按 ``reviews DESC, appid ASC`` 排好序并截到 100 条，任意 ``limit``（1–100）
    直接切片即可，与逐次 SQL ``LIMIT ?`` 的结果逐项一致；db 文件更新后签名变化自动重建。
    """
    stat = DB_PATH.stat()
    key = (str(DB_PATH.resolve()), stat.st_mtime_ns, stat.st_size)
    with _REVIEWS_GAMES_CACHE_LOCK:
        if _REVIEWS_GAMES_CACHE["key"] == key and _REVIEWS_GAMES_CACHE["rows"] is not None:
            return _REVIEWS_GAMES_CACHE["rows"]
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
               LIMIT 100"""
        ).fetchall()
    finally:
        conn.close()
    cached = [
        (int(r["appid"]), r["name"], int(r["reviews"]), r["positive_rate"])
        for r in rows
    ]
    with _REVIEWS_GAMES_CACHE_LOCK:
        _REVIEWS_GAMES_CACHE["key"] = key
        _REVIEWS_GAMES_CACHE["rows"] = cached
    return cached


@app.get(
    "/api/analytics/reviews/games",
    tags=["评论"],
    summary="有评论的游戏列表",
    description="按抽样评论数降序返回有评论的游戏，`limit` 静默收敛到 1–100。",
)
def analytics_reviews_games(limit: int = 100):
    n = min(max(limit, 1), 100)
    rows = _reviews_games_rows()[:n]
    return ok(
        [
            {
                "appid": appid,
                "name": name,
                "reviews": reviews,
                "positive_rate": _round(positive_rate),
            }
            for appid, name, reviews, positive_rate in rows
        ]
    )


@app.get(
    "/api/analytics/reviews/samples",
    tags=["评论"],
    summary="代表性评论样本",
    description="返回指定游戏的好评/差评各最多 n 条代表性文本样本（优先 80–400 字符），`n` 静默收敛到 1–10。正文已做 HTML 实体解码（如 `&amp;` → `&`）。",
)
def analytics_reviews_samples(appid: int, n: int = 3):
    """代表性评论样本：好评/差评各最多 n 条（优先 80–400 字符的短评，便于页面展示）。

    - n 自动收敛到 1–10；
    - 返回 positive/negative 两个数组，每条含 review_id / text / voted_up；
    - 优先取长度 80–400 的评论；不足 n 条时按长度升序补齐（最多截断到 500 字符）。
    """
    n = min(max(n, 1), 10)
    if _appid_out_of_range(appid):
        return fail(404, f"游戏 {appid} 不存在")
    cache_key = _reviews_cache_key(appid, n)
    if cache_key is not None:
        with _REVIEWS_SAMPLES_CACHE_LOCK:
            cached = _REVIEWS_SAMPLES_CACHE.get(cache_key)
        if cached is not None:
            return ok(copy.deepcopy(cached))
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
                    "text": html.unescape(str(r["review_text"]))[:500],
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
    payload = {
        "appid": appid,
        "name": game["name"],
        "positive_total": int(counts["pos"] or 0),
        "negative_total": int(counts["neg"] or 0),
        "positive": result["positive"],
        "negative": result["negative"],
    }
    if cache_key is not None:
        with _REVIEWS_SAMPLES_CACHE_LOCK:
            if len(_REVIEWS_SAMPLES_CACHE) >= _REVIEWS_SAMPLES_CACHE_MAX:
                _REVIEWS_SAMPLES_CACHE.clear()
            _REVIEWS_SAMPLES_CACHE[cache_key] = copy.deepcopy(payload)
    return ok(payload)


# ---------------------------------------------------------------- 好评率预测
_PREDICT_CACHE_LOCK = threading.Lock()
_PREDICT_CACHE: dict = {}
_PREDICT_CACHE_MAX = 256


def _predict_cache_key(appid: int, predict_mod) -> tuple | None:
    """按 db 与两个模型文件的签名 + appid 生成预测结果缓存 key。"""
    try:
        st = DB_PATH.stat()
        parts: list[Any] = [str(DB_PATH.resolve()), st.st_mtime_ns, st.st_size]
    except OSError:
        return None
    for p in (
        predict_mod.default_model_path(),
        predict_mod.default_pre_release_model_path(),
    ):
        try:
            s = p.stat()
            parts += [str(p.resolve()), s.st_mtime_ns, s.st_size]
        except OSError:
            parts += [str(p.resolve()), None, None]
    parts.append(appid)
    return tuple(parts)


@app.get(
    "/api/predict/{appid}",
    tags=["预测"],
    summary="好评率档位预测",
    description=(
        "返回全特征模型预测的好评率档位（probability/label/feature_importance/decision_threshold）"
        "及发售前模型预测 pre_release；threshold 0.8 为正类定义（好评率≥0.8），"
        "predicted_class 按 decision_threshold 0.5 判定。"
    ),
)
def predict(appid: int):
    if _appid_out_of_range(appid):
        return fail(404, f"游戏 {appid} 不存在")
    try:
        from src.model import predict as predict_mod
    except Exception as exc:  # noqa: BLE001
        return fail(500, f"模型模块未就绪：{exc}")
    cache_key = _predict_cache_key(appid, predict_mod)
    if cache_key is not None:
        with _PREDICT_CACHE_LOCK:
            cached = _PREDICT_CACHE.get(cache_key)
        if cached is not None:
            return ok(copy.deepcopy(cached))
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
    if cache_key is not None:
        with _PREDICT_CACHE_LOCK:
            if len(_PREDICT_CACHE) >= _PREDICT_CACHE_MAX:
                _PREDICT_CACHE.clear()
            _PREDICT_CACHE[cache_key] = copy.deepcopy(result)
    return ok(result)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("src.api.main:app", host="127.0.0.1", port=8000, reload=False)
