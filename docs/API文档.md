# API 文档（v3.7）

> 适用代码：`src/api/main.py`（FastAPI，19 条路由，服务 version `0.3.0`）｜ 更新日期：2026-12-26（v3.7；2026-12-26 两处口径/行为修正见 §10）
> 数据：`data/steam.db`（games 5,000 / game_tags 95,130 / reviews 50,000 / review_summary 100）
> 图片：`data/game_media.json`（v3.7 新增，约 2.9 MB；Steam CDN 封面/截图 URL 索引，**不落库、不进 `steam.db`**，见 §1.5）
> 配套：`docs/接口契约.md`、`docs/需求底稿.md`、`README.md`
> 文中所有响应示例均为 **TestClient 实测真实响应**（仅对超长数组做截断，截断处标 `...`）。
>
> **口径注（2026-12-25）**：`threshold`（`0.8`）的正类定义为 `positive_rate ≥ 0.8`，对齐 Steam「特别好评」档（好评率 ≥ 80%），**不代表稀有**——5,000 款样本中达标 **3,614 款 / 72.3%**（正类基准率）；接口 `label` 字段仍为「高口碑 / 一般」不变、模型不重训；页面下一批把「高口碑」显示名改为「特别好评档（好评率 ≥ 0.8）」并标注基准率 72.3%。
>
> **v3.7 版本说明（2026-12-25）**：
> - ① **图片上线（只新增、不改旧字段、不改旧字段顺序）**：5 条路由的条目末尾新增 `header_image`（Steam 封面 URL，string\|null）——`GET /api/games`（`items[i]`）、`GET /api/games/{appid}`（`data` 末尾，另加 `screenshots`）、`GET /api/analytics/top-games`（`data[i]`）、`GET /api/recommend/similar/{appid}`（`items[i]`）、`POST /api/recommend/preference`（`items[i]`）；仅 `GET /api/games/{appid}` 额外返回 `screenshots`（string 数组，0–3 张，可能为 `[]`）；
> - ② **新数据文件** `data/game_media.json`（由 `scripts/build_game_media.py` 从 `data/raw/steam_dataset/games.csv` 的 `Header image` / `Screenshots` 列生成，按 appid 索引）；`data/steam.db` 未改动（不新增表/列）；
> - ③ 覆盖：games 5000 款全部有键，`header_image` 非空 4996 款，**缺 4 款**（appid `91700` / `203290` / `210770` / `461430`，返回 `null`，字段仍在、不省略）；`screenshots` 5000 款全有（每款 2–3 张，最多 3 张，共 14,998 个 URL）；缺封面但截图仍返回；
> - ④ **降级**：`game_media.json` 不存在或损坏时，`header_image` 一律 `null`、`screenshots` 为 `[]`，接口不报错（200）；`/api/games` 列表缓存 key 已加入该文件签名（mtime/size），media 更新自动失效；
> - ⑤ 图片**不落库、不做代理下载**，直接引用 Steam CDN URL；前端直接 `<img src="header_image" loading="lazy">`，4 款 `null` 需前端占位；服务 `info.version` 仍为 `0.3.0`（未变），OpenAPI 里上述 5 条路由的 `description` 各补了一句 v3.7 图片字段说明；测试 331 → **341 passed**（v3.7 新增 10 条）。
>
> **v3.6 版本说明（2026-12-25）**：
> - ① `GET /api/analytics/tags` 的 `top` 上限由 100 放开到 500，静默收敛区间变为 **1–500**（全库 462 个标签，`top=500` 返回全部 462 条；`top=100` 仍返回 100 条，默认 20 不变）；
> - ② `GET /api/predict/{appid}` 新增字段 `decision_threshold`（恒为 `0.5`，顶层与 `pre_release` 各一个），`predicted_class`/`label` 按 `probability >= decision_threshold` 判定；`threshold`（`0.8`）仍为正类定义（好评率 ≥ 0.8 记为正类），不是判档阈值；
> - ③ 422 参数校验报错文案全部中文化：`参数错误：` + 中文字段标签 + 中文原因，多条用中文分号 `；` 连接（如 `参数错误：游戏编号必须是整数`），不再出现英文 Pydantic 描述。

## 1. 概述

| 项 | 说明 |
|---|---|
| 服务地址 | `http://127.0.0.1:8000`（本地） |
| 启动命令 | `D:/anaconda3/python.exe -m uvicorn src.api.main:app --port 8000`（仓库根目录执行） |
| 交互文档 | Swagger UI `http://127.0.0.1:8000/docs`；OpenAPI JSON `/openapi.json`（v3.1 起每个接口均带中文 `tags` 与 `summary`，`info.version` 为 `0.3.0`，可在 `/docs` 按分组直接浏览调试） |
| 数据格式 | 请求/响应均为 `application/json; charset=utf-8`（中文不转义） |
| CORS | 允许任意来源 `*`、任意方法/请求头（`allow_credentials=False`），前端可直连 |
| 数据库 | SQLite `data/steam.db`，接口只读；每次请求新建连接、用完关闭 |
| 缓存 | 进程内缓存：分析接口结果按 db 文件 `mtime` 缓存，模型/JSON 文件按 `(路径, mtime, size)` 缓存，文件更新自动失效（见 §1.4） |

### 1.1 统一返回包

所有路由（含错误）统一返回：

```json
{"code": 0, "message": "ok", "data": {}}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `code` | int | `0` 成功；非 0 为错误码，与 HTTP 状态码一致（`404` / `405` / `422` / `500`） |
| `message` | str | 成功恒为 `"ok"`；失败为中文错误说明 |
| `data` | any | 成功时为业务数据；失败时恒为 `null` |

错误示例（HTTP 状态码同时为 404）：

```json
{"code": 404, "message": "游戏 999999999 不存在", "data": null}
```

**v3.0 起全局兜底异常处理器**（未匹配路由 / 方法不允许 / 未捕获异常也走统一返回包，实测）：

```json
{"code": 404, "message": "接口不存在：GET /api/nope", "data": null}
{"code": 405, "message": "方法不允许：PUT /api/health", "data": null}
{"code": 500, "message": "服务内部错误：RuntimeError", "data": null}
```

- 未匹配路由（404）：`message` 为 `接口不存在：<METHOD> <PATH>`；
- 方法不允许（405）：`message` 为 `方法不允许：<METHOD> <PATH>`；
- 未捕获异常（500）：`message` 为 `服务内部错误：<异常类名>`，**不暴露堆栈与异常详情**，服务端通过 `logger.exception` 记录日志。

### 1.2 错误码

| code / HTTP | 含义 | 触发场景 | message 示例 |
|---|---|---|---|
| `0` / 200 | 成功 | — | `ok` |
| `404` | 游戏不存在 | `appid` 不在 `games` 表（详情、相似推荐、评论口碑、评论样本、预测） | `游戏 999999999 不存在` |
| `404` | 接口不存在 | 访问未匹配的路由（全局 `StarletteHTTPException` 处理器兜底） | `接口不存在：GET /api/nope` |
| `405` | 方法不允许 | 路由存在但 HTTP 方法不对（如 `PUT /api/health`、`POST /api/games`） | `方法不允许：PUT /api/health` |
| `422` | 参数错误 | 路径/查询参数类型不对（如 `appid=abc`、`top=abc`、`diversify=abc`）；请求体字段校验失败（`top` 不在 1–100、`min_positive_rate` 不在 0–1、`price_min/price_max < 0`、`price_min > price_max`、缺少请求体）；`top-games` 的 `by` 非法；`games` 的 `sort`/`order` 非法、`min_price/max_price` 为负数或非有限值（`inf`）、`q/tag/developer/publisher` 含 NUL 字符、`min_price > max_price`、`min_score` 不在 0–1、`min_metacritic` 不在 0–100；偏好推荐 `tags` 非空数组但全部为空白字符串、价格/好评率为 `inf`/`NaN` | `参数错误：游戏编号必须是整数`；`参数错误：返回条数 top 必须是整数`；`参数错误：返回条数 top 不能大于 100`；`参数错误：价格下限 price_min 不能大于价格上限 price_max`；`参数错误：仅免费（free_only=true）时，价格下限 price_min 必须为 0 或不传`；`参数错误：最低好评率 min_positive_rate 不能大于 1.0`；`参数错误：请求体必须是合法的 JSON`；`排序字段 sort 只能是 reviews / positive_rate / price / release_year / ccu`；`统计维度 by 只能是 reviews / positive_rate / ccu` |
| `500` | 模块未就绪 | 动态 import `src.recommend` / `src.analysis` / `src.model` 失败 | `推荐模块未就绪：<异常>`、`分析模块未就绪：<异常>`、`模型模块未就绪：<异常>` |
| `500` | 模型未训练 | `data/processed/model_positive_rate.joblib` 不存在（`FileNotFoundError`） | `模型未训练：<异常>` |
| `500` | 服务内部错误（兜底） | 任意未捕获异常（全局 `Exception` 处理器兜底，仅返回异常类名，服务端记日志） | `服务内部错误：RuntimeError` |

**422 说明**：FastAPI 默认的 `{"detail": [...]}` 已由全局 `RequestValidationError` 处理器改写为统一返回包，HTTP 仍为 422、包仍为 `{code, message, data: null}`；`message` 为 `参数错误：` + 若干「中文字段标签 + 中文原因」（多个错误用中文分号 `；` 连接，如 `参数错误：返回条数 top 不能大于 100；最低好评率 min_positive_rate 不能大于 1.0`），字段标签如 `appid` → 游戏编号、`top` → 返回条数 top、`price_min` → 价格下限 price_min、`min_positive_rate` → 最低好评率 min_positive_rate、`free_only` → 仅免费开关 free_only；请求体不是合法 JSON 时为 `参数错误：请求体必须是合法的 JSON`；v3.6 起文案全部中文化，不再出现英文描述。业务侧手动校验的 422 直接返回 `fail(422, "<中文说明>")`（不带 `参数错误：` 前缀，如 `排序字段 sort 只能是 …`）。实测：

```json
{"code": 422, "message": "参数错误：游戏编号必须是整数", "data": null}
{"code": 422, "message": "参数错误：返回条数 top 不能大于 100", "data": null}
{"code": 422, "message": "参数错误：仅免费（free_only=true）时，价格下限 price_min 必须为 0 或不传", "data": null}
{"code": 422, "message": "最低价格 min_price 不能大于最高价格 max_price", "data": null}
```

**405 / 500 兜底说明**：`StarletteHTTPException` 处理器负责 404/405 等框架级错误，`Exception` 处理器负责未捕获异常（返回 500 并记录日志）；原有的 `fail(404/422/500)` 业务错误保持不变。

**500 说明**：除业务/兜底错误外，部署/依赖异常时也会出现（缺模块、模型文件被删），正常部署不会触发；`data/processed/`（含两个模型 `.joblib`）已随 Git 入库，`git pull` 后即存在；若手工删除模型文件，需先跑 `python -m src.model.train` 重新生成，否则 `/api/predict/{appid}` 返回 500。

**越界参数的处理**：除 `POST /api/recommend/preference` 的 `top`（Pydantic 校验，越界报 422）外，其余列表型 `top` / `page` / `page_size` / `limit` / `n` 均为**静默截断到合法区间**，不报错：

| 参数 | 合法区间 | 越界行为 |
|---|---|---|
| `GET /api/games` 的 `page` | ≥ 1 | `<1` 取 1；超过总页数（含 `page` 极大导致 `OFFSET` 超出 SQLite INTEGER 范围）返回 200、`items=[]`、`total` 正确（v3.5 修复，此前极大 `page` 会 500） |
| `GET /api/games` 的 `page_size` | 1–100 | 截断到 1 或 100 |
| `GET /api/recommend/similar/{appid}` 的 `top` | 1–50 | 截断 |
| `GET /api/analytics/tags` 的 `top` | 1–500 | 截断；全库 462 个标签，`top=500` 可一次取全（返回全部 462 条；`top=0`/`top=-3` 收敛为 1 条，默认 20） |
| `GET /api/analytics/genre` 的 `top` | 1–50 | 截断 |
| `GET /api/analytics/top-games` 的 `top` | 1–50 | 截断 |
| `GET /api/analytics/reviews/games` 的 `limit` | 1–100 | 截断 |
| `GET /api/analytics/reviews/samples` 的 `n` | 1–10 | 截断 |
| `POST /api/recommend/preference` 的 `top` | 1–100 | **422** |

### 1.3 数值与口径约定

- 比率（`positive_rate`、`avg_positive_rate`、`score`、`probability`、`sentiment_score` 等）为 **0–1 小数**，`round(x, 4)`；金额（`price`、`avg_price`）为**美元**，`round(x, 2)`；空值统一 `null`（不会是 `NaN`）。
- `reviews_total = positive + negative`（Steam 全量评论数，不是抽样评论数）。
- 总体好评率口径为 `games.positive_rate`（全量）；`reviews` 表的 50,000 条只是 100 款游戏的抽样评论（每款 500 条），**不要用抽样好评率代表总体**。
- `owners_mid` 为**拥有量区间中值（SteamSpy 估算拥有者数）**，不是销量；`owners_min/owners_max` 为估算区间上下界。
- `genres` 为逗号分隔字符串；`categories` 原始字符串保留兼容，详情接口新增 `categories_list` 数组（解析后的分类列表）。
- 游戏数据为 **2026-12-20 快照**，前端/报告需注明日期。
- 图片（v3.7）：`header_image` / `screenshots` 是 Steam CDN 直链（上游 `games.csv` 的 `Header image` / `Screenshots` 列原样），**不落库、不进 `steam.db`**，也不做代理下载/转存；缺失时 `header_image=null`、`screenshots=[]`。详见 §1.5。

### 1.4 性能与缓存

所有缓存均为**进程内缓存**（多 worker 部署时各进程独立），随对应文件更新自动失效（按 `mtime_ns + size` 校验），无需手动清理：

| 对象 | 缓存方式 | 说明 / 实测 |
|---|---|---|
| 市场分析接口（`/api/analytics/*` 除 reviews 系列） | `src/analysis/market.py` 模块级结果缓存，key 含 db 路径 + `mtime_ns` + 文件大小；命中时深拷贝返回 | 热命中 < 1ms；`top_tags` 冷启动约 87ms（优化前约 410ms，改为内存聚合） |
| `GET /api/games`（列表） | 列表结果按 db 文件签名 + 全部查询参数 + **`game_media.json` 文件签名（`mtime_ns` + size，v3.7）**进程内缓存（`_GAMES_LIST_CACHE`，最多 128 项，超限整表清空后重填；空页也缓存）；命中时深拷贝返回 | warm p50 2.42 ms（cold 21.95 ms；v3.5 前无缓存时 18.36 ms）；media 文件更新后旧缓存自动失效（不会返回过期 `header_image`） |
| `GET /api/predict/{appid}` | 模型 bundle 与开发商历史口碑上下文缓存；推理结果再按 db + 两个模型文件签名 + appid 缓存（`_PREDICT_CACHE`，最多 256 项；404 不缓存），命中时深拷贝返回 | warm p50 3.37 ms（cold 1287 ms 为首次加载两个 joblib 模型并推理；同日波动 3.4–4.3 ms） |
| `POST /api/recommend/preference` | 全库快照（games 行 + 标签倒排）按 db 文件签名缓存 + 内存过滤 + 两阶段打分 | warm p50 13.42–28.19 ms（同日不同时刻波动，本次 15.06 ms；优化前 85.65 ms），cold 177–441 ms 建快照 |
| `GET /api/analytics/reviews/games` | 最多 100 条聚合结果按 db 文件签名缓存、按 `limit` 切片 | warm p50 1.39–2.90 ms（本次 1.57 ms；优化前 32.81 ms），cold 约 33–82 ms 首次聚合 |
| `GET /api/analytics/reviews` | 单款评论口碑结果按 db 文件签名 + appid 进程内缓存（`_REVIEWS_DETAIL_CACHE`，最多 128 项；404 不缓存），命中深拷贝返回；`review_topics.json`、`vader_validation.json` 另按 `(路径, mtime_ns, size)` 做 `lru_cache` | warm p50 2.00 ms（cold 7.57 ms；加缓存前另一次运行 7.17 ms） |
| `GET /api/analytics/reviews/samples` | 代表性样本结果按 db 文件签名 + appid + 收敛后 n 进程内缓存（`_REVIEWS_SAMPLES_CACHE`，最多 256 项；404 不缓存），命中深拷贝返回 | warm p50 1.43 ms（cold 4.48 ms；加缓存前另一次运行 6.53 ms） |
| 相似推荐 | 标签 TF-IDF 矩阵模块级缓存 | warm p50 约 3–4 ms（首次构建 cold 约 0.3–0.7 s） |
| `data/game_media.json`（v3.7） | 按 `(路径, mtime_ns, size)` 做 `lru_cache`（与 `review_topics.json` / `vader_validation.json` 同一套 `_load_json_cached`）；文件缺失/损坏时返回 `{}`（降级：`header_image` 全 `null`、`screenshots` 全 `[]`，不报错） | 约 2.9 MB、5000 个键，进程内只解析一次；文件更新（mtime/size 变）自动重新加载；`/api/games` 列表缓存 key 另含其签名 |

**其他调用约定**（v3.5 复核补充）：
- 同名 query 参数重复时（如 `?page=2&page=1`）取**最后一个值**（Starlette 默认行为），调用方不应重复传参；
- `order` 大小写不敏感（`ASC` 按 `asc` 处理）；`page`/`page_size`/`n`/`top`（similar、genre、top-games）/`limit` 越界静默收敛（其中 `/api/analytics/tags` 的 `top` 收敛区间为 1–500），偏好推荐 `top` 越界返回 422；
- `POST /api/recommend/preference` 请求体中未声明的多余字段被忽略（Pydantic 默认 `extra=ignore`），请求体未设大小上限（部署时建议在网关层限制）；
- `HEAD` 未为 GET 路由注册，返回 405 统一错误包；尾斜杠（如 `/api/health/`）由框架返回 307 重定向；
- 422 校验失败 `message` 为 `参数错误：` + 中文字段标签 + 中文原因，其中 `<原因>` 为中文描述（如 `参数错误：游戏编号必须是整数`、`参数错误：返回条数 top 必须是整数`），多条错误用中文分号 `；` 连接；v3.6 起不再出现英文 Pydantic 描述。

### 1.5 图片字段与 `data/game_media.json`（v3.7）

`header_image` / `screenshots` **不来自 `steam.db`**（不新增表/列），而来自新数据文件 `data/game_media.json`（约 2.9 MB，按 appid 索引，由 `scripts/build_game_media.py` 生成）。结构示例（实测）：

```json
{
  "730": {
    "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/730/header.jpg?t=1749053861",
    "screenshots": [
      "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/730/ss_796601d9d67faf53486eeb26d0724347cea67ddc.1920x1080.jpg?t=1749053861",
      "... 共 3 张，最多 3 张"
    ]
  },
  "91700": {"header_image": null, "screenshots": ["... 共 3 张（缺封面但截图仍返回）"]}
}
```

| 项 | 说明 |
|---|---|
| 文件 | `data/game_media.json`（约 2.9 MB，随仓库入库；**不进 `steam.db`**，`data/steam.db` 未改动） |
| 结构 | `{"<appid>": {"header_image": "<url>" \| null, "screenshots": ["<url>", ...]}}`，键为字符串形式的 appid，与 `games` 表 5000 个 appid 一一对应（每款只有这两个键） |
| 数据源 | `data/raw/steam_dataset/games.csv` 的 `Header image` / `Screenshots` 两列，Steam CDN URL **原样**（不重写、不下载、不转存、不做代理） |
| 覆盖 | `header_image` 非空 **4996 / 5000**；缺封面 **4 款**：appid `91700`、`203290`、`210770`、`461430`（返回 `null`，字段仍在、不省略）；`screenshots` **5000 款全有**（每款 2–3 张，最多 3 张，共 **14,998** 个 URL）；缺封面的 4 款截图仍正常返回 |
| 封面文件名两种 | `header.jpg`（4833 款）与 `header_alt_assets_<N>.jpg`（163 款，多位于 `.../apps/<appid>/<hash>/` 目录下）；截图 URL 也有 `ss_<hash>.1920x1080.jpg` 与 `<序号>.1920x1080.jpg` 两种形态 |
| 同系列复用（上游原样） | **62 款**游戏的资源 URL 指向同系列其它 appid 目录（header 与 screenshots 同一套，如 appid `100` 的 header 为 `.../apps/80/header.jpg`、appid `659` 指向 `.../apps/620/`）；这是上游快照原样，未做修正，前端按返回 URL 直接展示即可 |
| 接口字段 | 5 条路由的条目末尾新增 `header_image`（string\|null）；`GET /api/games/{appid}` 末尾另有 `screenshots`（string[]，0–3 张，可能为 `[]`）；旧字段与旧字段顺序均不变 |
| 降级 | 文件不存在 / 解析失败 / 不是对象 → 视为 `{}`：`header_image` 一律 `null`、`screenshots` 为 `[]`，接口仍返回 200、不报错 |
| 重建命令 | `D:/anaconda3/python.exe scripts/build_game_media.py`（可选 `--max-shots`（默认 3）、`--raw`、`--db`、`--out`）；只收录 `--db` 指定 `steam.db` 的 `games` 表中实际存在的 appid |
| 前端约定 | 直接 `<img src="header_image" loading="lazy">`，不做服务端代理；4 款 `null` 需前端占位图，图片加载失败也需兜底 |

## 2. 路由总览

| # | 方法 | 路径 | 用途 | 主要参数 |
|---|---|---|---|---|
| 1 | GET | `/api/health` | 健康检查 | — |
| 2 | GET | `/api/games` | 游戏列表（搜索/筛选/排序/分页） | `q, tag, developer, publisher, uses_ai, has_dlc, min_metacritic, min_price, max_price, min_score, sort, order, page, page_size` |
| 3 | GET | `/api/games/{appid}` | 游戏详情 + 标签 + 分类数组 | 路径 `appid` |
| 4 | GET | `/api/recommend/similar/{appid}` | 相似推荐（可选多样性重排） | 路径 `appid`，`top=10`，`diversify=false` |
| 5 | POST | `/api/recommend/preference` | 偏好推荐 | JSON 请求体 |
| 6 | GET | `/api/analytics/overview` | 市场总览 | — |
| 7 | GET | `/api/analytics/tags` | 热门标签 | `top=20`（1–500） |
| 8 | GET | `/api/analytics/price` | 价格带分布 | — |
| 9 | GET | `/api/analytics/year` | 按发行年份统计 | — |
| 10 | GET | `/api/analytics/genre` | 按品类统计 | `top=10` |
| 11 | GET | `/api/analytics/positive-rate` | 好评率分布 | — |
| 12 | GET | `/api/analytics/top-games` | 榜单 | `top=10, by=reviews` |
| 13 | GET | `/api/analytics/reviews` | 单款游戏评论口碑（含好评关键词/主题/VADER 一致率） | `appid`（必填） |
| 14 | GET | `/api/analytics/reviews/games` | 有评论的游戏列表 | `limit=100`（1–100） |
| 15 | GET | `/api/analytics/ai` | **v3.0 新增**：AI 使用披露洞察 + DLC 结构 + 详情字段覆盖度 | — |
| 16 | GET | `/api/analytics/reviews/samples` | **v3.0 新增**：代表性好评/差评样本 | `appid`（必填），`n=3`（1–10） |
| 17 | GET | `/api/predict/{appid}` | 好评率档位预测（含发售前模型 `pre_release`） | 路径 `appid` |
| 18 | GET | `/api/analytics/metacritic` | Metacritic 媒体评分 vs Steam 好评率 | — |
| 19 | GET | `/api/analytics/publishers` | 发行商集中度（CR5/CR10/CR20、HHI） | — |

页面映射：总览页 → 6/7/8/11；详情页 → 3/4/16；偏好页 → 5（筛选选项可用 7、10）；口碑与预测页 → 13/14/16/17；市场洞察/报告页 → 15/18/19（AI 洞察 → 15；媒体评分与发行商 → 18/19）。

**v3.7 图片字段**（路由数量不变，仍 19 条）：路由 **2 / 3 / 4 / 5 / 12** 的条目末尾新增 `header_image`（Steam 封面 URL，缺失为 `null`），路由 **3**（`GET /api/games/{appid}`）末尾另新增 `screenshots`（string[]，0–3 张）；均为**只新增**，旧字段与顺序不变。图片直接引用 Steam CDN URL，不落库、不走服务端代理，来源见 §1.5。

---

## 3. 基础

### 3.1 `GET /api/health` 健康检查

无参数。返回服务状态、版本号、数据库与模型文件是否就绪、评论总数。

请求：`GET /api/health`

```json
{
  "code": 0, "message": "ok",
  "data": {
    "status": "up", "version": "0.3.0",
    "db_exists": true, "model_exists": true, "pre_release_model_exists": true,
    "reviews": 50000
  }
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `status` | str | `db_exists` 且全特征模型存在时为 `"up"`；数据库文件缺失/不可读或全特征模型缺失时为 `"degraded"`（仅发售前模型缺失不影响 `status`，只反映在 `pre_release_model_exists`） |
| `version` | str | 服务版本号，当前 `"0.3.0"` |
| `db_exists` | bool | `data/steam.db` 是否存在且可查询 `reviews` 表（查询失败视为 `false`） |
| `model_exists` | bool | 全特征模型 `data/processed/model_positive_rate.joblib` 是否存在 |
| `pre_release_model_exists` | bool | 发售前模型 `data/processed/model_pre_release.joblib` 是否存在 |
| `reviews` | int | `reviews` 表评论总数（当前 50,000）；数据库不可用时为 `0` |

---

## 4. 游戏列表与详情

### 4.1 `GET /api/games` 游戏列表

| 参数 | 位置 | 类型 | 默认 | 说明 |
|---|---|---|---|---|
| `q` | query | str | — | 按游戏名模糊搜索（`LIKE %q%`，不区分大小写；`%`、`_`、`\` 已转义为字面量） |
| `tag` | query | str | — | 精确匹配 `game_tags.tag`（**区分大小写**，须用库中真实标签，如 `Rogue-like`、`Action Roguelike`；库中没有精确的 `Roguelike`，传了会返回 0 条） |
| `developer` | query | str | — | **v3.0 新增**：按开发商模糊匹配（`LIKE %developer%`，不区分大小写；`%`、`_`、`\` 已转义为字面量） |
| `publisher` | query | str | — | **v3.1 新增**：按发行商模糊匹配（`LIKE %publisher%`，不区分大小写；`%`、`_`、`\` 已转义为字面量；空字符串按不筛选处理） |
| `uses_ai` | query | bool | — | **v3.1 新增**：是否披露使用 AI，`true` → `uses_ai=1`（当前 109 款），`false` → `uses_ai=0`（当前 4891 款） |
| `has_dlc` | query | bool | — | **v3.1 新增**：是否有 DLC，`true` → `dlc_count>0`（当前 2907 款），`false` → `COALESCE(dlc_count,0)=0`（当前 2093 款） |
| `min_metacritic` | query | int | — | **v3.1 新增**：Metacritic 媒体评分下限（含），0–100 整数，如 `85`（当前 376 款）；越界 → 422 |
| `min_price` | query | float | — | 价格下限（含），美元；`<0` 或非有限值（`inf`/`NaN`）→ 422（v3.5 起 `inf` 也 422） |
| `max_price` | query | float | — | 价格上限（含），美元；`<0` 或非有限值（`inf`/`NaN`）→ 422（v3.5 起 `inf` 也 422） |
| `min_score` | query | float | — | 好评率下限（含），0–1 小数，如 `0.9`；超出 0–1 → 422 |
| `sort` | query | str | `reviews` | **v3.0 新增**：排序字段，`reviews`（评论总数）/ `positive_rate`（好评率）/ `price`（价格）/ `release_year`（发行年份）/ `ccu`（在线人数）；其它值 → 422 |
| `order` | query | str | `desc` | **v3.0 新增**：排序方向，`asc` / `desc`（不区分大小写）；其它值 → 422 |
| `page` | query | int | `1` | 页码，`<1` 按 1 处理；超出总页数（含极大值）返回空 `items`（200），不报 500（v3.5） |
| `page_size` | query | int | `20` | 每页条数，截断到 1–100 |

排序：按 `sort` 指定列（`reviews` 对应 `reviews_total`）按 `order` 排序，同值按 `appid` 升序；默认 `sort=reviews&order=desc`。`q/tag/developer/publisher/uses_ai/has_dlc/价格/好评率/媒体评分` 之间为 AND 关系（全部走参数化查询）。参数校验（422）：`sort`/`order` 非法、`min_price/max_price` 为负数或非有限值（`inf`/`NaN`）、`min_price>max_price`、`min_score` 不在 0–1、`min_metacritic` 不在 0–100、`q/tag/developer/publisher` 含 NUL 字符（v3.5）；`page/page_size` 仍静默收敛（极大 `page` 返回 200 空页）。

请求：`GET /api/games?page_size=2`

```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "total": 5000,
    "page": 1,
    "page_size": 2,
    "items": [
      {"appid": 730, "name": "Counter-Strike 2", "developer": "Valve", "publisher": "Valve",
       "positive_rate": 0.8669, "price": 0.0, "release_year": 2012, "ccu": 1013936,
       "owners_mid": 150000000, "genres": "Action,Free To Play", "reviews_total": 8815087,
       "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/730/header.jpg?t=1749053861"},
      {"appid": 570, "name": "Dota 2", "developer": "Valve", "publisher": "Valve",
       "positive_rate": 0.8033, "price": 0.0, "release_year": 2013, "ccu": 1088741,
       "owners_mid": 350000000, "genres": "Action,Strategy,Free To Play", "reviews_total": 2844911,
       "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/570/header.jpg?t=1796325005"}
    ]
  }
}
```

请求：`GET /api/games?q=hades&page_size=1`

```json
{
  "code": 0, "message": "ok",
  "data": {"total": 3, "page": 1, "page_size": 1, "items": [
    {"appid": 1145360, "name": "Hades", "developer": "Supergiant Games", "publisher": "Supergiant Games",
     "positive_rate": 0.9824, "price": 7.49, "release_year": 2020, "ccu": 2253,
     "owners_mid": 7500000, "genres": "Action,Indie,RPG", "reviews_total": 279741,
     "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/1145360/header.jpg?t=1758127023"}
  ]}
}
```

无结果示例（`GET /api/games?tag=Roguelike&min_score=0.9&max_price=20&page_size=2`，库中无精确 `Roguelike` 标签）：

```json
{"code": 0, "message": "ok", "data": {"total": 0, "page": 1, "page_size": 2, "items": []}}
```

**v3.0 新增参数示例**——按开发商筛选 `GET /api/games?developer=Valve&page_size=2`：

```json
{
  "code": 0, "message": "ok",
  "data": {"total": 33, "page": 1, "page_size": 2, "items": [
    {"appid": 730, "name": "Counter-Strike 2", "developer": "Valve", "publisher": "Valve",
     "positive_rate": 0.8669, "price": 0.0, "release_year": 2012, "ccu": 1013936,
     "owners_mid": 150000000, "genres": "Action,Free To Play", "reviews_total": 8815087,
       "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/730/header.jpg?t=1749053861"},
    {"appid": 570, "name": "Dota 2", "developer": "Valve", "publisher": "Valve",
     "positive_rate": 0.8033, "price": 0.0, "release_year": 2013, "ccu": 1088741,
     "owners_mid": 350000000, "genres": "Action,Strategy,Free To Play", "reviews_total": 2844911,
       "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/570/header.jpg?t=1796325005"}
  ]}
}
```

**v3.1 新增参数示例**——按发行商筛选 `GET /api/games?publisher=Valve&page_size=2`（当前共 35 款）：

```json
{
  "code": 0, "message": "ok",
  "data": {"total": 35, "page": 1, "page_size": 2, "items": [
    {"appid": 730, "name": "Counter-Strike 2", "developer": "Valve", "publisher": "Valve",
     "positive_rate": 0.8669, "price": 0.0, "release_year": 2012, "ccu": 1013936,
     "owners_mid": 150000000, "genres": "Action,Free To Play", "reviews_total": 8815087,
       "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/730/header.jpg?t=1749053861"},
    {"appid": 570, "name": "Dota 2", "developer": "Valve", "publisher": "Valve",
     "positive_rate": 0.8033, "price": 0.0, "release_year": 2013, "ccu": 1088741,
     "owners_mid": 350000000, "genres": "Action,Strategy,Free To Play", "reviews_total": 2844911,
       "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/570/header.jpg?t=1796325005"}
  ]}
}
```

组合筛选 `GET /api/games?uses_ai=true&sort=positive_rate&page_size=2`（AI 披露共 109 款，按好评率降序）：

```json
{
  "code": 0, "message": "ok",
  "data": {"total": 109, "page": 1, "page_size": 2, "items": [
    {"appid": 667970, "name": "VTOL VR", "developer": "Boundless Dynamics, LLC", "publisher": "Boundless Dynamics, LLC",
     "positive_rate": 0.9809, "price": 19.49, "release_year": 2017, "ccu": 222,
     "owners_mid": 750000, "genres": "Action,Indie,Simulation", "reviews_total": 19368,
     "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/667970/header.jpg?t=1732654698"},
    {"appid": 1040200, "name": "Crime Scene Cleaner", "developer": "President Studio", "publisher": "President Studio,PlayWay S.A.",
     "positive_rate": 0.9795, "price": 19.99, "release_year": 2024, "ccu": 596,
     "owners_mid": 750000, "genres": "Action,Simulation", "reviews_total": 22018,
     "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/1040200/header.jpg?t=1765055591"}
  ]}
}
```

媒体评分筛选 `GET /api/games?min_metacritic=85&sort=positive_rate&page_size=2`（当前共 376 款）：

```json
{
  "code": 0, "message": "ok",
  "data": {"total": 376, "page": 1, "page_size": 2, "items": [
    {"appid": 620, "name": "Portal 2", "developer": "Valve", "publisher": "Valve",
     "positive_rate": 0.9869, "price": 1.99, "release_year": 2011, "ccu": 1959,
     "owners_mid": 7500000, "genres": "Action,Adventure", "reviews_total": 433510,
     "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/620/header.jpg?t=1745363004"},
    {"appid": 659, "name": "Portal 2", "developer": "Valve", "publisher": "Valve",
     "positive_rate": 0.9868, "price": 1.99, "release_year": 2011, "ccu": 0,
     "owners_mid": 10000, "genres": "Action,Adventure", "reviews_total": 155440,
     "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/620/header.jpg?t=1745363004"}
  ]}
}
```

其余新筛选计数（实测）：`uses_ai=false` 共 4891 款、`has_dlc=true` 共 2907 款、`has_dlc=false` 共 2093 款；`publisher=%` 已转义为字面量 `%`（返回 0 条，不会退化为全表）；`publisher=` 空字符串按不筛选处理（total=5000）。

按价格升序 `GET /api/games?sort=price&order=asc&page_size=2`（同价按 `appid` 升序）：

```json
{
  "code": 0, "message": "ok",
  "data": {"total": 5000, "page": 1, "page_size": 2, "items": [
    {"appid": 320, "name": "Half-Life 2: Deathmatch", "developer": "Valve", "publisher": "Valve",
     "positive_rate": 0.9067, "price": 0.0, "release_year": 2004, "ccu": 152,
     "owners_mid": 15000000, "genres": "Action", "reviews_total": 14296,
     "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/320/header.jpg?t=1749481506"},
    {"appid": 340, "name": "Half-Life 2: Lost Coast", "developer": "Valve", "publisher": "Valve",
     "positive_rate": 0.8925, "price": 0.0, "release_year": 2005, "ccu": 0,
     "owners_mid": 35000000, "genres": "Action", "reviews_total": 13686,
     "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/340/header.jpg?t=1745368547"}
  ]}
}
```

`items[]` 字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `appid` | int | Steam AppID |
| `name` | str | 游戏名 |
| `developer` / `publisher` | str | 开发商 / 发行商 |
| `positive_rate` | float\|null | 全量好评率（0–1） |
| `price` | float | 现价（美元，0 为免费） |
| `release_year` | int\|null | 发行年份 |
| `ccu` | int | 当前在线人数（2026-12-20 快照） |
| `owners_mid` | int\|null | 拥有量区间中值（SteamSpy 估算拥有者数） |
| `genres` | str | 逗号分隔品类 |
| `reviews_total` | int | `positive + negative` |
| `header_image` | str\|null | **v3.7 新增**：Steam 封面 URL（CDN 直链，来自 `data/game_media.json`，见 §1.5）；缺失时为 `null`（当前 4 款：`91700` / `203290` / `210770` / `461430`）；位于 `reviews_total` 之后，字段恒在、不省略 |

错误：`page/page_size` 非整数 → 422（统一返回包）；参数校验失败实测（v3.6 中文化；`games` 查询参数校验为业务侧手动校验，不带 `参数错误：` 前缀）：

```json
{"code": 422, "message": "排序字段 sort 只能是 reviews / positive_rate / price / release_year / ccu", "data": null}
{"code": 422, "message": "排序方向 order 只能是 asc / desc", "data": null}
{"code": 422, "message": "最低价格 min_price 必须是非负数", "data": null}
{"code": 422, "message": "最高价格 max_price 必须是非负数", "data": null}
{"code": 422, "message": "最低价格 min_price 不能大于最高价格 max_price", "data": null}
{"code": 422, "message": "最低好评率 min_score 取值范围为 0–1", "data": null}
{"code": 422, "message": "最低媒体评分 min_metacritic 取值范围为 0–100", "data": null}
```

### 4.2 `GET /api/games/{appid}` 游戏详情

| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| `appid` | path | int | 是 | 非整数 → 422 |

返回 `games` 表整行（全部 31 列：v2.0 起含 8 个新增列，v3.0 起新增 `about_the_game`、`website`、`dlc_count`、`uses_ai`、`ai_disclosure` 5 列）+ `tags`（按 `tag_count` 降序、`tag` 升序，当前 `tag_count` 全为 1 即字母序）+ `categories_list`（**v3.0 新增**：把原始 `categories` 字符串解析成数组，原 `categories` 字符串保留兼容）+ `reviews_total` + `header_image`（**v3.7 新增**：Steam 封面 URL 或 `null`）+ `screenshots`（**v3.7 新增**：截图 URL 数组，0–3 张，可能为 `[]`）；后两者位于 `reviews_total` 之后，来自 `data/game_media.json`（见 §1.5），**不来自 `steam.db`**。

请求：`GET /api/games/730`

```json
{
  "code": 0, "message": "ok",
  "data": {
    "appid": 730, "name": "Counter-Strike 2", "developer": "Valve", "publisher": "Valve",
    "positive": 7642084, "negative": 1173003, "positive_rate": 0.8669,
    "owners_min": 100000000, "owners_max": 200000000, "owners_mid": 150000000,
    "price": 0.0, "initial_price": 0.0, "discount": 0,
    "average_forever": 33906, "median_forever": 6237, "ccu": 1013936,
    "genres": "Action,Free To Play", "release_year": 2012,
    "metacritic": 0, "achievements": 1, "windows": 1, "mac": 0, "linux": 1,
    "categories": "Multi-player,Cross-Platform Multiplayer,Steam Trading Cards,Steam Workshop,In-App Purchases,Adjustable Text Size,Camera Comfort,Color Alternatives,Custom Volume Controls,Playable without Timed Input,Stereo Sound,Surround Sound,Valve Anti-Cheat enabled,Stats,Remote Play on Phone,Remote Play on Tablet,Remote Play on TV,Steam Timeline",
    "languages_count": 29, "required_age": 0,
    "about_the_game": "For over two decades, Counter-Strike has offered an elite competitive experience, one shaped by millions of players from across the globe. And now the next chap...",
    "website": "http://counter-strike.net/", "dlc_count": 1, "uses_ai": 0, "ai_disclosure": "",
    "tags": ["Action", "Co-op", "Competitive", "Difficult", "FPS", "Fast-Paced", "First-Person",
             "Military", "Moddable", "Multiplayer", "Online Co-Op", "PvP", "Realistic", "Shooter",
             "Strategy", "Tactical", "Team-Based", "Trading", "War", "e-sports"],
    "categories_list": ["Multi-player", "Cross-Platform Multiplayer", "Steam Trading Cards", "Steam Workshop",
                        "In-App Purchases", "Adjustable Text Size", "Camera Comfort", "Color Alternatives",
                        "Custom Volume Controls", "Playable without Timed Input", "Stereo Sound", "Surround Sound",
                        "Valve Anti-Cheat enabled", "Stats", "Remote Play on Phone", "Remote Play on Tablet",
                        "Remote Play on TV", "Steam Timeline"],
    "reviews_total": 8815087,
    "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/730/header.jpg?t=1749053861",
    "screenshots": [
      "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/730/ss_796601d9d67faf53486eeb26d0724347cea67ddc.1920x1080.jpg?t=1749053861",
      "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/730/ss_d830cfd0550fbb64d80e803e93c929c3abb02056.1920x1080.jpg?t=1749053861",
      "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/730/ss_13bb35638c0267759276f511ee97064773b37a51.1920x1080.jpg?t=1749053861"
    ]
  }
}
```

> 注：`about_the_game` 实际长 878 字符，示例截断到 160 字符（`...` 为截断标记）；`categories_list` 与 `categories` 按逗号拆分后完全一致。

缺封面示例 `GET /api/games/91700`（该款上游无 `Header image`：`header_image` 为 `null`，字段仍在；`screenshots` 仍有 3 张，仅列 v3.7 相关字段与 `reviews_total`）：

```json
{
  "code": 0, "message": "ok",
  "data": {
    "appid": 91700, "name": "E.Y.E: Divine Cybermancy",
    "reviews_total": 6320,
    "header_image": null,
    "screenshots": [
      "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/91700/ss_31347280519f49c45e0ed6a418d7ee16a27b8f77.1920x1080.jpg?t=1773335506",
      "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/91700/ss_439df7a752468dba9f2b97772abb78069cf4a4a9.1920x1080.jpg?t=1773335506",
      "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/91700/ss_a816120f9b87bd5f128cc0c06947be143234229a.1920x1080.jpg?t=1773335506"
    ]
  }
}
```

> 注：缺封面的 4 款为 `91700`、`203290`、`210770`、`461430`（`header_image=null`），其 `screenshots` 仍正常返回；前端需为 `null` 准备占位图。上例 `name` / `reviews_total` 为该款实测值。

披露使用 AI 的示例 `GET /api/games/578080`（PUBG: BATTLEGROUNDS，仅列 v3 / v3.7 相关字段）：

```json
{
  "code": 0, "message": "ok",
  "data": {
    "appid": 578080, "name": "PUBG: BATTLEGROUNDS",
    "about_the_game": "LAND     Drop into an ever-growing and changing selection of maps ...",
    "website": "https://www.pubg.com", "dlc_count": 0, "uses_ai": 1,
    "ai_disclosure": "Our team uses AI tools to help develop some in-game content.",
    "categories_list": ["Multi-player", "PvP", "Online PvP"],
    "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/578080/841ea38bc58cabb70aef65365cf50bc2d79329d9/header.jpg?t=1796284799"
  }
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `positive` / `negative` | int | 全量好评 / 差评数 |
| `positive_rate` | float\|null | `positive/(positive+negative)`，无评论为 `null` |
| `owners_min` / `owners_max` / `owners_mid` | int | 拥有量估算区间与中值（SteamSpy 估算拥有者数） |
| `price` / `initial_price` | float | 现价 / 原价（美元） |
| `discount` | int | 折扣百分比（0–100） |
| `average_forever` / `median_forever` | int | 平均 / 中位游玩时长（分钟） |
| `metacritic` | int | Metacritic 媒体均分（0–100）；**`0` 表示无媒体评分**（`GET /api/analytics/metacritic` 仅统计 `metacritic > 0`） |
| `achievements` | int | 成就数量（**整数原值，不是 0/1 布尔标记**）：取原始数据集 `games.csv` 的 `Achievements` 列原样入库，取值 0–5000、均值 51.6；`0` 表示无成就或原始数据未记录（929 款）；730 的 `1` 为原始数据集原值（非标记位） |
| `windows` / `mac` / `linux` | int | 平台支持标记（`1` 支持 / `0` 不支持） |
| `categories` | str | 原始逗号分隔的 Steam 分类/功能字符串（保留兼容） |
| `categories_list` | list[str] | **v3.0 新增**：解析后的分类数组（由 `categories` 解析，空值为 `[]`） |
| `languages_count` | int | 支持语言数 |
| `required_age` | int | 年龄分级要求（整数原值）：`0` 表示未设年龄限制（4359 / 5000 款）；非 0 为所需年龄，常见 `17`（511 款）、`13`（61 款）、`18`（38 款）；原始数据集个别异常值（如 Beholder=1）按原样保留，不做二次修正 |
| `about_the_game` | str | **v3.0 新增**：商店页游戏简介（长文本，可能为空串）；当前覆盖 4973 / 5000 款（99.46%） |
| `website` | str | **v3.0 新增**：官网链接（可能为空串）；当前覆盖 3956 / 5000 款（79.12%） |
| `dlc_count` | int | **v3.0 新增**：DLC 数量（0 表示无 DLC） |
| `uses_ai` | int | **v3.0 新增**：是否披露使用 AI（`1` 是 / `0` 否）；当前 `uses_ai=1` 共 109 款 |
| `ai_disclosure` | str | **v3.0 新增**：AI 使用披露原文（未披露为空串 `""`）；当前非空 109 款，与 `uses_ai=1` 一一对应 |
| `tags` | list[str] | 游戏标签（最多 20 个） |
| `reviews_total` | int | `positive + negative` |
| `header_image` | str\|null | **v3.7 新增**：Steam 封面 URL（CDN 直链，来自 `data/game_media.json`，见 §1.5）；缺失为 `null`（当前 4 款：`91700` / `203290` / `210770` / `461430`）；位于 `reviews_total` 之后，字段恒在、不省略 |
| `screenshots` | list[str] | **v3.7 新增**：Steam 商店截图 URL 数组，0–3 张（每款最多 3 张；当前 5000 款均有 2–3 张、共 14,998 个 URL），无则 `[]`；位于 `header_image` 之后；缺封面不影响截图返回 |

错误：`appid` 不存在 → 404 `{"code": 404, "message": "游戏 999999999 不存在", "data": null}`；`appid` 非整数 → 422。

---

## 5. 推荐

### 5.1 `GET /api/recommend/similar/{appid}` 相似推荐

| 参数 | 位置 | 类型 | 默认 | 说明 |
|---|---|---|---|---|
| `appid` | path | int | — | 目标游戏，不存在 → 404 |
| `top` | query | int | `10` | 返回条数，截断到 1–50；非整数 → 422 |
| `diversify` | query | bool | `false` | **v3.2 新增**：`true` 时启用 MMR 多样性重排（先取候选池 `min(50, max(top*5, 50))` 款，再按 `0.7*相关性 − 0.3*最大标签 Jaccard` 贪心选 `top` 款）；非法布尔值 → 422 |

算法：`game_tags` 的标签做 TF-IDF，游戏间余弦相似度为 `score`；排除自身；按 `score` 降序、`reviews_total` 降序、`appid` 升序。单次调用 < 1 秒（矩阵模块级缓存；`diversify=true` 实测额外约 4ms）。

**同名同封面去重（2026-12-26）**：API 层在返回前对候选条目按「同名同封面」去重——名称忽略大小写与商标符，封面取 `data/game_media.json` 的 `header_image` 并忽略 `?t=` 版本参数后比较；与当前游戏同名同封面的条目（版本/DLC 条目）不再推荐，其余条目按原相似度顺序最多返回 `top` 条；`diversify=true` 同样生效。字段与返回结构不变。

**多样性重排（v3.2，可选）**：`diversify=true` 时用 MMR（`src/recommend/diversity.py`）对候选池重排，冗余度 = 候选间标签集合 Jaccard，λ=0.7（离线评估达标值，见 `docs/推荐评估.md` §9）。全量 5000 款离线评估：Top10 列表内类型两两 Jaccard 均值 0.5124 → 0.4534（−11.51%），平均覆盖类型数 6.2052 → 6.8942，hit@10 0.9856 → 0.9910，genre_jaccard 0.5483 → 0.5223（相关性有小幅真实代价）；**逐游戏效果不保证**（例如 Terraria 105600 的 Top10 类型两两 Jaccard 0.6165 → 0.6469 反而略升，因其邻居本就集中在同一类型；标签数 ≤8 的冷启动游戏 genre_jaccard 降 0.0385，建议该场景不用）。默认关闭，关闭时结果与历史版本完全一致。

请求：`GET /api/recommend/similar/730?top=2`

```json
{
  "code": 0, "message": "ok",
  "data": {
    "appid": 730, "name": "Counter-Strike 2",
    "diversify": false, "lambda": null,
    "items": [
      {"appid": 240, "name": "Counter-Strike: Source", "score": 0.777,
       "common_tags": ["Action", "Competitive", "Difficult"],
       "shared_tags": ["Action", "Competitive", "Difficult", "FPS", "First-Person"],
       "reason": "共同标签：Action、Competitive、Difficult、FPS、First-Person",
       "positive_rate": 0.9626, "price": 1.99, "release_year": 2004, "genres": "Action",
       "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/240/header.jpg?t=1745368575"},
      {"appid": 359550, "name": "Tom Clancy's Rainbow Six® Siege X", "score": 0.7329,
       "common_tags": ["Action", "Co-op", "Competitive"],
       "shared_tags": ["Action", "Co-op", "Competitive", "Difficult", "FPS"],
       "reason": "共同标签：Action、Co-op、Competitive、Difficult、FPS",
       "positive_rate": 0.8386, "price": 0.0, "release_year": 2015, "genres": "Action,Free To Play",
       "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/359550/04ce6157b86ce2f2b5436437c21fdf5b4c348270/header_alt_assets_17.jpg?t=1766176190"}
    ]
  }
}
```

`diversify=true` 时返回 `"diversify": true, "lambda": 0.7`；items 顺序为 MMR 选择顺序（`score` 不再保证降序），`score` 仍为原始余弦相似度。例：`GET /api/recommend/similar/730?top=10&diversify=true` 与默认 Top10 前 5 个相同，后 5 个由 `677620/107410/33930/291480/636480` 换为 `677620/107410/801550/915320/2479810/753650` 中的多样性组合（实测列表：240、359550、222880、677620、107410、801550、671610、915320、2479810、753650）。

| 字段 | 类型 | 说明 |
|---|---|---|
| `appid` / `name` | int / str | 目标游戏 |
| `diversify` / `lambda` | bool / float\|null | **v3.2 新增**：是否启用多样性重排；未启用时 `lambda` 为 `null`，启用时为 `0.7` |
| `items[].appid` / `name` | int / str | 候选游戏 |
| `items[].score` | float | 余弦相似度（0–1，round 4），降序 |
| `items[].common_tags` | list[str] | 共同标签，最多 3 个（按候选游戏 `tag_count` 降序、`tag` 升序，**v2.0 起保留**） |
| `items[].shared_tags` | list[str] | **v2.0 新增**：全部共同标签按标签名升序取最多 5 个（与 `common_tags` 排序规则不同） |
| `items[].reason` | str | **v2.0 变更**：有共同标签时为 `共同标签：A、B、C`（取 `shared_tags`，顿号分隔）；无共同标签时为 `标签相似度较低` |
| `items[].positive_rate` / `price` / `release_year` / `genres` | float\|null / float / int\|null / str | 候选游戏摘要 |
| `items[].header_image` | str\|null | **v3.7 新增**：候选游戏 Steam 封面 URL（CDN 直链，来自 `data/game_media.json`，见 §1.5）；缺失为 `null`；位于条目末尾，旧字段与顺序不变。上例 359550 为 `header_alt_assets_17.jpg` 形态（163 款之一） |

错误：不存在 → 404 `游戏 999999999 不存在`；`top=abc`、`diversify=abc` → 422（v3.6 文案中文化，如 `参数错误：返回条数 top 必须是整数`、`参数错误：多样性重排开关 diversify 必须是 true 或 false`）；模块 import 失败 → 500 `推荐模块未就绪：…`。

### 5.2 `POST /api/recommend/preference` 偏好推荐

请求体（JSON，必填；字段全部可省略，省略即不加该条件，空对象 `{}` 合法，返回全量候选 Top20）：

| 字段 | 类型 | 默认 | 约束 | 说明 |
|---|---|---|---|---|
| `tags` | list[str]\|null | `null` | — | 标签列表，**命中任意一个**即通过（OR）；空/缺省不过滤。须用库中真实标签（如 `Rogue-like`、`Action Roguelike`、`Indie`） |
| `price_min` | float\|null | `null` | ≥ 0 | 价格下限（闭区间，美元） |
| `price_max` | float\|null | `null` | ≥ 0 | 价格上限（闭区间） |
| `min_positive_rate` | float\|null | `null` | 0–1 | 最低好评率（全量口径）；给定后排除 `positive_rate IS NULL` |
| `free_only` | bool | `false` | — | `true` 时仅免费游戏（`price == 0`） |
| `top` | int | `20` | 1–100 | 返回条数，越界 → 422 |

> 参数冲突/边界校验：
> - v3.4：`free_only=true` 且 `price_min>0` 时返回 422 `参数错误：仅免费（free_only=true）时，价格下限 price_min 必须为 0 或不传`（此前会静默返回 0 条，v3.6 文案中文化）；`free_only=true` 配 `price_min=0` 或不传则正常。
> - v3.5：`price_min`/`price_max`/`min_positive_rate` 为 `inf`/`NaN`（如 JSON `1e400`）返回 422；`tags` 为非空数组但全部是空白字符串（如 `[""]`、`["", "  "]`）返回 422 `标签 tags 不能全为空白字符串（不按标签筛选时请不传 tags 或传空数组）`；`tags=[]` 仍表示不过滤，混合有效标签时忽略空串。

打分：`score = 0.5 × (命中标签数 / 传入标签数) + 0.3 × positive_rate + 0.2 × log10(owners_mid+1)/log10(max_owners_mid+1)`；`tags` 为空时标签项为 0。排序：`score` 降序、`reviews_total` 降序、`appid` 升序。`total_candidates` 为通过硬过滤的候选总数（截断前）。v2.0 起每个 item 返回 `score_breakdown`，三项为**加权后贡献**，满足 `tag_match + positive_rate + owners ≈ score`（各项先 round 4 再加和，允许 ±0.0001 误差）。

性能（v3.4 实现优化，接口与返回完全不变）：全库快照（games 全行 + 标签倒排）按 db 文件签名 `(路径, mtime_ns, size)` 进程内缓存，db 更新自动失效；过滤/打分在内存完成并分两阶段（先排序键、后只为 Top 构造返回 dict 与文案）。实测 warm p50 13.42–28.19 ms / p95 16.10–41.08 ms（同日不同时刻测得，本次 15.06 / 16.00 ms；绝对值随机器负载波动；优化前 85.65 / 110.58 ms，56 组参数输出与优化前逐字节一致），首次请求 cold 约 177–441 ms 用于建快照（进程生命周期内一次）。

请求：`POST /api/recommend/preference`

```json
{"tags": ["Roguelike", "Indie"], "price_max": 30, "min_positive_rate": 0.8, "top": 2}
```

```json
{
  "code": 0, "message": "ok",
  "data": {
    "total_candidates": 1786,
    "items": [
      {"appid": 413150, "name": "Stardew Valley", "score": 0.7219,
       "score_breakdown": {"tag_match": 0.25, "positive_rate": 0.2953, "owners": 0.1766},
       "matched_tags": ["Indie"],
       "reason": "匹配标签：Indie；好评率 98.4%；约 3500 万玩家拥有",
       "positive_rate": 0.9844, "price": 8.99, "release_year": 2016,
       "genres": "Indie,RPG,Simulation", "owners_mid": 35000000,
       "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/413150/header.jpg?t=1754692865"},
      {"appid": 431960, "name": "Wallpaper Engine", "score": 0.7207,
       "score_breakdown": {"tag_match": 0.25, "positive_rate": 0.2941, "owners": 0.1766},
       "matched_tags": ["Indie"],
       "reason": "匹配标签：Indie；好评率 98.0%；约 3500 万玩家拥有",
       "positive_rate": 0.9804, "price": 3.99, "release_year": 2018,
       "genres": "Casual,Indie,Animation & Modeling,Design & Illustration,Photo Editing,Utilities",
       "owners_mid": 35000000,
       "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/431960/header.jpg?t=1739211362"}
    ]
  }
}
```

> 注：示例中传入的 `Roguelike` 在库中无精确匹配，故 `matched_tags` 只命中 `Indie`（`tag_ratio = 1/2`，`tag_match = 0.5 × 0.5 = 0.25`）。前端标签选项请从 `GET /api/analytics/tags` 取真实标签。

无标签命中的示例（`{"top": 1}`）：

```json
{
  "code": 0, "message": "ok",
  "data": {"total_candidates": 5000, "items": [
    {"appid": 550, "name": "Left 4 Dead 2", "score": 0.477,
     "score_breakdown": {"tag_match": 0.0, "positive_rate": 0.2926, "owners": 0.1843},
     "matched_tags": [], "reason": "好评率 97.5%；约 7500 万玩家拥有",
     "positive_rate": 0.9754, "price": 1.99, "release_year": 2009, "genres": "Action",
     "owners_mid": 75000000,
     "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/550/header.jpg?t=1745368562"}
  ]}
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `total_candidates` | int | 通过硬过滤的候选数（截断前） |
| `items[].score` | float | 0–1 打分，降序 |
| `items[].score_breakdown` | `{"tag_match": float, "positive_rate": float, "owners": float}` | **v2.0 新增**：三项加权贡献（`0.5×tag_ratio` / `0.3×positive_rate` / `0.2×owners_norm`），和 ≈ `score` |
| `items[].matched_tags` | list[str] | 命中的标签（空数组表示无标签命中） |
| `items[].reason` | str | 中文理由：`匹配标签：A / B；好评率 98.0%；约 3500 万玩家拥有`（无命中标签时省略第一段）。**v3.0 文案修正**：`owners_mid` 是拥有量不是销量。**2026-12-26 批次3 起**：好评率固定 1 位小数（`0.9844 → 98.4%`）；拥有量 `>= 1 亿` 用“约 X 亿玩家拥有”（如 `约 1.5 亿玩家拥有`），`>= 1 万` 用 `约 X 万玩家拥有`（去尾零，如 `约 7500 万玩家拥有`），`< 10000` 为 `约 500 玩家拥有`；`null` 分别为 `好评率暂无` / `拥有量未知` |
| `items[].owners_mid` | int\|null | 拥有量区间中值（SteamSpy 估算拥有者数） |
| `items[].header_image` | str\|null | **v3.7 新增**：候选游戏 Steam 封面 URL（CDN 直链，来自 `data/game_media.json`，见 §1.5）；缺失为 `null`；位于条目末尾，旧字段与顺序不变 |

> 注：当前库中 5000 款游戏的 `owners_mid` 均非空且 ≥ 10000，故实测只出现 `约 X 万玩家拥有`；`约 500 玩家拥有` 与 `拥有量未知` 为代码支持的边界文案。

错误（v3.6 文案中文化，逐字实测）：

```json
{"code": 422, "message": "参数错误：返回条数 top 不能大于 100", "data": null}
{"code": 422, "message": "参数错误：返回条数 top 不能小于 1", "data": null}
{"code": 422, "message": "参数错误：价格下限 price_min 不能大于价格上限 price_max", "data": null}
{"code": 422, "message": "参数错误：仅免费（free_only=true）时，价格下限 price_min 必须为 0 或不传", "data": null}
{"code": 422, "message": "参数错误：最低好评率 min_positive_rate 不能大于 1.0", "data": null}
{"code": 422, "message": "参数错误：请求体必须是合法的 JSON", "data": null}
```

`top=101` → 422 `参数错误：返回条数 top 不能大于 100`；`top=0` → 422 `参数错误：返回条数 top 不能小于 1`；`min_positive_rate=1.5` → 422 `参数错误：最低好评率 min_positive_rate 不能大于 1.0`；`price_min=30, price_max=10` → 422 `参数错误：价格下限 price_min 不能大于价格上限 price_max`（**v3.0 新增 422**）；`free_only=true, price_min=5` → 422 `参数错误：仅免费（free_only=true）时，价格下限 price_min 必须为 0 或不传`；请求体非 JSON → 422 `参数错误：请求体必须是合法的 JSON`；`price_min=-1` → 422；请求体缺失 → 422；模块未就绪 → 500。

---

## 6. 市场分析

### 6.1 `GET /api/analytics/overview` 市场总览

无参数。

```json
{
  "code": 0, "message": "ok",
  "data": {
    "total_games": 5000, "total_tags": 462,
    "avg_positive_rate": 0.8429, "avg_price": 8.69, "avg_playtime_minutes": 1481.83,
    "free_games": 725, "paid_games": 4275,
    "year_min": 1997, "year_max": 2026,
    "top_genres": [
      {"genre": "Indie", "games": 2670}, {"genre": "Action", "games": 2605},
      {"genre": "Adventure", "games": 2193}, {"genre": "RPG", "games": 1347},
      {"genre": "Simulation", "games": 1270}, {"genre": "Strategy", "games": 1147},
      {"genre": "Casual", "games": 1042}, {"genre": "Free To Play", "games": 533},
      {"genre": "Massively Multiplayer", "games": 289}, {"genre": "Early Access", "games": 279}
    ]
  }
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `total_games` / `total_tags` | int | 游戏数 / 不同标签数 |
| `avg_positive_rate` | float | 平均好评率（0–1） |
| `avg_price` | float | 平均价格（美元） |
| `avg_playtime_minutes` | float | 平均 `average_forever`（分钟） |
| `free_games` / `paid_games` | int | 免费 / 付费游戏数（`price == 0` 为免费） |
| `year_min` / `year_max` | int | 发行年份范围 |
| `top_genres` | list | 前 10 品类：`{"genre": str, "games": int}`，按游戏数降序 |

### 6.2 `GET /api/analytics/tags` 热门标签

| 参数 | 位置 | 类型 | 默认 | 说明 |
|---|---|---|---|---|
| `top` | query | int | `20` | 返回条数，静默收敛到 1–500（全库共 462 个标签，`top=500` 返回全部 462 条、可一次取全）；非整数 → 422 `参数错误：返回条数 top 必须是整数` |

排序：`games` 降序、`tag` 升序。`tag_count` 全为 1，因此以“覆盖游戏数”衡量热度。

> v3.6：`top` 上限由 100 放开到 500（静默收敛区间 **1–500**）。实测：`top=500` 返回 462 条（全量）；`top=100` 仍返回 100 条；`top=0`、`top=-3` 收敛为 1 条；默认 `top=20` 不变。OpenAPI 描述为「按游戏数降序返回热门标签及对应平均好评率，`top` 静默收敛到 1–500（全库 462 个标签，`top=500` 可一次取全）。」

请求：`GET /api/analytics/tags?top=3`

```json
{
  "code": 0, "message": "ok",
  "data": [
    {"tag": "Singleplayer", "games": 4071, "avg_positive_rate": 0.8472},
    {"tag": "Action", "games": 2977, "avg_positive_rate": 0.8309},
    {"tag": "Adventure", "games": 2781, "avg_positive_rate": 0.8448}
  ]
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `tag` | str | 标签名 |
| `games` | int | 覆盖游戏数 |
| `avg_positive_rate` | float\|null | 该标签下游戏平均好评率 |

> 前端筛选/偏好页的标签候选请用本接口的真实标签；与 Roguelike 相关的真实标签为 `Rogue-like`(365)、`Rogue-lite`(318)、`Action Roguelike`(197)、`Roguelike Deckbuilder`(45)、`Traditional Roguelike`(11)、`Roguevania`(9)。

### 6.3 `GET /api/analytics/price` 价格带分布

无参数。固定 7 档、顺序固定，0 款也保留（此时 `avg_positive_rate`、`avg_owners_mid` 为 `null`）。

```json
{
  "code": 0, "message": "ok",
  "data": [
    {"band": "免费", "games": 725, "avg_positive_rate": 0.8002, "avg_owners_mid": 3882124.14},
    {"band": "$0-4.99", "games": 1838, "avg_positive_rate": 0.8525, "avg_owners_mid": 1136468.99},
    {"band": "$5-9.99", "games": 1063, "avg_positive_rate": 0.8583, "avg_owners_mid": 1149802.45},
    {"band": "$10-19.99", "games": 931, "avg_positive_rate": 0.8544, "avg_owners_mid": 1081063.37},
    {"band": "$20-39.99", "games": 370, "avg_positive_rate": 0.8264, "avg_owners_mid": 2122472.97},
    {"band": "$40-99.99", "games": 73, "avg_positive_rate": 0.7385, "avg_owners_mid": 4164246.58},
    {"band": "$100+", "games": 0, "avg_positive_rate": null, "avg_owners_mid": null}
  ]
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `band` | str | 价格档：`免费`、`$0-4.99`、`$5-9.99`、`$10-19.99`、`$20-39.99`、`$40-99.99`、`$100+` |
| `games` | int | 游戏数 |
| `avg_positive_rate` | float\|null | 平均好评率 |
| `avg_owners_mid` | float\|null | 平均拥有量中值（SteamSpy 估算拥有者数） |

### 6.4 `GET /api/analytics/year` 按发行年份

无参数。`year` 升序，`release_year IS NULL` 的游戏排除。当前覆盖 1997–2026。

```json
{
  "code": 0, "message": "ok",
  "data": [
    {"year": 1997, "games": 1, "avg_positive_rate": 0.9093, "avg_price": 0.0, "total_reviews": 11023},
    {"year": 1998, "games": 1, "avg_positive_rate": 0.9654, "avg_price": 1.99, "total_reviews": 148221},
    {"year": 1999, "games": 2, "avg_positive_rate": 0.9115, "avg_price": 1.24, "total_reviews": 34299},
    {"year": 2000, "games": 2, "avg_positive_rate": 0.8981, "avg_price": 3.49, "total_reviews": 254810}
  ]
}
```

（实际返回 1997–2026 共 30 项，此处仅列前 4 项。）

| 字段 | 类型 | 说明 |
|---|---|---|
| `year` | int | 发行年份 |
| `games` | int | 该年游戏数 |
| `avg_positive_rate` | float\|null | 平均好评率 |
| `avg_price` | float | 平均价格 |
| `total_reviews` | int | 该年游戏评论总数（`positive + negative` 之和） |

### 6.5 `GET /api/analytics/genre` 按品类统计

| 参数 | 位置 | 类型 | 默认 | 说明 |
|---|---|---|---|---|
| `top` | query | int | `10` | 返回品类数，截断到 1–50 |

`genres` 按逗号拆分（去空格），一个游戏可计入多个品类；按 `games` 降序、`genre` 升序。

请求：`GET /api/analytics/genre?top=3`

```json
{
  "code": 0, "message": "ok",
  "data": [
    {"genre": "Indie", "games": 2670, "avg_positive_rate": 0.8675, "avg_price": 7.06, "avg_playtime_minutes": 1055.27},
    {"genre": "Action", "games": 2605, "avg_positive_rate": 0.8292, "avg_price": 8.94, "avg_playtime_minutes": 1293.85},
    {"genre": "Adventure", "games": 2193, "avg_positive_rate": 0.8478, "avg_price": 8.54, "avg_playtime_minutes": 1235.01}
  ]
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `genre` | str | 品类名 |
| `games` | int | 游戏数 |
| `avg_positive_rate` | float\|null | 平均好评率 |
| `avg_price` | float | 平均价格 |
| `avg_playtime_minutes` | float | 平均游玩时长（分钟） |

### 6.6 `GET /api/analytics/positive-rate` 好评率分布

无参数。固定 5 档（左闭右开，最后一档含 100%），`positive_rate IS NULL` 的游戏排除。

```json
{
  "code": 0, "message": "ok",
  "data": [
    {"bucket": "0-20%", "games": 5},
    {"bucket": "20-40%", "games": 30},
    {"bucket": "40-60%", "games": 207},
    {"bucket": "60-80%", "games": 1144},
    {"bucket": "80-100%", "games": 3614}
  ]
}
```

### 6.7 `GET /api/analytics/top-games` 榜单

| 参数 | 位置 | 类型 | 默认 | 说明 |
|---|---|---|---|---|
| `top` | query | int | `10` | 返回条数，截断到 1–50 |
| `by` | query | str | `reviews` | 排序维度：`reviews`（评论总数降序）、`positive_rate`（好评率降序，同分按评论数降序）、`ccu`（在线人数降序）；其它值 → 422 |

请求：`GET /api/analytics/top-games?top=2`

```json
{
  "code": 0, "message": "ok",
  "data": [
    {"appid": 730, "name": "Counter-Strike 2", "positive_rate": 0.8669, "price": 0.0,
     "release_year": 2012, "ccu": 1013936, "reviews_total": 8815087, "owners_mid": 150000000,
     "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/730/header.jpg?t=1749053861"},
    {"appid": 570, "name": "Dota 2", "positive_rate": 0.8033, "price": 0.0,
     "release_year": 2013, "ccu": 1088741, "reviews_total": 2844911, "owners_mid": 350000000,
     "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/570/header.jpg?t=1796325005"}
  ]
}
```

请求：`GET /api/analytics/top-games?top=2&by=positive_rate`

```json
{
  "code": 0, "message": "ok",
  "data": [
    {"appid": 2179170, "name": "A Tower Full of Cats", "positive_rate": 0.9949, "price": 3.59,
     "release_year": 2024, "ccu": 2, "reviews_total": 1969, "owners_mid": 35000,
     "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/2179170/header.jpg?t=1764106676"},
    {"appid": 2795000, "name": "The WereCleaner", "positive_rate": 0.9944, "price": 0.0,
     "release_year": 2024, "ccu": 33, "reviews_total": 10119, "owners_mid": 350000,
     "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/2795000/header.jpg?t=1743640867"}
  ]
}
```

请求：`GET /api/analytics/top-games?top=2&by=ccu`

```json
{
  "code": 0, "message": "ok",
  "data": [
    {"appid": 570, "name": "Dota 2", "positive_rate": 0.8033, "price": 0.0,
     "release_year": 2013, "ccu": 1088741, "reviews_total": 2844911, "owners_mid": 350000000,
     "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/570/header.jpg?t=1796325005"},
    {"appid": 730, "name": "Counter-Strike 2", "positive_rate": 0.8669, "price": 0.0,
     "release_year": 2012, "ccu": 1013936, "reviews_total": 8815087, "owners_mid": 150000000,
     "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/730/header.jpg?t=1749053861"}
  ]
}
```

`data[]` 字段：`appid`、`name`、`positive_rate`、`price`、`release_year`、`ccu`、`reviews_total`、`owners_mid`，**v3.7 起末尾新增 `header_image`**（Steam 封面 URL，缺失为 `null`，来自 `data/game_media.json`，见 §1.5）；`by` 取 `reviews` / `positive_rate` / `ccu` 时字段集合相同（三种 `by` 的示例均已带 `header_image`）。

错误：`GET /api/analytics/top-games?by=bad` →（v3.6 文案中文化）

```json
{"code": 422, "message": "统计维度 by 只能是 reviews / positive_rate / ccu", "data": null}
```

### 6.8 `GET /api/analytics/metacritic` 媒体评分 vs 玩家好评率

无参数。**v2.0 新增**。仅统计 `games.metacritic > 0` 且 `positive_rate IS NOT NULL` 的游戏（当前 `n = 1930`，覆盖率 38.6%）。相关性基于 `metacritic/100` 与 `positive_rate` 计算（不依赖 scipy，Spearman 为 rank 后的 Pearson）；`diff_pp = (positive_rate - metacritic/100) × 100`（单位：百分点）。

```json
{
  "code": 0, "message": "ok",
  "data": {
    "n": 1930, "coverage_rate": 0.386,
    "pearson": 0.5209, "spearman": 0.4926,
    "mean_abs_diff_pp": 10.4109, "median_abs_diff_pp": 9.56,
    "buckets": [
      {"metacritic_band": "<60", "n": 64, "avg_positive_rate": 0.6655},
      {"metacritic_band": "60-69", "n": 217, "avg_positive_rate": 0.7832},
      {"metacritic_band": "70-79", "n": 756, "avg_positive_rate": 0.8375},
      {"metacritic_band": "80-89", "n": 790, "avg_positive_rate": 0.8945},
      {"metacritic_band": "90+", "n": 103, "avg_positive_rate": 0.9268}
    ],
    "top_divergences": [
      {"appid": 47700, "name": "Command & Conquer™ 4 Tiberian Twilight", "metacritic": 64, "positive_rate": 0.1667, "diff_pp": -47.33},
      {"appid": 375950, "name": "Viridi", "metacritic": 46, "positive_rate": 0.9199, "diff_pp": 45.99},
      {"appid": 388090, "name": "Five Nights at Freddy's 4", "metacritic": 51, "positive_rate": 0.9334, "diff_pp": 42.34},
      "... 其余 7 条省略（按 |diff_pp| 降序取前 10）"
    ]
  }
}
```

| 字段 | 类型 | 来源 | 说明 |
|---|---|---|---|
| `n` | int | `games.metacritic`、`games.positive_rate` | 同时有媒体评分与好评率的游戏数 |
| `coverage_rate` | float | `games.metacritic` | `n / 游戏总数`（round 4） |
| `pearson` / `spearman` | float\|null | `games.metacritic`、`games.positive_rate` | Pearson / Spearman 相关系数；样本不足或方差为 0 时为 `null` |
| `mean_abs_diff_pp` / `median_abs_diff_pp` | float\|null | 同上 | `|diff_pp|` 的均值 / 中位数（百分点，round 4） |
| `buckets` | list[5] | `games.metacritic`、`games.positive_rate` | 固定 5 档：`<60`、`60-69`、`70-79`、`80-89`、`90+`，空档保留 `n=0`、`avg_positive_rate=null`；`avg_positive_rate` 为该档玩家好评率均值（round 4） |
| `top_divergences` | list[10] | `games.appid` / `name` / `metacritic` / `positive_rate` | 媒体与玩家分歧最大的前 10 款：按 `|diff_pp|` 降序、`appid` 升序；`diff_pp` 为正表示玩家评分高于媒体 |

错误：无（仅模块 import 失败时 500 `分析模块未就绪：…`）。

### 6.9 `GET /api/analytics/publishers` 发行商集中度

无参数。**v2.0 新增**。过滤 `publisher` 为 NULL / 空串 / 纯空白的行；按 `publisher` 原字符串分组（含逗号的多发行商视为同一发行商，不拆分）；`reviews = SUM(positive + negative)`、`games = COUNT(*)`、`share = reviews / total_reviews`；`top_publishers` 按 `reviews` 降序取前 20（同值按 `publisher` 升序）；`hhi = SUM(share²) × 10000`（round 1）。

```json
{
  "code": 0, "message": "ok",
  "data": {
    "total_publishers": 2369, "total_reviews": 137764372,
    "top_publishers": [
      {"publisher": "Valve", "games": 35, "reviews": 17187983, "share": 0.1248},
      {"publisher": "Ubisoft", "games": 93, "reviews": 5480346, "share": 0.0398},
      {"publisher": "Electronic Arts", "games": 84, "reviews": 4619988, "share": 0.0335},
      {"publisher": "Rockstar Games", "games": 16, "reviews": 3408621, "share": 0.0247},
      {"publisher": "Bethesda Softworks", "games": 55, "reviews": 3059524, "share": 0.0222},
      "... 其余 15 条省略（共 20 条）"
    ],
    "cr5": 0.245, "cr10": 0.3233, "cr20": 0.4179, "hhi": 228.2
  }
}
```

| 字段 | 类型 | 来源 | 说明 |
|---|---|---|---|
| `total_publishers` | int | `games.publisher` | 有效发行商数 |
| `total_reviews` | int | `games.positive`、`games.negative` | 有效发行商下所有游戏的评论总量 |
| `top_publishers` | list[20] | `games.publisher` / `positive` / `negative` | `{"publisher": str, "games": int, "reviews": int, "share": float}`，`share` 为评论量份额（0–1，round 4） |
| `cr5` / `cr10` / `cr20` | float | 同上 | 前 5 / 10 / 20 发行商的评论量份额之和（0–1，round 4） |
| `hhi` | float | 同上 | 赫芬达尔指数 `Σ share² × 10000`（0–10000，round 1）；越高表示集中度越高 |

错误：无（仅模块 import 失败时 500 `分析模块未就绪：…`）。

### 6.10 `GET /api/analytics/ai` AI 使用披露洞察 / DLC 结构 / 详情覆盖度

无参数。**v3.0 新增**。数据来自 `games` 表 v3 新列（`uses_ai`、`ai_disclosure`、`dlc_count`、`about_the_game`、`website`），返回三个子对象：`ai_disclosure`、`dlc`、`detail_coverage`。结果按 db 文件 mtime 进程内缓存。

请求：`GET /api/analytics/ai`

```json
{
  "code": 0, "message": "ok",
  "data": {
    "ai_disclosure": {
      "total_games": 5000, "disclosed": 109, "share": 0.0218,
      "review_rate": {
        "disclosed": {"n": 109, "avg_positive_rate": 0.8066, "median_positive_rate": 0.8262, "avg_price": 10.88},
        "not_disclosed": {"n": 4891, "avg_positive_rate": 0.8437, "median_positive_rate": 0.8761, "avg_price": 8.65}
      },
      "by_year": [
        {"year": 1997, "games": 1, "disclosed": 0, "share": 0.0},
        {"year": 2009, "games": 77, "disclosed": 1, "share": 0.013},
        "... 其余年份省略（1997–2026 共 30 项，按 year 升序）",
        {"year": 2024, "games": 418, "disclosed": 26, "share": 0.0622},
        {"year": 2025, "games": 194, "disclosed": 16, "share": 0.0825},
        {"year": 2026, "games": 14, "disclosed": 2, "share": 0.1429}
      ],
      "by_genre": [
        {"genre": "Indie", "games": 2670, "disclosed": 57, "share": 0.0213},
        {"genre": "Action", "games": 2605, "disclosed": 51, "share": 0.0196},
        {"genre": "Adventure", "games": 2193, "disclosed": 37, "share": 0.0169},
        {"genre": "RPG", "games": 1347, "disclosed": 36, "share": 0.0267},
        {"genre": "Simulation", "games": 1270, "disclosed": 56, "share": 0.0441},
        {"genre": "Strategy", "games": 1147, "disclosed": 38, "share": 0.0331},
        {"genre": "Casual", "games": 1042, "disclosed": 34, "share": 0.0326},
        {"genre": "Free To Play", "games": 533, "disclosed": 21, "share": 0.0394},
        {"genre": "Massively Multiplayer", "games": 289, "disclosed": 20, "share": 0.0692},
        {"genre": "Early Access", "games": 279, "disclosed": 30, "share": 0.1075}
      ],
      "disclosed_games": [
        {"appid": 578080, "name": "PUBG: BATTLEGROUNDS", "release_year": 2017,
         "positive_rate": 0.6054, "ai_disclosure": "Our team uses AI tools to help develop some in-game content."},
        {"appid": 1938090, "name": "Call of Duty®", "release_year": 2022,
         "positive_rate": 0.5876, "ai_disclosure": "Our team uses generative AI tools to help develop some in game assets."},
        "... 其余 8 款省略（按评论数降序取前 10）"
      ]
    },
    "dlc": {
      "total_games": 5000, "total_dlc": 26257, "mean": 5.25, "median": 1.0,
      "max": 1066, "games_with_dlc": 2907,
      "buckets": [
        {"bucket": "0", "games": 2093, "avg_positive_rate": 0.8381, "avg_price": 7.07, "avg_owners_mid": 1347568.08},
        {"bucket": "1-2", "games": 1660, "avg_positive_rate": 0.8633, "avg_price": 8.87, "avg_owners_mid": 1638271.08},
        {"bucket": "3-5", "games": 561, "avg_positive_rate": 0.8329, "avg_price": 9.9, "avg_owners_mid": 1523859.18},
        {"bucket": "6-20", "games": 507, "avg_positive_rate": 0.8167, "avg_price": 11.94, "avg_owners_mid": 2223905.33},
        {"bucket": "21+", "games": 179, "avg_positive_rate": 0.8155, "avg_price": 13.09, "avg_owners_mid": 3904972.07}
      ]
    },
    "detail_coverage": {
      "total_games": 5000, "about_non_empty": 4973, "website_non_empty": 3956,
      "ai_disclosure_non_empty": 109, "about_coverage": 0.9946, "website_coverage": 0.7912
    }
  }
}
```

**`ai_disclosure` 字段**

| 字段 | 类型 | 说明 |
|---|---|---|
| `total_games` | int | 游戏总数（5000） |
| `disclosed` | int | `uses_ai = 1` 的游戏数（109） |
| `share` | float | `disclosed / total_games`（round 4，0.0218） |
| `review_rate.disclosed` | object | 披露组（`uses_ai=1`）中 `positive_rate` 非空游戏的统计：`n`、`avg_positive_rate`、`median_positive_rate`、`avg_price` |
| `review_rate.not_disclosed` | object | 未披露组（`uses_ai=0`，含未知）同口径统计 |
| `by_year` | list | 按 `release_year` 升序的全部年份（排除年份为 NULL）：`{"year", "games", "disclosed", "share"}`；**近年样本少请看 `games`**（如 2026 仅 14 款、2025 仅 194 款，`share` 波动大） |
| `by_genre` | list[10] | 按 `games` 降序前 10 品类（`genres` 逗号拆分，一款可计入多个品类）：`{"genre", "games", "disclosed", "share"}` |
| `disclosed_games` | list[10] | 按评论数（`positive + negative`）降序前 10 款披露游戏：`{"appid", "name", "release_year", "positive_rate", "ai_disclosure"}`；`ai_disclosure` 截断到 200 字符 |

**`dlc` 字段**

| 字段 | 类型 | 说明 |
|---|---|---|
| `total_games` | int | 游戏总数 |
| `total_dlc` | int | 所有游戏 `dlc_count` 之和（空值按 0） |
| `mean` / `median` | float | `dlc_count` 均值 / 中位数 |
| `max` | int | `dlc_count` 最大值 |
| `games_with_dlc` | int | `dlc_count > 0` 的游戏数 |
| `buckets` | list[5] | 固定 5 档且顺序固定：`0`（=0）、`1-2`（1–2）、`3-5`（3–5）、`6-20`（6–20）、`21+`（≥21）；每档 `{"bucket", "games", "avg_positive_rate", "avg_price", "avg_owners_mid"}`，0 款档位保留且均值字段为 `null` |

**`detail_coverage` 字段**

| 字段 | 类型 | 说明 |
|---|---|---|
| `total_games` | int | 游戏总数（5000） |
| `about_non_empty` | int | `about_the_game` 非空（去空白）游戏数（4973） |
| `website_non_empty` | int | `website` 非空游戏数（3956） |
| `ai_disclosure_non_empty` | int | `ai_disclosure` 非空游戏数（109） |
| `about_coverage` / `website_coverage` | float | `about_non_empty / total_games`、`website_non_empty / total_games`（round 4，0.9946 / 0.7912） |

错误：无（仅模块 import 失败时 500 `分析模块未就绪：…`）。

---

## 7. 评论口碑

### 7.1 `GET /api/analytics/reviews` 单款游戏评论口碑

| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| `appid` | query | int | 是 | 缺失或非整数 → 422；不在 `games` 表 → 404 |

请求：`GET /api/analytics/reviews?appid=105600`

```json
{
  "code": 0, "message": "ok",
  "data": {
    "appid": 105600, "name": "Terraria",
    "sentiment_distribution": {"positive": 487, "negative": 13},
    "avg_sentiment_score": 0.5272,
    "trend": [],
    "top_keywords": [
      {"keyword": "game", "count": 1}, {"keyword": "play", "count": 1},
      {"keyword": "work", "count": 1}, {"keyword": "slimes", "count": 1},
      {"keyword": "slimes suck", "count": 1}, {"keyword": "suck", "count": 1},
      {"keyword": "just", "count": 1}, {"keyword": "gone", "count": 1},
      {"keyword": "isnt", "count": 1}, {"keyword": "just lousy", "count": 1}
    ],
    "positive_keywords": ["game", "fun", "minecraft", "terraria", "like",
                          "good", "play", "great", "best", "hours"],
    "topics": [
      {"topic_id": 1, "name": "Bug与崩溃", "share": 0.3847, "top_words": ["game", "great", "recommend", "great game", "played", "run", "recommend game", "issues", "pc", "game game"]},
      {"topic_id": 3, "name": "运行与联机", "share": 0.3846, "top_words": ["play", "play game", "work", "windows", "game play", "want", "want play", "doesnt", "wont", "fix"]},
      {"topic_id": 0, "name": "综合体验与剧情", "share": 0.0769, "top_words": ["just", "like", "really", "story", "games", "time", "way", "people", "im", "gameplay"]},
      {"topic_id": 2, "name": "劝退与购买建议", "share": 0.0769, "top_words": ["buy", "dont", "dont buy", "buy game", "game dont", "work", "dont like", "just dont", "want", "windows"]},
      {"topic_id": 4, "name": "价格与性价比", "share": 0.0769, "top_words": ["money", "waste", "waste money", "time", "waste time", "dont waste", "time money", "want money", "worth", "worth money"]},
      {"topic_id": 5, "name": "性能与优化", "share": 0.0, "top_words": ["bad", "sucks", "bad game", "game bad", "game sucks", "graphics", "port", "just bad", "servers", "really bad"]},
      {"topic_id": 6, "name": "内购与付费", "share": 0.0, "top_words": ["pay", "win", "pay win", "win game", "free", "dlc", "game pay", "weapons", "money", "used"]},
      {"topic_id": 7, "name": "内容与定价", "share": 0.0, "top_words": ["good", "good game", "game good", "price", "really good", "pretty good", "graphics", "really", "short", "story"]},
      {"topic_id": 8, "name": "玩法与重复性", "share": 0.0, "top_words": ["boring", "gets", "fun", "gets boring", "really", "boring game", "fast", "repetitive", "pretty", "game gets"]},
      {"topic_id": 9, "name": "DLC与内容更新", "share": 0.0, "top_words": ["war", "total", "total war", "rome", "dlc", "shogun", "warhammer", "war game", "games", "empire"]}
    ],
    "vader_agreement": {
      "n": 50000, "strict_accuracy": 0.7401, "lenient_accuracy": 0.7521,
      "note": "VADER 词典法与玩家点赞的一致率（严格口径：中性算未命中），仅供参考"
    },
    "length_distribution": [
      {"bucket": "<50字", "reviews": 119, "positive_rate": 0.9748},
      {"bucket": "50-149字", "reviews": 188, "positive_rate": 0.9787},
      {"bucket": "150-499字", "reviews": 132, "positive_rate": 0.9621},
      {"bucket": "500字+", "reviews": 61, "positive_rate": 0.9836}
    ]
  }
}
```

另一款（长评更偏差评的例子）`GET /api/analytics/reviews?appid=218620`（PAYDAY 2，仅列关键字段，`topics` 仅列前 2 个）：

```json
{
  "code": 0, "message": "ok",
  "data": {
    "appid": 218620, "name": "PAYDAY 2",
    "sentiment_distribution": {"positive": 353, "negative": 147},
    "avg_sentiment_score": 0.453, "trend": [],
    "top_keywords": [{"keyword": "game", "count": 1}, {"keyword": "microtransactions", "count": 1},
                     {"keyword": "dlc", "count": 1}, {"keyword": "overkill", "count": 1},
                     {"keyword": "good", "count": 1}, {"keyword": "dont", "count": 1},
                     {"keyword": "money", "count": 1}, {"keyword": "payday", "count": 1},
                     {"keyword": "play", "count": 1}, {"keyword": "like", "count": 1}],
    "positive_keywords": ["game", "fun", "good", "great", "play", "friends", "like", "best", "great game", "played"],
    "topics": [
      {"topic_id": 1, "name": "Bug与崩溃", "share": 0.2245, "top_words": ["game", "great", "recommend", "great game", "played", "run", "recommend game", "issues", "pc", "game game"]},
      {"topic_id": 4, "name": "价格与性价比", "share": 0.1497, "top_words": ["money", "waste", "waste money", "time", "waste time", "dont waste", "time money", "want money", "worth", "worth money"]},
      "... 其余 8 个主题省略（按 share 降序）"
    ],
    "vader_agreement": {"n": 50000, "strict_accuracy": 0.7401, "lenient_accuracy": 0.7521,
                        "note": "VADER 词典法与玩家点赞的一致率（严格口径：中性算未命中），仅供参考"},
    "length_distribution": [
      {"bucket": "<50字", "reviews": 107, "positive_rate": 0.8318},
      {"bucket": "50-149字", "reviews": 180, "positive_rate": 0.7278},
      {"bucket": "150-499字", "reviews": 128, "positive_rate": 0.6562},
      {"bucket": "500字+", "reviews": 85, "positive_rate": 0.5765}
    ]
  }
}
```

**字段来源（重要）**

| 字段 | 类型 | 来源 | 说明 |
|---|---|---|---|
| `appid` / `name` | int / str | `games` | — |
| `sentiment_distribution` | `{"positive": int, "negative": int}` | **`reviews.voted_up`** | 真实推荐/不推荐票数（`voted_up=1` 计 positive，`=0` 计 negative），**不是** VADER 分类结果；两数之和 = 该游戏 `reviews` 表条数（当前每款 500） |
| `avg_sentiment_score` | float\|null | **`review_summary.sentiment_score`** | VADER compound 均值（[-1, 1]，round 4）；**需先跑 `scripts/analyze_reviews_baseline.py`** 写入 `review_summary`，未跑时为 `null` |
| `top_keywords` | `[{"keyword": str, "count": int}]` | **`review_summary.negative_keywords`** | 每款游戏的差评 TF-IDF 关键词/短语 Top10（`voted_up=0` 的评论文本，`ngram_range=(1,2)`）；接口把 `review_summary.negative_keywords`（JSON 数组字符串）解析后按出现次数聚合，最多返回 15 个，按 `count` 降序、同分保持原始顺序（即 TF-IDF 权重顺序）。当前每款仅 1 行汇总（`date='all'`），故每个关键词 `count` 均为 1；未跑脚本时为 `[]` |
| `positive_keywords` | list[str] | **`review_summary.positive_keywords`（v2.0 新列）** | 好评（`voted_up=1`）TF-IDF 关键词/短语 Top10，按权重顺序；原样解析 JSON 数组返回，未跑脚本时为 `[]` |
| `topics` | `[{"topic_id": int, "name": str, "share": float, "top_words": list[str]}]` | **`review_summary.topics`（v2.0 新列）** + `data/processed/review_topics.json` | 差评主题分布（K=10 个主题）；`topic_id`/`name`/`share` 来自 `review_summary.topics`，`top_words`（每个主题代表词 Top10）来自 `review_topics.json` 的全局主题元信息；按 `share` 降序、`topic_id` 升序，每款 `share` 合计 ≈ 1（round 4 误差），该游戏无评论落入的主题 `share=0.0` 仍保留；未跑脚本时为 `[]` |
| `vader_agreement` | `{"n": int, "strict_accuracy": float, "lenient_accuracy": float, "note": str}` | **`data/processed/vader_validation.json`** | 全局（非单款）VADER 词典法与玩家点赞一致率：`n=50000` 条评论，严格口径（中性算未命中）0.7401，宽松口径（仅看是否 `compound>=0.05`）0.7521；文件缺失时为 `null` |
| `trend` | list | — | **恒为 `[]`**：评论数据无时间戳，`review_summary.date` 固定 `'all'`，接口不把 `'all'` 当时间点返回。时间趋势待有带时间戳数据后再做（需求底稿 v1.1） |
| `length_distribution` | list[4] | **`reviews.review_text` 字符数** | 固定 4 档、固定顺序：`<50字`（`len<50`）、`50-149字`（`50≤len<150`）、`150-499字`（`150≤len<500`）、`500字+`（`len≥500`）；每档 `{"bucket": str, "reviews": int, "positive_rate": float\|null}`，`positive_rate` 为该档 `voted_up` 均值（round 4），0 条为 `null`；4 档 `reviews` 之和 = 该游戏 `reviews` 表条数 |

> 解读提示：`sentiment_distribution` 是真实标签口径；`avg_sentiment_score` 是 VADER 文本情感口径，两者可能不一致（如反讽/玩梗）；`vader_agreement` 给出全局一致率作参考（约 74%–75%）；`topics` 仅基于差评文本聚类，反映差评关注点而非全部评论；`length_distribution` 显示长评更偏差评，属抽样偏差，见 `docs/需求底稿.md` §10。

错误：缺 `appid` → 422；`appid=abc` → 422 `参数错误：游戏编号必须是整数`；`appid=999999999` → 404 `游戏 999999999 不存在`。

### 7.2 `GET /api/analytics/reviews/games` 有评论的游戏列表

| 参数 | 位置 | 类型 | 默认 | 说明 |
|---|---|---|---|---|
| `limit` | query | int | `100` | **v2.0 新增**：返回条数，静默截断到 1–100；非整数 → 422 |

返回 `reviews` 表中出现过的游戏（当前 **100 款**，每款 500 条评论），`positive_rate` 取 `games.positive_rate`（**全量口径**，不是抽样好评率）。按 `reviews` 降序、`appid` 升序（当前每款均为 500 条，故等价于 `appid` 升序）。供口碑页下拉选择。

请求：`GET /api/analytics/reviews/games?limit=3`

```json
{
  "code": 0, "message": "ok",
  "data": [
    {"appid": 10, "name": "Counter-Strike", "reviews": 500, "positive_rate": 0.9743},
    {"appid": 240, "name": "Counter-Strike: Source", "reviews": 500, "positive_rate": 0.9626},
    {"appid": 400, "name": "Portal", "reviews": 500, "positive_rate": 0.9847}
  ]
}
```

性能（v3.5）：该列表最多 100 条，按 db 文件签名 `(路径, mtime_ns, size)` 进程内缓存并按 `limit` 切片，db 更新自动失效；实测 warm p50 1.39–2.90 ms / p95 2.19–3.75 ms（同日不同时刻，本次 1.57 / 2.15 ms；优化前约 32.8 ms，曾是最慢热路径），cold 约 33–82 ms 为首次全表聚合（进程内一次），返回与逐次 SQL 逐项一致。

默认（`GET /api/analytics/reviews/games`，不传 `limit`）返回全部 **100** 条，首尾示例：`{"appid": 10, "name": "Counter-Strike", "reviews": 500, "positive_rate": 0.9743}` … `{"appid": 417860, "name": "Emily is Away", "reviews": 500, "positive_rate": 0.886}`（每款 500 条评论，按 appid 升序）。

| 字段 | 类型 | 说明 |
|---|---|---|
| `appid` | int | Steam AppID |
| `name` | str | 游戏名 |
| `reviews` | int | `reviews` 表中的评论条数 |
| `positive_rate` | float\|null | `games.positive_rate`（全量好评率） |

错误：`limit=abc` → 422（v3.6 如 `参数错误：返回条数 limit 必须是整数`）；无（不依赖 `review_summary`，D1 未跑也可用）。

### 7.3 `GET /api/analytics/reviews/samples` 代表性评论样本

**v3.0 新增**。返回指定游戏的好评 / 差评代表性文本样本，供口碑页展示。

| 参数 | 位置 | 类型 | 默认 | 说明 |
|---|---|---|---|---|
| `appid` | query | int | — | 必填；缺失或非整数 → 422；不在 `games` 表 → 404 |
| `n` | query | int | `3` | 好评、差评各最多返回条数，静默收敛到 1–10 |

选取规则：好评（`voted_up=1`）与差评（`voted_up=0`）分别独立选取；**优先**取 `review_text` 长度在 80–400 字符的短评（按 `review_id` 升序取前 n 条）；不足 n 条时回退为按文本长度升序、`review_id` 升序取前 n 条；返回文本最多截断到 500 字符。无评论的游戏返回 200 且 `positive` / `negative` 为空数组。

**正文 HTML 实体解码（2026-12-26）**：`positive[].text` / `negative[].text` 返回前做 HTML 实体解码（如 `&amp;` → `&`）；字段与返回结构不变。

请求：`GET /api/analytics/reviews/samples?appid=105600&n=2`

```json
{
  "code": 0, "message": "ok",
  "data": {
    "appid": 105600, "name": "Terraria",
    "positive_total": 487, "negative_total": 13,
    "positive": [
      {"review_id": "ev_105600_01f411f97e750670",
       "text": "Get minecraft add some awesome bosses a lot of custization a lot of rpg elements and tons of awesome loot and you get this amazing game, get some friends on a server and slay all the enemies 10/10 would play forever.",
       "voted_up": true},
      {"review_id": "ev_105600_02347079ab1c3f29",
       "text": "This game is personally one of the best games Ive ever played. And I still play it! Its really cheap and definetely worth buying",
       "voted_up": true}
    ],
    "negative": [
      {"review_id": "ev_105600_0348b3665b133413",
       "text": "MY TERRARIA ISNT WORKING ALL IT SAYS IS Please Launch Game From Your Steam Client SOMEONE HELP ME!",
       "voted_up": false},
      {"review_id": "ev_105600_4bc393562e9684de",
       "text": "WHY THE F IS ALL MY STUFF GONE?!  ALL OF MY HARD WORK IS GONE! FIX THIS PLEASE!!!!",
       "voted_up": false}
    ]
  }
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `appid` / `name` | int / str | 游戏 |
| `positive_total` / `negative_total` | int | 该游戏在 `reviews` 表中的好评 / 差评总数（当前每款 500 条抽样评论） |
| `positive` / `negative` | list | 样本数组，每项 `{"review_id": str, "text": str, "voted_up": bool}`；`text` 最多 500 字符 |

错误：`appid` 不存在 → 404 `{"code": 404, "message": "游戏 999999999 不存在", "data": null}`；缺 `appid` 或 `appid=abc`、`n=abc` → 422；`n=0` 静默按 1 处理，`n=100` 静默按 10 处理；无评论游戏 → 200 `{"appid": ..., "name": ..., "positive_total": 0, "negative_total": 0, "positive": [], "negative": []}`（当前库中 5000 款均有评论，无实测空数组样本）。

---

## 8. 好评率预测

### 8.1 `GET /api/predict/{appid}` 好评率档位预测

| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| `appid` | path | int | 是 | 非整数 → 422；不存在 → 404 |

模型：LightGBM 二分类，目标 `y = 1 if positive_rate >= 0.8 else 0`；76 维特征（价格/折扣/游玩时长/在线人数/拥有量/发行年份/名称长度 + genres 多热前 15 + tags 多热前 50），不使用 `positive`/`negative`/`positive_rate` 及其派生（防泄漏）。5 折 CV AUC 0.8137 / F1 0.8639，留出 AUC 0.8247 / F1 0.8630。模型文件与开发商历史上下文有进程内缓存；推理结果再按 (db 签名 + 两个模型文件签名 + appid) 进程内缓存、命中时深拷贝返回（v3.5；warm p50 约 3.4–4.3 ms，本次 3.37 ms；首次 cold 约 1.3–2.6 s 加载两个 joblib 模型并推理，404 不缓存，见 §1.4）。

**v2.0 新增 `pre_release`**：仅使用**发售前可得信息**（价格/类型/标签/发行年份/成就/平台/分类/语言数/年龄分级 + 开发商历史口碑等）训练的 LightGBM 模型（`data/processed/model_pre_release.joblib`），与全特征模型并列返回、互不影响。全特征模型文件缺失 → 500 `模型未训练：…`；仅发售前模型文件缺失时 `pre_release` 为 `null`（不报 500）。

**v3.6 新增 `decision_threshold`**：顶层与 `pre_release` 对象里各返回一个，恒为 `0.5`，是 `predicted_class` / `label` 的**判档阈值**（`probability >= decision_threshold` → `predicted_class=1`、`label="高口碑"`，否则 `0` / `"一般"`）；`threshold` 仍恒为 `0.8`，是**正类定义**（训练目标 `y = 1 if positive_rate >= 0.8 else 0`，即好评率 ≥ 0.8 记为正类），**不是** `predicted_class` 的判定阈值。OpenAPI 路由描述为「返回全特征模型预测的好评率档位（probability/label/feature_importance/decision_threshold）及发售前模型预测 pre_release；threshold 0.8 为正类定义（好评率≥0.8），predicted_class 按 decision_threshold 0.5 判定。」

请求：`GET /api/predict/105600`

```json
{
  "code": 0, "message": "ok",
  "data": {
    "appid": 105600, "name": "Terraria",
    "probability": 0.9944, "threshold": 0.8, "decision_threshold": 0.5, "label": "高口碑", "predicted_class": 1,
    "feature_importance": [
      {"feature": "average_forever", "importance": 0.4591},
      {"feature": "ccu_log", "importance": 0.1099},
      {"feature": "median_forever", "importance": 0.1044},
      {"feature": "name_length", "importance": 0.0774},
      {"feature": "release_year", "importance": 0.0716},
      {"feature": "price", "importance": 0.0667},
      {"feature": "initial_price", "importance": 0.0505},
      {"feature": "owners_mid_log", "importance": 0.034},
      {"feature": "genre_Indie", "importance": 0.0147},
      {"feature": "tag_Open_World", "importance": 0.0117}
    ],
    "pre_release": {
      "appid": 105600, "name": "Terraria",
      "probability": 0.9677, "threshold": 0.8, "decision_threshold": 0.5, "label": "高口碑", "predicted_class": 1
    }
  }
}
```

另一例：`GET /api/predict/730` → 全特征 `probability: 0.8933, threshold: 0.8, decision_threshold: 0.5, label: "高口碑", predicted_class: 1`；`pre_release: {"appid": 730, "name": "Counter-Strike 2", "probability": 0.9604, "threshold": 0.8, "decision_threshold": 0.5, "label": "高口碑", "predicted_class": 1}`（`feature_importance` 为全局重要性前 10，对所有游戏相同）。

| 字段 | 类型 | 说明 |
|---|---|---|
| `appid` / `name` | int / str | 游戏 |
| `probability` | float | 全特征模型预测为“高口碑”（`positive_rate ≥ 0.8`）的概率，0–1，round 4 |
| `threshold` | float | 正类定义阈值，恒为 `0.8`（好评率 ≥ 0.8 记为正类，对应 80%）；**不是** `predicted_class` 的判定阈值 |
| `decision_threshold` | float | **v3.6 新增**：判档阈值，恒为 `0.5`；`predicted_class` 按 `probability >= decision_threshold` 判定，`label` 随之（`probability >= 0.5` → `"高口碑"`，否则 `"一般"`）；`pre_release` 中同名字段含义相同 |
| `label` | str | `probability >= decision_threshold`（0.5）→ `"高口碑"`，否则 `"一般"` |
| `predicted_class` | int | `1`（高口碑，`probability >= decision_threshold`）/ `0`（一般） |
| `feature_importance` | list | 模型全局特征重要性前 10：`{"feature": str, "importance": float}`（归一化和为 1，降序；对同一模型所有游戏相同） |
| `pre_release` | object\|null | **v2.0 新增**：发售前模型预测结果，字段 `appid`/`name`/`probability`/`threshold`/`decision_threshold`/`label`/`predicted_class`（含义同上，但只依赖发售前特征；不含 `feature_importance`；`decision_threshold` 为 v3.6 新增）；模型文件缺失时为 `null` |

错误：`appid` 不存在 → 404 `游戏 999999999 不存在`；`appid=abc` → 422 `参数错误：游戏编号必须是整数`；模型文件缺失 → 500 `模型未训练：…`（先跑 `python -m src.model.train`）；模块未就绪 → 500 `模型模块未就绪：…`。

---

## 9. 调用示例

```bash
# 健康检查
curl http://127.0.0.1:8000/api/health

# 搜索 + 筛选 + 分页（v3.0 支持 developer / sort / order；v3.1 支持 publisher / uses_ai / has_dlc / min_metacritic）
curl "http://127.0.0.1:8000/api/games?q=hades&min_score=0.9&page_size=5"
curl "http://127.0.0.1:8000/api/games?developer=Valve&sort=price&order=asc&page_size=2"
curl "http://127.0.0.1:8000/api/games?uses_ai=true&sort=positive_rate&page_size=2"
curl "http://127.0.0.1:8000/api/games?publisher=Valve&has_dlc=true&min_metacritic=85&page_size=2"

# OpenAPI / Swagger
curl "http://127.0.0.1:8000/openapi.json"

# 相似推荐
curl "http://127.0.0.1:8000/api/recommend/similar/730?top=10"

# 偏好推荐
curl -X POST http://127.0.0.1:8000/api/recommend/preference \
  -H "Content-Type: application/json" \
  -d '{"tags":["Rogue-like","Indie"],"price_max":30,"min_positive_rate":0.85,"top":10}'

# 口碑与预测
curl "http://127.0.0.1:8000/api/analytics/reviews?appid=105600"
curl "http://127.0.0.1:8000/api/analytics/reviews/games?limit=100"
curl "http://127.0.0.1:8000/api/analytics/reviews/samples?appid=105600&n=2"
curl "http://127.0.0.1:8000/api/predict/730"

# 图片字段（v3.7）：列表 / 详情 / 榜单 / 相似推荐 / 偏好推荐的条目均带 header_image，详情另有 screenshots
curl "http://127.0.0.1:8000/api/games/730"            # data.header_image + data.screenshots（3 张）
curl "http://127.0.0.1:8000/api/games/91700"          # 缺封面：header_image=null，screenshots 仍有 3 张
curl "http://127.0.0.1:8000/api/games?page_size=1"    # items[0].header_image

# 市场洞察（v2.0 新增）
curl "http://127.0.0.1:8000/api/analytics/metacritic"
curl "http://127.0.0.1:8000/api/analytics/publishers"

# AI 使用披露洞察 / DLC 结构 / 详情覆盖度（v3.0 新增）
curl "http://127.0.0.1:8000/api/analytics/ai"
```

Python（httpx）：

```python
import httpx

r = httpx.get("http://127.0.0.1:8000/api/analytics/overview", timeout=10)
body = r.json()
assert body["code"] == 0
print(body["data"]["total_games"], body["data"]["avg_positive_rate"])
```

前端（Vue3 + axios）统一判断：HTTP 200 且 `code === 0` 为成功；`code === 404` 提示“游戏不存在”或“接口不存在”；`code === 405` 提示请求方法不对；`code === 422` 展示 `message`；`code === 500` 提示服务未就绪/模型未训练/服务内部错误。

## 10. 变更记录

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-12-26 | （口径/行为修正） | `GET /api/recommend/similar`：同名同封面（忽略 `?t=` 版本参数）的条目去重后再截 `top`（与当前游戏同名同封面的版本/DLC 条目不再推荐；`diversify=true` 同样生效）；字段与返回结构不变。 |
| 2026-12-26 | （口径/行为修正） | `GET /api/analytics/reviews/samples`：`positive[].text` / `negative[].text` 返回前做 HTML 实体解码（如 `&amp;` → `&`）；字段不变。 |
| 2026-12-23 | v1.0 | 初版：14 条路由（health / games / similar / preference / overview / tags / price / year / genre / positive-rate / top-games / reviews / predict） |
| 2026-12-23 | v1.1 | ① `/api/analytics/reviews` 新增 `length_distribution`（4 档），`trend` 恒为 `[]`（`date='all'` 不作趋势返回）；② 新增 `/api/analytics/reviews/games`（有评论的 30 款）；③ 422 统一为 `{code, message, data}` 返回包（全局 `RequestValidationError` 处理器）；共 15 条路由 |
| 2026-12-24 | v2.0 | ① 新增 `GET /api/analytics/metacritic`（媒体评分 vs 好评率）与 `GET /api/analytics/publishers`（发行商集中度），共 17 条路由；② `games` 新增 8 列（metacritic/achievements/windows/mac/linux/categories/languages_count/required_age），详情自动返回；③ `/api/analytics/reviews` 新增 `positive_keywords`、`topics`（K=10）、`vader_agreement`；④ `/api/analytics/reviews/games` 扩至 100 款并新增 `limit`（1–100）；⑤ `/api/predict/{appid}` 新增 `pre_release` 发售前模型预测；⑥ 相似推荐新增 `shared_tags`、`reason` 文案改为顿号且无共同标签为“标签相似度较低”；⑦ 偏好推荐新增 `score_breakdown`；数据规模 reviews 50,000 条 / 100 款 |
| 2026-12-24 | v3.0 | ① 服务版本 `0.3.0`，共 **19 条路由**（原 17 + 新增 2 条）：新增 `GET /api/analytics/ai`（AI 使用披露洞察 / DLC 结构 / 详情覆盖度）与 `GET /api/analytics/reviews/samples`（代表性好评/差评样本，`n` 收敛 1–10）；② 统一错误包增强：未匹配路由 404 `接口不存在：GET /api/nope`、方法不允许 405 `方法不允许：PUT /api/health`、未捕获异常 500 `服务内部错误：RuntimeError`（不暴露堆栈，服务端记日志），原有 `fail(404/422/500)` 与 `RequestValidationError` 422 保持不变；③ `GET /api/health` 返回 `status/version/db_exists/model_exists/pre_release_model_exists/reviews`，db 或全特征模型缺失时 `status="degraded"`；④ `GET /api/games` 新增 `developer`（模糊匹配、LIKE 转义）、`sort`（reviews/positive_rate/price/release_year/ccu）、`order`（asc/desc）及参数校验 422（`sort`/`order` 非法、价格/好评率越界）；⑤ `GET /api/games/{appid}` 新增 `categories_list` 数组与 v3 新列 `about_the_game`、`website`、`dlc_count`、`uses_ai`、`ai_disclosure`（共 31 列）；⑥ 偏好推荐 `reason` 文案修正为“玩家拥有”（拥有量非销量，无拥有量时“拥有量未知”），新增 `price_min > price_max` 的 422；⑦ `owners_mid` 口径说明统一为“拥有量区间中值（SteamSpy 估算拥有者数）”；⑧ 性能与缓存：分析结果按 db mtime 进程内缓存（热命中 <1ms，`top_tags` 冷启动约 87ms）、预测模型/开发商上下文缓存（约 20ms）、reviews 的 topics/vader JSON 缓存，文件更新自动失效 |
| 2026-12-24 | v3.1 | ① `GET /api/games` 新增 `publisher`（模糊匹配、LIKE 转义、空串不筛选）、`uses_ai`（bool，109/4891）、`has_dlc`（bool，2907/2093）、`min_metacritic`（0–100，越界 422，85 分以上 376 款）四个筛选，均参数化查询、可与现有条件 AND 组合；② OpenAPI 元数据：`info.description` 补充数据来源/统一返回包/错误包/版本说明，全部 19 条路由补充中文 `tags`（系统/游戏/推荐/市场分析/评论/预测）与 `summary`/`description`，`/docs` 与 `/openapi.json` 可直接展示调试；响应结构、状态码、错误文案、路由路径均未改动；③ `tests/test_api.py` 新增 9 个测试函数（10 个用例）覆盖新筛选、转义、组合排序、422 与 OpenAPI 元数据 |
| 2026-12-24 | v3.2 | ① `GET /api/recommend/similar/{appid}` 新增可选 `diversify`（bool，默认 `false`）：为 `true` 时先取候选池 `min(50, max(top*5, 50))` 款，再用 MMR（冗余度=标签集合 Jaccard，λ=0.7，`src/recommend/diversity.py`）贪心重排后截取 `top`；响应新增 `diversify` 与 `lambda` 两个字段（关闭时 `lambda=null`），关闭时结果与 v3.1 完全一致；② 离线评估（全量 5000 款）：Top10 类型两两 Jaccard 0.5124 → 0.4534（−11.51%）、平均覆盖类型数 6.2052 → 6.8942、hit@10 0.9856 → 0.9910、genre_jaccard 0.5483 → 0.5223，详见 `docs/推荐评估.md` §9；③ `tests/test_api.py` 新增 4 个用例、`tests/test_modules.py` 新增 4 个用例 |
| 2026-12-24 | v3.3 | ① 修复超大 `appid`（超出 SQLite INTEGER 范围，如 `/api/games/99999999999999999999`）在详情/评论口碑/评论样本/预测 4 条路由抛 `OverflowError` 返回 500 的问题，现统一返回 404 `游戏 <appid> 不存在`；② 统一响应类 `UTF8JSONResponse`：所有成功/错误响应 `Content-Type` 均为 `application/json; charset=utf-8`（中文不转义）；③ `tests/test_api.py` 新增 7 个用例（超大 appid 参数化 6 个 + 响应头编码 1 个） |
| 2026-12-24 | v3.4 | `POST /api/recommend/preference` 增加参数冲突校验：`free_only=true` 且 `price_min>0` 返回 422（此前静默空结果）；偏好推荐实现优化（全库快照缓存 + 两阶段打分，warm p50 85.65 → 14.53 ms，56 组参数输出逐字节一致）；`tests/test_api.py` 新增 1 个用例、`tests/test_modules.py` 新增 3 个用例，测试 175 passed（当时值） |
| 2026-12-24 | v3.5 | ① 修复 `GET /api/games` 的 `page` 极大时 `OFFSET` 超出 SQLite INTEGER 范围导致 500 `OverflowError` 的问题：超出总页数（或 `OFFSET` 越界）直接返回 200、`items=[]`、`total` 正确；② `min_price`/`max_price` 非有限值（`inf`）与偏好推荐 `price_min`/`price_max`/`min_positive_rate` 的 `inf`/`NaN` 统一 422；③ 偏好推荐 `tags` 非空但全为空白字符串返回 422（`tags=[]` 仍不过滤）；④ `GET /api/games` 的 `q/tag/developer/publisher` 含 NUL 字符返回 422（此前 LIKE 被 NUL 截断退化为全库）；⑤ `/api/analytics/reviews/games` 列表按 db 签名进程内缓存（warm p50 32.81 → 1.57 ms，返回不变）；⑥ `GET /api/games` 列表与 `GET /api/predict/{appid}` 新增结果缓存（按 db / 模型文件签名失效、有界、返回深拷贝，404 不缓存）：warm p50 `games` 18.36 → 2.42 ms、`predict` 17.26 → 3.37 ms（cold 不变）；⑦ `docs/API性能.md` 按最新重测重生成（18/19 条 warm p50 <5ms；8 并发 QPS 124.1、p95 16.52 ms；同文档第 5 条说明同日运行波动）；⑧ `/api/analytics/reviews` 与 `/api/analytics/reviews/samples` 新增结果缓存（按 db 签名 + appid（+n）缓存、有界、深拷贝，404 不缓存；warm p50 7.17 → 2.00 ms、6.53 → 1.43 ms）；⑨ `tests/test_api.py` v3.5 累计新增 27 个用例（边界修复 15 + reviews/games 缓存 2 + games/predict 缓存 6 + reviews 与 samples 缓存 3 + 缓存 key 归一化 1），测试 **202 passed** |
| 2026-12-25 | v3.6 | ① `GET /api/analytics/tags` 的 `top` 上限从 100 放开到 500：静默收敛区间变为 **1–500**，全库 462 个标签、`top=500` 返回 462 条（全量，可一次取全），`top=100` 仍返回 100，`top=0`/`top=-3` 返回 1 条，默认 20 不变；OpenAPI 描述更新为「按游戏数降序返回热门标签及对应平均好评率，`top` 静默收敛到 1–500（全库 462 个标签，`top=500` 可一次取全）。」；② `GET /api/predict/{appid}` 新增字段 `decision_threshold: 0.5`（顶层与 `pre_release` 各一个，位于 `threshold` 之后）：`predicted_class` 按 `probability >= decision_threshold` 判定、`label` 随之（高口碑/一般）；`threshold` 仍为 `0.8`（正类定义：好评率 ≥ 0.8 记为正类），不是判档阈值；`pre_release` 字段集合变为 `appid`/`name`/`probability`/`threshold`/`decision_threshold`/`label`/`predicted_class`；路由描述更新为「返回全特征模型预测的好评率档位（probability/label/feature_importance/decision_threshold）及发售前模型预测 pre_release；threshold 0.8 为正类定义（好评率≥0.8），predicted_class 按 decision_threshold 0.5 判定。」；③ 422 报错文案全部中文化：`参数错误：` + 若干「中文字段标签 + 中文原因」，多条用中文分号 `；` 连接（如 `参数错误：游戏编号必须是整数`、`参数错误：返回条数 top 必须是整数`、`参数错误：返回条数 top 不能大于 100`、`参数错误：价格下限 price_min 不能大于价格上限 price_max`、`参数错误：请求体必须是合法的 JSON`；`games` 查询参数业务侧校验 `排序字段 sort 只能是 reviews / positive_rate / price / release_year / ccu`、`最低价格 min_price 不能大于最高价格 max_price` 等），HTTP 仍 422、返回包仍 `{code, message, data: null}`；④ 补 `achievements` / `required_age` 字段口径说明：均为原始数据集整数原值（`achievements` 是成就数量、不是 0/1 标记；`required_age` 0=未设年龄限制），未做二次清洗；⑤ 补两类 Pydantic 错误类型的中文映射：`int_from_float`（如 body `{"top": 1.5}`）→ `参数错误：返回条数 top 必须是整数（不能带小数）`，`model_attributes_type` / `dict_type`（请求体是数组/字符串/数字而非对象，如 `[1,2]`）→ `参数错误：请求体必须是对象（JSON 对象）`；自定义校验器 `value_error` 仅当中文整句时原样透传，若为英文/空则回退 `取值不合法`（不泄漏英文）；`predicted_class`/`label` 判档阈值 `DECISION_THRESHOLD=0.5`；测试 202 → **331 passed**（A 侧口径与边界 + 复核补测共新增 129 条） |
| 2026-12-25 | v3.7 | ① **图片上线（只新增、不改旧字段、不改旧字段顺序）**：`GET /api/games`（`items[i]` 末尾）、`GET /api/analytics/top-games`（`data[i]` 末尾）、`GET /api/recommend/similar/{appid}`（`items[i]` 末尾）、`POST /api/recommend/preference`（`items[i]` 末尾）各新增 `header_image`（string\|null，Steam 封面 URL）；`GET /api/games/{appid}` 在 `reviews_total` 之后新增 `header_image` 与 `screenshots`（string[]，0–3 张，可能为 `[]`）；服务 `info.version` 仍为 `0.3.0`，仍 19 条路由；② 新增数据文件 `data/game_media.json`（约 2.9 MB，结构 `{"<appid>": {"header_image": "<url>"\|null, "screenshots": ["<url>", ...]}}`，按 appid 索引），由 `scripts/build_game_media.py` 从 `data/raw/steam_dataset/games.csv` 的 `Header image` / `Screenshots` 列生成（重建：`D:/anaconda3/python.exe scripts/build_game_media.py`，可选 `--max-shots`（默认 3）/ `--raw` / `--db` / `--out`）；`data/steam.db` 未改动（不新增表/列）；图片不落库、不做代理下载，前端直接 `<img src="header_image" loading="lazy">`；③ 覆盖与口径：games 5000 款全部有键，`header_image` 非空 4996 款，**缺 4 款**（appid `91700` / `203290` / `210770` / `461430` → `null`，字段仍在、不省略）；`screenshots` 5000 款全有（每款 2–3 张、最多 3 张，共 14,998 个 URL），缺封面但截图仍返回；封面文件名 `header.jpg`（4833 款）与 `header_alt_assets_<N>.jpg`（163 款）；62 款游戏的资源 URL 指向同系列其它 appid 目录（如 appid `100` 的 header 为 `.../apps/80/header.jpg`），为上游快照原样；④ 降级与缓存：`game_media.json` 不存在/损坏时 `header_image` 一律 `null`、`screenshots` 为 `[]`、接口不报错；`/api/games` 列表缓存 key 加入 `game_media.json` 文件签名（mtime/size），media 更新自动失效；OpenAPI 中上述 5 条路由的 `description` 各补一句 v3.7 图片字段说明；⑤ `tests/test_api.py` 新增「v3.7 图片字段（header_image / screenshots）」10 条用例（media json 结构 / 列表字段 / 缺封面 null / 缓存稳定性 / 详情 730 / 详情 91700 / top-games / similar / preference / media 文件缺失降级），`test_analytics_top_games_all_modes` 的键集合断言补 `header_image`；全量 `pytest tests -q` 331 → **341 passed**（本次实测 47.64s，1 条无关第三方 StarletteDeprecationWarning） |
