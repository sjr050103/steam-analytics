# API 文档（v2.0）

> 适用代码：`src/api/main.py`（FastAPI，17 条路由）｜ 更新日期：2026-12-24
> 数据：`data/steam.db`（games 5,000 / game_tags 95,130 / reviews 50,000 / review_summary 100）
> 配套：`docs/接口契约.md`、`docs/需求底稿.md`、`README.md`
> 文中所有响应示例均为 **TestClient 实测真实响应**（仅对超长数组做截断，截断处标 `...`）。

## 1. 概述

| 项 | 说明 |
|---|---|
| 服务地址 | `http://127.0.0.1:8000`（本地） |
| 启动命令 | `D:/anaconda3/python.exe -m uvicorn src.api.main:app --port 8000`（仓库根目录执行） |
| 交互文档 | Swagger UI `http://127.0.0.1:8000/docs`；OpenAPI JSON `/openapi.json` |
| 数据格式 | 请求/响应均为 `application/json; charset=utf-8`（中文不转义） |
| CORS | 允许任意来源 `*`、任意方法/请求头（`allow_credentials=False`），前端可直连 |
| 数据库 | SQLite `data/steam.db`，接口只读；每次请求新建连接、用完关闭 |

### 1.1 统一返回包

所有路由（含错误）统一返回：

```json
{"code": 0, "message": "ok", "data": {}}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `code` | int | `0` 成功；非 0 为错误码，与 HTTP 状态码一致（`404` / `422` / `500`） |
| `message` | str | 成功恒为 `"ok"`；失败为中文错误说明 |
| `data` | any | 成功时为业务数据；失败时恒为 `null` |

错误示例（HTTP 状态码同时为 404）：

```json
{"code": 404, "message": "游戏 999999999 不存在", "data": null}
```

### 1.2 错误码

| code / HTTP | 含义 | 触发场景 | message 示例 |
|---|---|---|---|
| `0` / 200 | 成功 | — | `ok` |
| `404` | 游戏不存在 | `appid` 不在 `games` 表 | `游戏 999999999 不存在` |
| `422` | 参数错误 | 路径/查询参数类型不对（如 `appid=abc`、`top=abc`）；请求体字段校验失败（`top` 不在 1–100、`min_positive_rate` 不在 0–1、`price_min/price_max < 0`、缺少请求体）；`top-games` 的 `by` 非法 | `参数错误：appid: Input should be a valid integer, unable to parse string as an integer`；`by 只能是 reviews / positive_rate / ccu` |
| `500` | 模块未就绪 | 动态 import `src.recommend` / `src.analysis` / `src.model` 失败 | `推荐模块未就绪：<异常>`、`分析模块未就绪：<异常>`、`模型模块未就绪：<异常>` |
| `500` | 模型未训练 | `data/processed/model_positive_rate.joblib` 不存在（`FileNotFoundError`） | `模型未训练：<异常>` |

**422 说明**：FastAPI 默认的 `{"detail": [...]}` 已由全局 `RequestValidationError` 处理器改写为统一返回包，`message` 为 `参数错误：<字段>: <原因>`（多个错误用 `; ` 连接）。实测：

```json
{"code": 422, "message": "参数错误：top: Input should be less than or equal to 100", "data": null}
{"code": 422, "message": "参数错误：appid: Input should be a valid integer, unable to parse string as an integer", "data": null}
```

**500 说明**：仅在部署/依赖异常时出现（缺模块、模型文件被删），正常部署不会触发；`data/processed/` 不入 Git，**新环境需先跑 `python -m src.model.train`**，否则 `/api/predict/{appid}` 返回 500。

**越界参数的处理**：除 `POST /api/recommend/preference` 的 `top`（Pydantic 校验，越界报 422）外，其余列表型 `top` / `page` / `page_size` 均为**静默截断到合法区间**，不报错：

| 参数 | 合法区间 | 越界行为 |
|---|---|---|
| `GET /api/games` 的 `page` | ≥ 1 | `<1` 取 1 |
| `GET /api/games` 的 `page_size` | 1–100 | 截断到 1 或 100 |
| `GET /api/recommend/similar/{appid}` 的 `top` | 1–50 | 截断 |
| `GET /api/analytics/tags` 的 `top` | 1–100 | 截断 |
| `GET /api/analytics/genre` 的 `top` | 1–50 | 截断 |
| `GET /api/analytics/top-games` 的 `top` | 1–50 | 截断 |
| `GET /api/analytics/reviews/games` 的 `limit` | 1–100 | 截断 |
| `POST /api/recommend/preference` 的 `top` | 1–100 | **422** |

### 1.3 数值与口径约定

- 比率（`positive_rate`、`avg_positive_rate`、`score`、`probability`、`sentiment_score` 等）为 **0–1 小数**，`round(x, 4)`；金额（`price`、`avg_price`）为**美元**，`round(x, 2)`；空值统一 `null`（不会是 `NaN`）。
- `reviews_total = positive + negative`（Steam 全量评论数，不是抽样评论数）。
- 总体好评率口径为 `games.positive_rate`（全量）；`reviews` 表的 50,000 条只是 100 款游戏的抽样评论（每款 500 条），**不要用抽样好评率代表总体**。
- `genres`、`categories` 为逗号分隔字符串（如 `"Action,Free To Play"`）。
- 游戏数据为 **2026-12-20 快照**，前端/报告需注明日期。

## 2. 路由总览

| # | 方法 | 路径 | 用途 | 主要参数 |
|---|---|---|---|---|
| 1 | GET | `/api/health` | 健康检查 | — |
| 2 | GET | `/api/games` | 游戏列表（搜索/筛选/分页） | `q, tag, min_price, max_price, min_score, page, page_size` |
| 3 | GET | `/api/games/{appid}` | 游戏详情 + 标签 | 路径 `appid` |
| 4 | GET | `/api/recommend/similar/{appid}` | 相似推荐 | 路径 `appid`，`top=10` |
| 5 | POST | `/api/recommend/preference` | 偏好推荐 | JSON 请求体 |
| 6 | GET | `/api/analytics/overview` | 市场总览 | — |
| 7 | GET | `/api/analytics/tags` | 热门标签 | `top=20` |
| 8 | GET | `/api/analytics/price` | 价格带分布 | — |
| 9 | GET | `/api/analytics/year` | 按发行年份统计 | — |
| 10 | GET | `/api/analytics/genre` | 按品类统计 | `top=10` |
| 11 | GET | `/api/analytics/positive-rate` | 好评率分布 | — |
| 12 | GET | `/api/analytics/top-games` | 榜单 | `top=10, by=reviews` |
| 13 | GET | `/api/analytics/reviews` | 单款游戏评论口碑（含好评关键词/主题/VADER 一致率） | `appid`（必填） |
| 14 | GET | `/api/analytics/reviews/games` | 有评论的游戏列表 | `limit=100`（1–100） |
| 15 | GET | `/api/predict/{appid}` | 好评率档位预测（含发售前模型 `pre_release`） | 路径 `appid` |
| 16 | GET | `/api/analytics/metacritic` | Metacritic 媒体评分 vs Steam 好评率 | — |
| 17 | GET | `/api/analytics/publishers` | 发行商集中度（CR5/CR10/CR20、HHI） | — |

页面映射：总览页 → 6/7/8/11；详情页 → 3/4；偏好页 → 5（筛选选项可用 7、10）；口碑与预测页 → 13/14/15；市场洞察/报告页 → 16/17。

---

## 3. 基础

### 3.1 `GET /api/health` 健康检查

无参数。返回服务状态与数据库文件是否存在。

```json
{"code": 0, "message": "ok", "data": {"status": "up", "db_exists": true}}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `status` | str | 恒为 `"up"`（进程存活即 up，不探测数据库内容） |
| `db_exists` | bool | `data/steam.db` 文件是否存在 |

---

## 4. 游戏列表与详情

### 4.1 `GET /api/games` 游戏列表

| 参数 | 位置 | 类型 | 默认 | 说明 |
|---|---|---|---|---|
| `q` | query | str | — | 按游戏名模糊搜索（`LIKE %q%`，不区分大小写；`%`、`_`、`\` 已转义为字面量） |
| `tag` | query | str | — | 精确匹配 `game_tags.tag`（**区分大小写**，须用库中真实标签，如 `Rogue-like`、`Action Roguelike`；库中没有精确的 `Roguelike`，传了会返回 0 条） |
| `min_price` | query | float | — | 价格下限（含），美元 |
| `max_price` | query | float | — | 价格上限（含），美元 |
| `min_score` | query | float | — | 好评率下限（含），0–1 小数，如 `0.9` |
| `page` | query | int | `1` | 页码，`<1` 按 1 处理 |
| `page_size` | query | int | `20` | 每页条数，截断到 1–100 |

排序：`reviews_total` 降序、`appid` 升序。`q/tag/价格/好评率` 之间为 AND 关系。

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
       "owners_mid": 150000000, "genres": "Action,Free To Play", "reviews_total": 8815087},
      {"appid": 570, "name": "Dota 2", "developer": "Valve", "publisher": "Valve",
       "positive_rate": 0.8033, "price": 0.0, "release_year": 2013, "ccu": 1088741,
       "owners_mid": 350000000, "genres": "Action,Strategy,Free To Play", "reviews_total": 2844911}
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
     "owners_mid": 7500000, "genres": "Action,Indie,RPG", "reviews_total": 279741}
  ]}
}
```

无结果示例（`GET /api/games?tag=Roguelike&min_score=0.9&max_price=20&page_size=2`，库中无精确 `Roguelike` 标签）：

```json
{"code": 0, "message": "ok", "data": {"total": 0, "page": 1, "page_size": 2, "items": []}}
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
| `owners_mid` | int\|null | 销量区间中值 |
| `genres` | str | 逗号分隔品类 |
| `reviews_total` | int | `positive + negative` |

错误：`page/page_size` 非整数 → 422（统一返回包）。

### 4.2 `GET /api/games/{appid}` 游戏详情

| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| `appid` | path | int | 是 | 非整数 → 422 |

返回 `games` 表整行（全部 26 列，v2.0 起含 8 个新增列）+ `tags`（按 `tag_count` 降序、`tag` 升序，当前 `tag_count` 全为 1 即字母序）+ `reviews_total`。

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
    "tags": ["Action", "Co-op", "Competitive", "Difficult", "FPS", "Fast-Paced", "First-Person",
             "Military", "Moddable", "Multiplayer", "Online Co-Op", "PvP", "Realistic", "Shooter",
             "Strategy", "Tactical", "Team-Based", "Trading", "War", "e-sports"],
    "reviews_total": 8815087
  }
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `positive` / `negative` | int | 全量好评 / 差评数 |
| `positive_rate` | float\|null | `positive/(positive+negative)`，无评论为 `null` |
| `owners_min` / `owners_max` / `owners_mid` | int | 销量区间与中值 |
| `price` / `initial_price` | float | 现价 / 原价（美元） |
| `discount` | int | 折扣百分比（0–100） |
| `average_forever` / `median_forever` | int | 平均 / 中位游玩时长（分钟） |
| `metacritic` | int | Metacritic 媒体均分（0–100）；**`0` 表示无媒体评分**（`GET /api/analytics/metacritic` 仅统计 `metacritic > 0`） |
| `achievements` | int | 成就数量 |
| `windows` / `mac` / `linux` | int | 平台支持标记（`1` 支持 / `0` 不支持） |
| `categories` | str | 逗号分隔的 Steam 分类/功能（含多人、成就、云存档、远程畅玩等） |
| `languages_count` | int | 支持语言数 |
| `required_age` | int | 年龄分级要求（0 表示无限制） |
| `tags` | list[str] | 游戏标签（最多 20 个） |
| `reviews_total` | int | `positive + negative` |

错误：`appid` 不存在 → 404 `{"code": 404, "message": "游戏 999999999 不存在", "data": null}`；`appid` 非整数 → 422。

---

## 5. 推荐

### 5.1 `GET /api/recommend/similar/{appid}` 相似推荐

| 参数 | 位置 | 类型 | 默认 | 说明 |
|---|---|---|---|---|
| `appid` | path | int | — | 目标游戏，不存在 → 404 |
| `top` | query | int | `10` | 返回条数，截断到 1–50；非整数 → 422 |

算法：`game_tags` 的标签做 TF-IDF，游戏间余弦相似度为 `score`；排除自身；按 `score` 降序、`reviews_total` 降序、`appid` 升序。单次调用 < 1 秒（矩阵模块级缓存）。

请求：`GET /api/recommend/similar/730?top=2`

```json
{
  "code": 0, "message": "ok",
  "data": {
    "appid": 730, "name": "Counter-Strike 2",
    "items": [
      {"appid": 240, "name": "Counter-Strike: Source", "score": 0.777,
       "common_tags": ["Action", "Competitive", "Difficult"],
       "shared_tags": ["Action", "Competitive", "Difficult", "FPS", "First-Person"],
       "reason": "共同标签：Action、Competitive、Difficult、FPS、First-Person",
       "positive_rate": 0.9626, "price": 1.99, "release_year": 2004, "genres": "Action"},
      {"appid": 359550, "name": "Tom Clancy's Rainbow Six® Siege X", "score": 0.7329,
       "common_tags": ["Action", "Co-op", "Competitive"],
       "shared_tags": ["Action", "Co-op", "Competitive", "Difficult", "FPS"],
       "reason": "共同标签：Action、Co-op、Competitive、Difficult、FPS",
       "positive_rate": 0.8386, "price": 0.0, "release_year": 2015, "genres": "Action,Free To Play"}
    ]
  }
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `appid` / `name` | int / str | 目标游戏 |
| `items[].appid` / `name` | int / str | 候选游戏 |
| `items[].score` | float | 余弦相似度（0–1，round 4），降序 |
| `items[].common_tags` | list[str] | 共同标签，最多 3 个（按候选游戏 `tag_count` 降序、`tag` 升序，**v2.0 起保留**） |
| `items[].shared_tags` | list[str] | **v2.0 新增**：全部共同标签按标签名升序取最多 5 个（与 `common_tags` 排序规则不同） |
| `items[].reason` | str | **v2.0 变更**：有共同标签时为 `共同标签：A、B、C`（取 `shared_tags`，顿号分隔）；无共同标签时为 `标签相似度较低` |
| `items[].positive_rate` / `price` / `release_year` / `genres` | float\|null / float / int\|null / str | 候选游戏摘要 |

错误：不存在 → 404 `游戏 999999999 不存在`；`top=abc` → 422；模块 import 失败 → 500 `推荐模块未就绪：…`。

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

打分：`score = 0.5 × (命中标签数 / 传入标签数) + 0.3 × positive_rate + 0.2 × log10(owners_mid+1)/log10(max_owners_mid+1)`；`tags` 为空时标签项为 0。排序：`score` 降序、`reviews_total` 降序、`appid` 升序。`total_candidates` 为通过硬过滤的候选总数（截断前）。v2.0 起每个 item 返回 `score_breakdown`，三项为**加权后贡献**，满足 `tag_match + positive_rate + owners ≈ score`（各项先 round 4 再加和，允许 ±0.0001 误差）。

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
       "reason": "匹配标签：Indie；好评率 98%；约 3500 万份销量",
       "positive_rate": 0.9844, "price": 8.99, "release_year": 2016,
       "genres": "Indie,RPG,Simulation", "owners_mid": 35000000},
      {"appid": 431960, "name": "Wallpaper Engine", "score": 0.7207,
       "score_breakdown": {"tag_match": 0.25, "positive_rate": 0.2941, "owners": 0.1766},
       "matched_tags": ["Indie"],
       "reason": "匹配标签：Indie；好评率 98%；约 3500 万份销量",
       "positive_rate": 0.9804, "price": 3.99, "release_year": 2018,
       "genres": "Casual,Indie,Animation & Modeling,Design & Illustration,Photo Editing,Utilities",
       "owners_mid": 35000000}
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
     "matched_tags": [], "reason": "好评率 98%；约 7500 万份销量",
     "positive_rate": 0.9754, "price": 1.99, "release_year": 2009, "genres": "Action",
     "owners_mid": 75000000}
  ]}
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `total_candidates` | int | 通过硬过滤的候选数（截断前） |
| `items[].score` | float | 0–1 打分，降序 |
| `items[].score_breakdown` | `{"tag_match": float, "positive_rate": float, "owners": float}` | **v2.0 新增**：三项加权贡献（`0.5×tag_ratio` / `0.3×positive_rate` / `0.2×owners_norm`），和 ≈ `score` |
| `items[].matched_tags` | list[str] | 命中的标签（空数组表示无标签命中） |
| `items[].reason` | str | 中文理由：`匹配标签：A / B；好评率 98%；约 3500 万份销量`（无命中标签时省略第一段） |
| `items[].owners_mid` | int\|null | 销量区间中值 |

错误：`top=500` → 422 `参数错误：top: Input should be less than or equal to 100`；`min_positive_rate=2` → 422 `参数错误：min_positive_rate: Input should be less than or equal to 1`；`price_min=-1` → 422；请求体缺失 → 422；模块未就绪 → 500。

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
| `top` | query | int | `20` | 返回条数，截断到 1–100 |

排序：`games` 降序、`tag` 升序。`tag_count` 全为 1，因此以“覆盖游戏数”衡量热度。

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
| `avg_owners_mid` | float\|null | 平均销量中值 |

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
     "release_year": 2012, "ccu": 1013936, "reviews_total": 8815087, "owners_mid": 150000000},
    {"appid": 570, "name": "Dota 2", "positive_rate": 0.8033, "price": 0.0,
     "release_year": 2013, "ccu": 1088741, "reviews_total": 2844911, "owners_mid": 350000000}
  ]
}
```

请求：`GET /api/analytics/top-games?top=2&by=positive_rate`

```json
{
  "code": 0, "message": "ok",
  "data": [
    {"appid": 2179170, "name": "A Tower Full of Cats", "positive_rate": 0.9949, "price": 3.59,
     "release_year": 2024, "ccu": 2, "reviews_total": 1969, "owners_mid": 35000},
    {"appid": 2795000, "name": "The WereCleaner", "positive_rate": 0.9944, "price": 0.0,
     "release_year": 2024, "ccu": 33, "reviews_total": 10119, "owners_mid": 350000}
  ]
}
```

请求：`GET /api/analytics/top-games?top=2&by=ccu`

```json
{
  "code": 0, "message": "ok",
  "data": [
    {"appid": 570, "name": "Dota 2", "positive_rate": 0.8033, "price": 0.0,
     "release_year": 2013, "ccu": 1088741, "reviews_total": 2844911, "owners_mid": 350000000},
    {"appid": 730, "name": "Counter-Strike 2", "positive_rate": 0.8669, "price": 0.0,
     "release_year": 2012, "ccu": 1013936, "reviews_total": 8815087, "owners_mid": 150000000}
  ]
}
```

错误：`GET /api/analytics/top-games?by=bad` →

```json
{"code": 422, "message": "by 只能是 reviews / positive_rate / ccu", "data": null}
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

错误：缺 `appid` → 422；`appid=abc` → 422 `参数错误：appid: Input should be a valid integer, unable to parse string as an integer`；`appid=999999999` → 404 `游戏 999999999 不存在`。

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

默认（`GET /api/analytics/reviews/games`，不传 `limit`）返回全部 **100** 条，首尾示例：`{"appid": 10, "name": "Counter-Strike", "reviews": 500, "positive_rate": 0.9743}` … `{"appid": 417860, "name": "Emily is Away", "reviews": 500, "positive_rate": 0.886}`（每款 500 条评论，按 appid 升序）。

| 字段 | 类型 | 说明 |
|---|---|---|
| `appid` | int | Steam AppID |
| `name` | str | 游戏名 |
| `reviews` | int | `reviews` 表中的评论条数 |
| `positive_rate` | float\|null | `games.positive_rate`（全量好评率） |

错误：`limit=abc` → 422；无（不依赖 `review_summary`，D1 未跑也可用）。

---

## 8. 好评率预测

### 8.1 `GET /api/predict/{appid}` 好评率档位预测

| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| `appid` | path | int | 是 | 非整数 → 422；不存在 → 404 |

模型：LightGBM 二分类，目标 `y = 1 if positive_rate >= 0.8 else 0`；76 维特征（价格/折扣/游玩时长/在线人数/销量/发行年份/名称长度 + genres 多热前 15 + tags 多热前 50），不使用 `positive`/`negative`/`positive_rate` 及其派生（防泄漏）。5 折 CV AUC 0.8137 / F1 0.8639，留出 AUC 0.8247 / F1 0.8630。

**v2.0 新增 `pre_release`**：仅使用**发售前可得信息**（价格/类型/标签/发行年份/成就/平台/分类/语言数/年龄分级 + 开发商历史口碑等）训练的 LightGBM 模型（`data/processed/model_pre_release.joblib`），与全特征模型并列返回、互不影响。全特征模型文件缺失 → 500 `模型未训练：…`；仅发售前模型文件缺失时 `pre_release` 为 `null`（不报 500）。

请求：`GET /api/predict/105600`

```json
{
  "code": 0, "message": "ok",
  "data": {
    "appid": 105600, "name": "Terraria",
    "probability": 0.9944, "threshold": 0.8, "label": "高口碑", "predicted_class": 1,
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
      "probability": 0.9677, "threshold": 0.8, "label": "高口碑", "predicted_class": 1
    }
  }
}
```

另一例：`GET /api/predict/730` → 全特征 `probability: 0.8933, label: "高口碑", predicted_class: 1`；`pre_release: {"appid": 730, "name": "Counter-Strike 2", "probability": 0.9604, "threshold": 0.8, "label": "高口碑", "predicted_class": 1}`（`feature_importance` 为全局重要性前 10，对所有游戏相同）。

| 字段 | 类型 | 说明 |
|---|---|---|
| `appid` / `name` | int / str | 游戏 |
| `probability` | float | 全特征模型预测为“高口碑”（`positive_rate ≥ 0.8`）的概率，0–1，round 4 |
| `threshold` | float | 正类阈值，恒为 `0.8`（对应好评率 80%） |
| `label` | str | `probability >= 0.5` → `"高口碑"`，否则 `"一般"` |
| `predicted_class` | int | `1`（高口碑）/ `0`（一般） |
| `feature_importance` | list | 模型全局特征重要性前 10：`{"feature": str, "importance": float}`（归一化和为 1，降序；对同一模型所有游戏相同） |
| `pre_release` | object\|null | **v2.0 新增**：发售前模型预测结果，字段 `appid`/`name`/`probability`/`threshold`/`label`/`predicted_class`（含义同上，但只依赖发售前特征；不含 `feature_importance`）；模型文件缺失时为 `null` |

错误：`appid` 不存在 → 404 `游戏 999999999 不存在`；`appid=abc` → 422；模型文件缺失 → 500 `模型未训练：…`（先跑 `python -m src.model.train`）；模块未就绪 → 500 `模型模块未就绪：…`。

---

## 9. 调用示例

```bash
# 健康检查
curl http://127.0.0.1:8000/api/health

# 搜索 + 筛选 + 分页
curl "http://127.0.0.1:8000/api/games?q=hades&min_score=0.9&page_size=5"

# 相似推荐
curl "http://127.0.0.1:8000/api/recommend/similar/730?top=10"

# 偏好推荐
curl -X POST http://127.0.0.1:8000/api/recommend/preference \
  -H "Content-Type: application/json" \
  -d '{"tags":["Rogue-like","Indie"],"price_max":30,"min_positive_rate":0.85,"top":10}'

# 口碑与预测
curl "http://127.0.0.1:8000/api/analytics/reviews?appid=105600"
curl "http://127.0.0.1:8000/api/analytics/reviews/games?limit=100"
curl "http://127.0.0.1:8000/api/predict/730"

# 市场洞察（v2.0 新增）
curl "http://127.0.0.1:8000/api/analytics/metacritic"
curl "http://127.0.0.1:8000/api/analytics/publishers"
```

Python（httpx）：

```python
import httpx

r = httpx.get("http://127.0.0.1:8000/api/analytics/overview", timeout=10)
body = r.json()
assert body["code"] == 0
print(body["data"]["total_games"], body["data"]["avg_positive_rate"])
```

前端（Vue3 + axios）统一判断：HTTP 200 且 `code === 0` 为成功；`code === 404` 提示“游戏不存在”；`code === 422` 展示 `message`；`code === 500` 提示服务未就绪/模型未训练。

## 10. 变更记录

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-12-23 | v1.0 | 初版：14 条路由（health / games / similar / preference / overview / tags / price / year / genre / positive-rate / top-games / reviews / predict） |
| 2026-12-23 | v1.1 | ① `/api/analytics/reviews` 新增 `length_distribution`（4 档），`trend` 恒为 `[]`（`date='all'` 不作趋势返回）；② 新增 `/api/analytics/reviews/games`（有评论的 30 款）；③ 422 统一为 `{code, message, data}` 返回包（全局 `RequestValidationError` 处理器）；共 15 条路由 |
| 2026-12-24 | v2.0 | ① 新增 `GET /api/analytics/metacritic`（媒体评分 vs 好评率）与 `GET /api/analytics/publishers`（发行商集中度），共 17 条路由；② `games` 新增 8 列（metacritic/achievements/windows/mac/linux/categories/languages_count/required_age），详情自动返回；③ `/api/analytics/reviews` 新增 `positive_keywords`、`topics`（K=10）、`vader_agreement`；④ `/api/analytics/reviews/games` 扩至 100 款并新增 `limit`（1–100）；⑤ `/api/predict/{appid}` 新增 `pre_release` 发售前模型预测；⑥ 相似推荐新增 `shared_tags`、`reason` 文案改为顿号且无共同标签为“标签相似度较低”；⑦ 偏好推荐新增 `score_breakdown`；数据规模 reviews 50,000 条 / 100 款 |
