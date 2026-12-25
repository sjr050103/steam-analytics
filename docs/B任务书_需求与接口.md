# B 任务书：需求清单 + 接口速查（给 B 的入口文档）

> 更新：2026-12-24（下午 v3 追加）｜ 适用：B（前端 / 评论分析 / 测试 / 部署 / PPT）｜ 口径：v3（100 款 / 50,000 条评论 / 19 路由 / games v3 新 5 列）
> 本文是**入口**：第 1–5 节看这一份就够开工；需要完整响应示例查 `docs/API文档.md`，需要数据表与口径细节查 `docs/B交接_评论与接口.md`，v3 逐项变更与自检见 `docs/B联动清单_1224.md` 的“v3 追加”章节。
> 协作红线：先 `git pull origin main`；你在 `b/xxx` 分支上开发；**不要改 `src/`、`scripts/`、`data/` 与 A 的文档**；不要 push 到 main，由 A 合并。
>
> **2026-12-25 更新**：接口口径跟进 `docs/API文档.md` v3.7 / `docs/接口契约.md` v3.7（2026-12-25，见 §2 的「v3.6 四条口径」与「v3.7 图片字段」）；自动化测试现状 **341 passed**（约 48s；12-24 为 202，A 侧 v3.6 四条口径 + 代码复核共新增 129 条 → 331，v3.7 图片字段再新增 10 条 → 341）。下方 2026-12-24 的时点记录保留原样。

---

## 0. 12-24（v3）A 侧已经交付了什么

> 12-24 下午 A 侧完成 v3 升级（在 v2 上继续只加不改）：路由 17 → 19 条、统一错误包覆盖 404/405/500、games 新增 v3 5 列、偏好推荐 `reason` 文案修正为“玩家拥有”。旧字段一个没删，B 已有代码不改也不会崩。

| 交付物 | 位置 | 状态 |
|---|---|---|
| 数据：games 5000 / game_tags 95130（462 标签）/ reviews 50000（100 款 × 500）/ review_summary 100 | `data/steam.db` | 已入库，`scripts/validate.py` 30 项全 PASS（支持 `--strict`）；games 共 31 列：v2 新增 8 列（metacritic、achievements、windows、mac、linux、categories、languages_count、required_age）+ **v3 新增 5 列（about_the_game、website、dlc_count、uses_ai、ai_disclosure）**；review_summary 新增 positive_keywords、topics |
| 评论分析（VADER + TF-IDF 正/负词 + 长度分桶 + K=10 主题聚类 + VADER 一致率校验） | `scripts/analyze_reviews_baseline.py`、`scripts/review_quality_report.py` | 已跑，`review_summary` 100 行（`date='all'`）；VADER 严格一致率 0.7401 / 宽松 0.7521 |
| 全部业务模块（市场指标 + 媒体评分/发行商集中度 / AI 披露与 DLC 结构 / 可解释相似推荐 / 可解释偏好推荐 / LightGBM 全特征 + 发售前双模型） | `src/analysis/`、`src/recommend/`、`src/model/` | 可用；分析接口服务端有缓存（warm <1ms） |
| **19 条** FastAPI 路由（新增 `/api/analytics/ai`、`/api/analytics/reviews/samples`） | `src/api/main.py`（`version=0.3.0`） | 已冻结，`uvicorn src.api.main:app --port 8000` 可起；未匹配路由 404 / 方法不允许 405 / 未捕获异常 500 也走统一返回包 `{code,message,data}` |
| 自动化测试 **341 条** | `tests/` | `python -m pytest tests -q` → **341 passed**（约 48 秒；2026-12-25 重跑；12-24 为 202，A 侧 v3.6 四条口径 + 代码复核共新增 129 条 → 331，v3.7 图片字段再新增 10 条 → 341；含真实 uvicorn e2e，1 条无关第三方 StarletteDeprecationWarning） |
| 模型与指标 | `data/processed/model_positive_rate.joblib`、`model_pre_release.joblib`、`model_metrics.json`、`model_calibration.json` | 全特征 76 维：CV AUC 0.8137 / 留出 AUC 0.8247；发售前 90 维：CV AUC 0.8048 / 时间外 AUC 0.7882；概率校准（Brier/ECE/可靠性分箱）见 `model_calibration.json` 与 `docs/模型评估.md` §7 |
| 市场/推荐评估产物 | `data/processed/market_v3.json`、`recommend_eval_v3.json`、`market_extra.json`、`recommend_eval.json` | 数据包内 `processed` 共 13 个运行产物（仓库 `data/processed/` 现有 19 JSON + 2 joblib，其中 6 个 `exp_*.json` 与 `api_bench.json`、`model_error_analysis.json` 不打包）；`market_v3.json` 为 `/api/analytics/ai` 的静态同源数据 |
| 数据 | **已在 Git 仓库内**（v1.2，2026-12-24 起）：`data/steam.db` + `data/processed/` | 直接 `git pull` 即得，**不需要再解压数据包**；`data/raw/` 原始抓取数据仍在仓库外（可用采集脚本重生成）；历史包 `B数据包_steam数据与模型_v3.zip` 仅作离线备份 |
| 文档包 | `docs/API文档.md`（v3.7，2026-12-25）、`docs/模型评估.md`（含 §7 概率校准、§11–§15 实验、错误分析与回归/三档对照）、`docs/推荐评估.md`、`docs/评论数据质量.md`、`docs/实时性对比.md`、`docs/需求底稿.md`(v1.3)、`docs/接口契约.md`（v3.7，2026-12-25）、`docs/B交接_评论与接口.md`、`docs/B联动清单_1224.md` | 已完成（接口实现以 `src/api/main.py` 为准） |
| 新增脚本（A 侧，B 不需要跑，供查阅） | `scripts/analyze_market_v3.py`、`scripts/bench_market.py`、`scripts/eval_model_calibration.py`、`scripts/eval_recommend_quality.py` | 已跑通，产物见 `data/processed/` |

**一句话**：后端和数据都已就绪并冻结，你可以直接照本文和 `docs/API文档.md` 开工，不需要等 A；v3 新增能力全部是可选增强（见 §1 的 P2），不影响原有验收。

---

## 1. 你要交付什么（需求清单）

| 编号 | 任务 | 具体做法 | 验收标准 | 优先级 |
|---|---|---|---|---|
| B1 | 评论分析（确认/改进） | 直接跑 `scripts/analyze_reviews_baseline.py`，或在其基础上改（必须保持 `review_summary` 字段语义，见 `docs/B交接_评论与接口.md` §3） | `review_summary` 100 行、`date='all'`；`GET /api/analytics/reviews?appid=105600` 的 `avg_sentiment_score`、`top_keywords`、`positive_keywords`、`topics` 非空；`validate.py` 全 PASS | P1（baseline 已可用，可不改） |
| B2 | Vue3 + ECharts 四页看板 | 总览 / 详情 / 偏好 / 口碑与预测，字段映射见 §3；封装 fetch 处理 `{code,message,data}` 与 404/422/500 | 四页本地可打开；三条核心流程走通：①总览→榜单→详情→相似推荐 ②偏好筛选→推荐结果 ③详情→口碑与预测 | **P0** |
| B3 | UI / e2e 测试 | Playwright 或等价工具，覆盖四页加载 + 三条核心流程 + 404 空态 + `trend=[]` 空状态 | 测试可重复运行、不写库、全部通过 | P1 |
| B4 | Docker 本地启动 | 前端构建 + FastAPI（`uvicorn src.api.main:app --host 0.0.0.0 --port 8000`），打包/挂载 `data/steam.db` 与 `data/processed/model_positive_rate.joblib`；注意 `src/api/main.py` 用相对仓库根的 `ROOT` 定位 db 与模型 | `docker compose up` 后四页与接口都可访问 | P1 |
| B5 | PPT 审核 | AI 出初稿后两人审；数字只引用 `docs/评论数据质量.md`、`docs/模型评估.md`、`docs/实时性对比.md`、`docs/推荐评估.md` | 数字与文档一致；不出现"刷评/水军"等措辞 | P0 |

**B 侧可选增强（v3，均为 P2，不强制、不影响现有验收）**：

| 编号 | 可选增强 | 具体做法 | 优先级 |
|---|---|---|---|
| B6 | 详情页展示简介 / 官网 / DLC / AI 披露 | `GET /api/games/{appid}` 新字段：`about_the_game`（简介纯文本，99.5% 有值）、`website`（79% 有值，空串不显示）、`dlc_count`、`uses_ai`（0/1）、`ai_disclosure`（仅 `uses_ai=1` 有文本）；`categories_list` 可直接做标签 | 可选 P2 |
| B7 | 总览页 AI 披露卡片 | `GET /api/analytics/ai` 的 `ai_disclosure`：109/5000=2.18%、披露组 vs 未披露组好评率、`by_year` / `by_genre` / `disclosed_games`；注意口径红线（相关不等于因果、2025/2026 样本少） | 可选 P2（后端 FR10 已实现，指前端展示可选） |
| B8 | 口碑页评论样本 | `GET /api/analytics/reviews/samples?appid=&n=3`：好评/差评各最多 n 条（1–10），用于“真实评论摘录”卡片；无评论游戏返回 200 空数组，展示空态 | 可选 P2（后端 FR11 已实现，指前端展示可选） |

**时间节点**：周日 12:00 代码冻结、18:00 提交代码 + PPT（报告可后补几天）。
**建议节奏**：今晚/明早先跑通接口 + 搭 B2 骨架；周五四页成型；周六 B3/B4 + 联调；周日 B5 + 冻结。

---

## 2. 接口速查（19 条，已冻结）

**统一返回**：`{"code": 0, "message": "ok", "data": ...}`（响应头 `Content-Type: application/json; charset=utf-8`）；错误也统一为 `{"code": <非0>, "message": "...", "data": null}`，**HTTP 状态码与 `code` 一致**：业务错误 404（游戏不存在）、参数错误 422、服务端 500；**未匹配路由 404**（`接口不存在：GET /api/nope`）、**方法不允许 405**（`方法不允许：PUT /api/health`）、**未捕获异常 500**（`服务内部错误：TypeError`）也走同一返回包，不再出现 FastAPI 默认的 `{"detail": ...}`。前端 fetch 封装统一按 `body.code` 处理即可，`message` 可直接展示。

| # | 方法 | 路径 | 用途 | 主要参数 |
|---|---|---|---|---|
| 1 | GET | `/api/health` | 健康检查（含 `version`、模型/库存在、评论数） | — |
| 2 | GET | `/api/games` | 列表（搜索/筛选/排序/分页） | `q, tag, developer, publisher, uses_ai, has_dlc, min_metacritic, min_price, max_price, min_score, sort=reviews\|positive_rate\|price\|release_year\|ccu, order=asc\|desc, page, page_size`（**v3.1 新增 `publisher`/`uses_ai`/`has_dlc`/`min_metacritic`**） |
| 3 | GET | `/api/games/{appid}` | 游戏详情 + 标签 + v3 简介/官网/DLC/AI 字段 | 路径 `appid` |
| 4 | GET | `/api/recommend/similar/{appid}` | 相似推荐（**v3.2 可选多样性重排**） | 路径 `appid`，`top=10`（≤50），`diversify=false`（true 时 MMR 重排，λ=0.7） |
| 5 | POST | `/api/recommend/preference` | 偏好推荐（`reason` 文案为“玩家拥有”） | JSON 体：`tags[], price_min, price_max, min_positive_rate, free_only, top` |
| 6 | GET | `/api/analytics/overview` | 市场总览 | — |
| 7 | GET | `/api/analytics/tags` | 热门标签 | `top=20` |
| 8 | GET | `/api/analytics/price` | 价格带分布（7 档固定） | — |
| 9 | GET | `/api/analytics/year` | 按发行年份 | — |
| 10 | GET | `/api/analytics/genre` | 按品类统计 | `top=10` |
| 11 | GET | `/api/analytics/positive-rate` | 好评率分布（5 档固定） | — |
| 12 | GET | `/api/analytics/top-games` | 榜单 | `top=10, by=reviews\|positive_rate\|ccu` |
| 13 | GET | `/api/analytics/reviews` | 单款评论口碑（含正/负关键词、主题、VADER 一致率） | `appid`（必填，须在有评论的 100 款内） |
| 14 | GET | `/api/analytics/reviews/games` | 有评论的 100 款列表 | `limit=100`（1–100） |
| 15 | GET | `/api/predict/{appid}` | 好评率档位预测（全特征 + `pre_release` 发售前模型） | 路径 `appid` |
| 16 | GET | `/api/analytics/metacritic` | Metacritic 媒体评分 vs 玩家好评率 | — |
| 17 | GET | `/api/analytics/publishers` | 发行商评论量集中度 | — |
| 18 | GET | **`/api/analytics/ai`**（v3 新增） | AI 使用披露 + DLC 结构 + 详情字段覆盖度 | — |
| 19 | GET | **`/api/analytics/reviews/samples`**（v3 新增） | 单款游戏好评/差评代表性评论样本 | `appid`（必填），`n=3`（1–10） |

> 校验要点：`/api/games` 的 `sort`/`order` 非法值、`min_price<0`/`max_price<0`/`min_price>max_price`/`min_score∉[0,1]`/`min_metacritic∉[0,100]` 均返回 422；`POST /api/recommend/preference` 的 `price_min > price_max` 也返回 422（原 200 空结果）；`/api/recommend/similar` 的 `diversify=abc` 返回 422。**v3.5 新增边界（已修复）**：`min_price`/`max_price` 或偏好 `price_min`/`price_max`/`min_positive_rate` 为 `inf`/`NaN` → 422；`q/tag/developer/publisher` 含 NUL → 422；偏好 `tags` 非空但全为空白 → 422；`/api/games` 的 `page` 极大（`OFFSET` 越界）→ 200 空 `items`（原 500）。
>
> **v3.6（2026-12-25）四条口径**：① `/api/analytics/tags` 的 `top` 上限 100→500（静默收敛 1–500、默认 20 不变；全库 462 个标签，`top=500` 可一次取全，`top=100` 仍返回 100 条）；② `/api/predict/{appid}` 顶层与 `pre_release` 各新增 `decision_threshold: 0.5`（在 `threshold` 之后；`predicted_class`/`label` 按 `probability >= decision_threshold` 判定，`threshold: 0.8` 仍为正类定义、不是判档阈值）；③ 422 的 `message` 全中文：`参数错误：` + 中文原因，多条用 `；` 连接（如 `参数错误：游戏编号必须是整数`；整数参数传小数 → `必须是整数（不能带小数）`；非对象请求体 → `请求体必须是对象（JSON 对象）`），不再出现英文 Pydantic 描述；④ `achievements` 为成就数原值整数（不是 0/1 标记，如 730=1、240=147）、`required_age` 0=未设年龄限制（4,359/5,000）。完整示例见 `docs/API文档.md` v3.6。
>
> **v3.7（2026-12-25）图片字段**：5 条路由的条目末尾新增 `header_image`（string\|null，Steam 封面 URL）：`/api/games`（`items[i]`）、`/api/games/{appid}`（`data`）、`/api/analytics/top-games`（`data[i]`）、`/api/recommend/similar/{appid}`（`items[i]`）、`/api/recommend/preference`（`items[i]`）；`/api/games/{appid}` 末尾另新增 `screenshots`（string[]，0–3 张，可能为 `[]`，在 `header_image` 之后）。图片是 Steam CDN 直链（`data/game_media.json`，不落库、不代理），前端直接 `<img :src="it.header_image" loading="lazy">`；**缺封面 4 款**（91700 / 203290 / 210770 / 461430 → `null`，截图仍返回）需前端占位；`game_media.json` 缺失时统一 `null`/`[]`、接口不报错。旧字段与顺序均未变。完整示例见 `docs/API文档.md` v3.7（§1.5、§4.1、§4.2）。
>
> **v3.1/v3.2 可选增强（不强制，现有页面不改也能跑）**：① `/api/games` 新增 `publisher`（模糊）、`uses_ai`、`has_dlc`、`min_metacritic` 四个筛选，可用于“AI 披露游戏列表”“高媒评分游戏”“DLC 游戏”等筛选；② `/api/recommend/similar/{appid}?diversify=true` 返回 MMR 多样性重排后的推荐（响应多 `diversify: true, lambda: 0.7`，items 的 `score` 不再降序）；③ `/docs`（Swagger UI）已补齐中文 tags/summary/description，可直接演示接口。

### 2.1 关键响应样例（真实返回，截取）

```jsonc
// 6) GET /api/analytics/overview
{"code":0,"message":"ok","data":{"total_games":5000,"total_tags":462,"avg_positive_rate":0.8429,
 "avg_price":8.69,"avg_playtime_minutes":1481.83,"free_games":725,"paid_games":4275,"year_min":1997,"year_max":2026,"top_genres":[...]}}

// 7) GET /api/analytics/tags?top=3
{"data":[{"tag":"Singleplayer","games":4071,"avg_positive_rate":0.8472},
         {"tag":"Action","games":2977,"avg_positive_rate":0.8309},
         {"tag":"Adventure","games":2781,"avg_positive_rate":0.8448}]}

// 8) GET /api/analytics/price
{"data":[{"band":"免费","games":725,"avg_positive_rate":0.8002,"avg_owners_mid":3882124.14},
         {"band":"$0-4.99","games":1838,"avg_positive_rate":0.8525,...}, ... 共 7 档]}

// 11) GET /api/analytics/positive-rate
{"data":[{"bucket":"0-20%","games":5},{"bucket":"20-40%","games":30},{"bucket":"40-60%","games":207},
         {"bucket":"60-80%","games":1144},{"bucket":"80-100%","games":3614}]}

// 12) GET /api/analytics/top-games?top=2&by=reviews
{"data":[{"appid":730,"name":"Counter-Strike 2","positive_rate":0.8669,"price":0.0,"release_year":2012,
          "ccu":1013936,"reviews_total":8815087,"owners_mid":150000000,
          "header_image":"https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/730/header.jpg?t=1749053861"}, ...]}

// 1) GET /api/health（v3 新增 version / model_exists / pre_release_model_exists / reviews）
{"data":{"status":"up","version":"0.3.0","db_exists":true,"model_exists":true,"pre_release_model_exists":true,"reviews":50000}}
// 若 db 或全特征模型缺失，status 为 "degraded"

// 3) GET /api/games/730（含 v2 8 列 + v3 5 列 + categories_list）
{"data":{"appid":730,"name":"Counter-Strike 2","developer":"Valve","publisher":"Valve",
 "positive":7642084,"negative":1173003,"positive_rate":0.8669,"owners_min":100000000,"owners_max":200000000,
 "price":0.0,"release_year":2012,"genres":"Action,Free To Play",
 "metacritic":0,"achievements":1,"windows":1,"mac":0,"linux":1,"categories":"Multi-player,...","languages_count":29,"required_age":0,
 "about_the_game":"For over two decades, Counter-Strike has offered an elite competitive experience...",
 "website":"http://counter-strike.net/","dlc_count":1,"uses_ai":0,"ai_disclosure":"",
 "categories_list":["Multi-player","Cross-Platform Multiplayer","Steam Trading Cards", ...],
 "tags":["Action","FPS",...],"reviews_total":8815087,
 "header_image":"https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/730/header.jpg?t=1749053861",
 "screenshots":["https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/730/ss_796601d9d67faf53486eeb26d0724347cea67ddc.1920x1080.jpg?t=1749053861", ... 共 3 张]}}

// 4) GET /api/recommend/similar/730?top=2（每项新增 shared_tags、reason）
{"data":{"appid":730,"name":"Counter-Strike 2","items":[
  {"appid":240,"name":"Counter-Strike: Source","score":0.777,"common_tags":["Action","Competitive","Difficult"],
   "shared_tags":["Action","Competitive","Difficult","FPS","First-Person"],
   "reason":"共同标签：Action、Competitive、Difficult、FPS、First-Person",
   "positive_rate":0.9626,"price":1.99,"release_year":2004,"genres":"Action",
   "header_image":"https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/240/header.jpg?t=1745368575"}, ...]}}

// 5) POST /api/recommend/preference  body: {"tags":["Action"],"price_max":20,"top":2}（每项新增 score_breakdown）
{"data":{"total_candidates":2701,"items":[
  {"appid":550,"name":"Left 4 Dead 2","score":0.977,
   "score_breakdown":{"tag_match":0.5,"positive_rate":0.2926,"owners":0.1843},"matched_tags":["Action"],
   "reason":"匹配标签：Action；好评率 98%；约 7500 万玩家拥有","positive_rate":0.9754,"price":1.99,"release_year":2009,"genres":"Action","owners_mid":75000000,
   "header_image":"https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/550/header.jpg?t=1745368562"}, ...]}}
// 注：owners_mid 是玩家拥有量不是销量；文案为“约 N 万玩家拥有 / 约 N 玩家拥有 / 拥有量未知”

// 13) GET /api/analytics/reviews?appid=105600（新增 positive_keywords / topics / vader_agreement）
{"data":{"appid":105600,"name":"Terraria",
 "sentiment_distribution":{"positive":487,"negative":13},
 "avg_sentiment_score":0.5272,
 "trend":[],
 "top_keywords":[{"keyword":"game","count":1},{"keyword":"play","count":1}, ... 共 10 个],
 "positive_keywords":["game","fun","minecraft","terraria","like","good","play","great","best","hours"],
 "topics":[{"topic_id":1,"name":"Bug与崩溃","share":0.3847,"top_words":[...]},
           {"topic_id":3,"name":"运行与联机","share":0.3846,"top_words":[...]}, ... 共 10 个主题],
 "vader_agreement":{"n":50000,"strict_accuracy":0.7401,"lenient_accuracy":0.7521,"note":"..."},
 "length_distribution":[{"bucket":"<50字","reviews":119,"positive_rate":...},
                        {"bucket":"50-149字",...},{"bucket":"150-499字",...},{"bucket":"500字+",...}]}}

// 14) GET /api/analytics/reviews/games?limit=100
{"data":[{"appid":550,"name":"Left 4 Dead 2","reviews":500,"positive_rate":0.9754}, ... 共 100 条（limit 可调，上限 100）]}

// 15) GET /api/predict/730（新增 pre_release 发售前模型对象）
{"data":{"appid":730,"name":"Counter-Strike 2","probability":0.8933,"threshold":0.8,
 "label":"高口碑","predicted_class":1,
 "feature_importance":[{"feature":"average_forever","importance":0.4591}, ... 归一化后 top 列表],
 "pre_release":{"appid":730,"name":"Counter-Strike 2","probability":0.9604,"threshold":0.8,
                "label":"高口碑","predicted_class":1}}}

// 16) GET /api/analytics/metacritic
{"data":{"n":1930,"coverage_rate":0.386,"pearson":0.5209,"spearman":0.4926,
 "mean_abs_diff_pp":10.4109,"median_abs_diff_pp":9.56,
 "buckets":[{"metacritic_band":"<60","n":64,"avg_positive_rate":0.6655}, ... 共 5 档],
 "top_divergences":[{"appid":47700,"name":"Command & Conquer™ 4 Tiberian Twilight","metacritic":64,"positive_rate":0.1667,"diff_pp":-47.33},
                    {"appid":375950,"name":"Viridi","metacritic":46,"positive_rate":0.9199,"diff_pp":45.99},
                    {"appid":388090,"name":"Five Nights at Freddy's 4","metacritic":51,"positive_rate":0.9334,"diff_pp":42.34}, ... 前 10]}}

// 17) GET /api/analytics/publishers
{"data":{"total_publishers":2369,"total_reviews":137764372,
 "top_publishers":[{"publisher":"Valve","games":35,"reviews":17187983,"share":0.1248},
                   {"publisher":"Ubisoft","games":93,"reviews":5480346,"share":0.0398},
                   {"publisher":"Electronic Arts","games":84,"reviews":4619988,"share":0.0335}, ... 前 20],
 "cr5":0.245,"cr10":0.3233,"cr20":0.4179,"hhi":228.2}}

// 18) GET /api/analytics/ai（v3 新增；data 含 ai_disclosure / dlc / detail_coverage）
{"data":{
 "ai_disclosure":{"total_games":5000,"disclosed":109,"share":0.0218,
   "review_rate":{"disclosed":{"n":109,"avg_positive_rate":0.8066,"median_positive_rate":0.8262,"avg_price":10.88},
                  "not_disclosed":{"n":4891,"avg_positive_rate":0.8437,"median_positive_rate":0.8761,"avg_price":8.65}},
   "by_year":[{"year":2023,"games":387,"disclosed":11,"share":0.0284},
              {"year":2024,"games":418,"disclosed":26,"share":0.0622},
              {"year":2025,"games":194,"disclosed":16,"share":0.0825},
              {"year":2026,"games":14,"disclosed":2,"share":0.1429}, ... 1997–2026 每年],
   "by_genre":[{"genre":"Indie","games":2670,"disclosed":57,"share":0.0213},
               {"genre":"Early Access","games":279,"disclosed":30,"share":0.1075}, ... 前 10],
   "disclosed_games":[{"appid":578080,"name":"PUBG: BATTLEGROUNDS","release_year":2017,"positive_rate":0.6054,
                       "ai_disclosure":"Our team uses AI tools to help develop some in-game content."}, ... 前 10]},
 "dlc":{"total_games":5000,"total_dlc":26257,"mean":5.25,"median":1.0,"max":1066,"games_with_dlc":2907,
   "buckets":[{"bucket":"0","games":2093,"avg_positive_rate":0.8381,"avg_price":7.07,"avg_owners_mid":1347568.08},
              {"bucket":"1-2","games":1660,"avg_positive_rate":0.8633,"avg_price":8.87,"avg_owners_mid":1638271.08},
              {"bucket":"3-5","games":561,"avg_positive_rate":0.8329,"avg_price":9.9,"avg_owners_mid":1523859.18},
              {"bucket":"6-20","games":507,"avg_positive_rate":0.8167,"avg_price":11.94,"avg_owners_mid":2223905.33},
              {"bucket":"21+","games":179,"avg_positive_rate":0.8155,"avg_price":13.09,"avg_owners_mid":3904972.07}]},
 "detail_coverage":{"total_games":5000,"about_non_empty":4973,"website_non_empty":3956,"ai_disclosure_non_empty":109,
                    "about_coverage":0.9946,"website_coverage":0.7912}}}

// 19) GET /api/analytics/reviews/samples?appid=105600&n=2（v3 新增；n 1–10，优先 80–400 字符短评，text ≤500 字符）
{"data":{"appid":105600,"name":"Terraria","positive_total":487,"negative_total":13,
 "positive":[{"review_id":"ev_105600_01f411f97e750670",
              "text":"Get minecraft add some awesome bosses a lot of custization a lot of rpg elements and tons of awesome loot and you get this amazing game, get some friends on a server and slay all the enemies 10/10 would play forever.",
              "voted_up":true}, ... 最多 n 条],
 "negative":[{"review_id":"ev_105600_0348b3665b133413",
              "text":"MY TERRARIA ISNT WORKING ALL IT SAYS IS Please Launch Game From Your Steam Client SOMEONE HELP ME!",
              "voted_up":false}, ... 最多 n 条]}}
// 无评论游戏（如 730）返回 HTTP 200：{"appid":730,"name":"Counter-Strike 2","positive_total":0,"negative_total":0,"positive":[],"negative":[]}

// 错误示例（统一返回包，HTTP 状态码与 code 一致）
GET /api/games/999999999 → 404 {"code":404,"message":"游戏 999999999 不存在","data":null}
GET /api/recommend/similar/abc → 422 {"code":422,"message":"参数错误：游戏编号必须是整数","data":null}
GET /api/nope → 404 {"code":404,"message":"接口不存在：GET /api/nope","data":null}
PUT /api/health → 405 {"code":405,"message":"方法不允许：PUT /api/health","data":null}
（未捕获异常）→ 500 {"code":500,"message":"服务内部错误：TypeError","data":null}
```

> 说明：错误响应的 HTTP 状态码与 `code` 一致（404/405/422/500），前端按 `body.code` 分支即可，不再需要处理 FastAPI 默认的 `{"detail": ...}`。完整字段与更多示例见 `docs/API文档.md`（v3.6，2026-12-25）§4–§8。

### 2.2 前端必须处理的特殊点

1. `GET /api/analytics/reviews` 的 `trend` **恒为 `[]`**（评论无时间戳）→ 不要画趋势折线图，放一个空状态卡片说明“暂无时间维度数据”。
2. `top_keywords[].count` 在 `date='all'` 单行下**恒为 1**，按 `top_keywords` / `positive_keywords` 数组顺序展示即可，不要用它算词频或画词云权重；`topics[].share` 是该主题在本款差评中的占比（0–1），可直接画主题占比。
3. 口碑页的数据是**抽样 500 条评论**口径，标题/脚注必须写“抽样 500 条评论”；页面上的游戏总体好评率一律用 `games.positive_rate`（`/api/games/{appid}` 或 `/api/analytics/reviews/games` 返回的 `positive_rate` 也是全量口径）。
4. `vader_agreement` 是**全局** VADER 与玩家点赞一致率（n=50000，严格 0.7401 / 宽松 0.7521），不是单款游戏指标；展示时注明“词典法参考值”。
5. `/api/predict/{appid}` 同时返回全特征模型（顶层字段）与 `pre_release` 发售前模型；`pre_release` 无 `feature_importance` 字段，模型缺失时可能为 `null`；v3.6 起顶层与 `pre_release` 各含 `decision_threshold: 0.5`（`predicted_class`/`label` 按 `probability >= decision_threshold` 判定，`threshold: 0.8` 仍为正类定义）。
6. `/api/analytics/metacritic` 仅覆盖 **1930 款**（coverage 0.386），页面必须标注“仅统计有媒体评分的 1930 款”，不能当作全量结论。
7. **统一错误包（v3）**：404/405/422/500 全部返回 `{code, message, data: null}`，HTTP 状态码与 `code` 一致；`/api/games` 的 `sort`/`order`/价格/`min_score` 非法值返回 422，偏好推荐 `price_min > price_max` 返回 422。v3.6（2026-12-25）起 422 的 `message` 全中文（`参数错误：` + 中文原因，多条用 `；` 连接），前端可直接展示 `message`。
8. **AI 披露与 DLC（v3，可选展示）**：`/api/analytics/ai` 的 `ai_disclosure` 只表示开发商在 Steam 商店页披露使用 AI（109/5000=2.18%）；披露组好评率 0.8066 vs 未披露 0.8437 只是**相关**，不能写成“使用 AI 导致好评率低”；`by_year` 中 2025 年 n=194、2026 年 n=14（披露 2 款），样本少不要外推；DLC 5 档好评率差异只是描述，不能归因。
9. **评论样本（v3，可选展示）**：`/api/analytics/reviews/samples` 的 `n` 自动收敛到 1–10，优先取 80–400 字符短评、`text` 截断到 500 字符；无评论游戏（如 730）返回 200 空数组，前端展示空态即可；样本来自抽样的 500 条评论，展示时仍需标注“抽样 500 条评论”。

---

## 3. 四页字段映射（照 `docs/需求底稿.md` §5）

| 页面 | 内容 | 接口 |
|---|---|---|
| 总览页 | 游戏总数 / 标签数 / 均价 / 平均时长；Top 标签柱状；价格带柱状；好评率分布；榜单（按评论数/好评率/CCU 切换）；可选：媒体评分 vs 玩家好评率（`metacritic`，仅 1930 款）、发行商集中度（`publishers`，Top20/CR5/CR10/CR20/HHI）；**v3 可选 P2：AI 披露卡片（`ai` 的 `ai_disclosure`：109/5000=2.18%、披露组 vs 未披露组好评率、`by_year`/`by_genre`/`disclosed_games`）** | 6、7、8、11、12、16、17、**18（可选）**（可选 9、10） |
| 详情页 | 元数据（含 metacritic/achievements/平台等 8 列 + **v3 5 列：`about_the_game` 简介、`website` 官网、`dlc_count`、`uses_ai`、`ai_disclosure`；`categories_list` 可直接做标签**）+ 标签 + 总体好评率；相似 Top10 列表（名称、`shared_tags` 共同标签、`reason` 推荐理由、好评率、价格）；支持按 appid 或从榜单/搜索进入 | 3、4（列表搜索用 2） |
| 偏好页 | 标签多选（从 7 取真实标签）、价格区间、最低好评率、仅免费；结果列表带推荐理由（`reason`，含“约 N 万玩家拥有”拥有量文案）、匹配标签与得分拆解（`score_breakdown`：tag_match / positive_rate / owners，其中 owners 是**拥有量**权重 20%，不是销量） | 5（筛选项来自 7、10） |
| 口碑与预测页 | 从 14 取 100 款下拉（`limit` 可调）；情感分布（`sentiment_distribution`）；平均情感分（`avg_sentiment_score`）；评论长度分布（`length_distribution`，4 档，含每档好评率）；差评关键词（`top_keywords`）+ 好评关键词（`positive_keywords`）双词云/标签；差评主题占比（`topics`，K=10）；VADER 一致率（`vader_agreement`）；预测概率/档位/特征重要性（15 顶层全特征模型）+ 发售前模型（15 `pre_release`）；`trend` 空状态；**v3 可选 P2：真实评论样本（19：`positive`/`negative` 各最多 n 条，无评论返回空数组）** | 13、14、15、**19（可选）** |

**标签注意**：库里没有精确的 `Roguelike`，请用真实标签：`Action Roguelike`、`Rogue-like`、`Rogue-lite`、`Roguelike Deckbuilder`、`Traditional Roguelike`。前端下拉从 `/api/analytics/tags` 或详情 `tags` 取，不要硬编码。

---

## 4. 数据口径红线（写代码、写报告、PPT 都要遵守）

1. 总体好评率一律用 `games.positive_rate`；抽样 500 条的好评率只能用于评论内部对比，且展示时必须标注“抽样 500 条”。
2. 评论**无时间戳、无游玩时长、无 steamid** → 不做趋势图、不做“时长 vs 好评率”、不展示 `steamid`/`playtime_forever`。
3. 长评更偏差评（`<50字` 91.66% → `50-149字` 89.46% → `150-499字` 84.96% → `500字+` 79.28% 好评率）；只写“长评样本中差评占比更高”，不推断因果。
4. 只能说“疑似复读/模板污染/样本偏差”，**禁止写“刷评”“水军”**（缺 steamid/时间戳/票数，做不了用户级检测）。
5. 数字唯一口径：`docs/评论数据质量.md`（100 款实测：平均绝对偏差 4.27pp、最大 Batman™: Arkham Knight −31.45pp、模板 15.75%、重复冗余行 14.95%、整体好评率 86.85%、中位长度 135 字）、`docs/模型评估.md`、`docs/实时性对比.md`。旧稿数字已作废。
6. VADER 一致率写 **74.01%（严格）/ 75.21%（宽松）**（n=50000），只能作词典法参考，不得当作评论情感准确率结论。
7. Metacritic 指标仅 **1930 款**（coverage 0.386，Pearson 0.5209 / Spearman 0.4926 / 平均绝对差 10.41pp），任何展示都要标注样本量，不得外推为全部 5000 款。
8. 预测必须区分**全特征模型**（76 维，CV AUC 0.8137 / 留出 0.8247）与**发售前模型**（90 维，CV AUC 0.8048 / 时间外 AUC 0.7882），不得混用指标；发售前模型不得使用发售后信息。
9. **AI 披露只是相关不是因果（v3）**：`uses_ai=1` 仅表示开发商在 Steam 商店页披露使用 AI（109/5000=2.18%）；披露组平均好评率 0.8066 vs 未披露组 0.8437，只能写“披露组平均好评率略低”，**不能写成“使用 AI 导致好评率低”**；披露与否还受品类/年份/价格结构影响（如 Early Access 披露率 10.75% 明显偏高）。
10. **AI 披露年份样本少（v3）**：`by_year` 中 2023 年 11/387=2.84%、2024 年 26/418=6.22%、2025 年 16/194=8.25%、2026 年 2/14=14.29%（仅 14 款）；2025/2026 样本少，只能描述“近年披露率上升”，不要外推 2026 全年或做因果结论。
11. **DLC 分档只是描述（v3）**：DLC 5 档（0 / 1-2 / 3-5 / 6-20 / 21+）好评率 0.8381 / 0.8633 / 0.8329 / 0.8167 / 0.8155，差异不显著且与价格/体量混杂，**不能写“DLC 越多口碑越差”**；`games_with_dlc=2907`、总 DLC 26257、最大 1066。
12. **详情字段覆盖度（v3）**：`about_the_game` 4973/5000=99.46%、`website` 3956/5000=79.12%；简介是商店页英文纯文本，不是评论；`website` 为空串时前端不显示链接即可。

---

## 5. 协作规范

- **分支**：从最新 `main` 切 `b/前端看板`、`b/测试部署` 等；一个分支一件事；完成后提 PR 或告知 A 合并，**不要直接推 main**。
- **只写这些路径**：`frontend/`（新建，放 Vue3 项目）、`deploy/`（Docker 相关）、`tests/e2e/`（或 `frontend/tests/`）、`docs/PPT/` 或 `ppt/`（PPT 产出）、以及你新增的 `scripts/` 评论分析改进（如需改 `scripts/analyze_reviews_baseline.py` 请先和 A 说一声，避免冲突）。
- **不要动**：`src/`、`data/`、`scripts/` 下 A 的采集/ETL/质量脚本、`docs/` 下 A 的文档、`requirements.txt` 根依赖（如需新依赖，放到 `frontend/package.json` 或 `deploy/` 内）。
- **数据入库（v1.2 起）**：`data/steam.db` 与 `data/processed/` 已随仓库分发，`git pull` 即可；`data/raw/` 仍忽略。B 不要改/删 `data/` 下已跟踪文件（模型与数据由 A 维护），需要重跑脚本请在分支上并单独说明。
- **提交信息**：`feat(b): ...` / `test(b): ...` / `docs(b): ...`，一次提交只做一件事。
- **遇到接口字段不够用**：先告诉 A，不要自己改 `src/api/main.py`（接口已冻结，变更需走 `docs/接口契约.md` 变更记录）。

---

## 6. 自检命令（仓库根目录执行）

```bash
# 启动 API
D:/anaconda3/python.exe -m uvicorn src.api.main:app --port 8000

# 冒烟
curl "http://127.0.0.1:8000/api/health"
curl "http://127.0.0.1:8000/api/analytics/overview"
curl "http://127.0.0.1:8000/api/analytics/reviews?appid=105600"
curl "http://127.0.0.1:8000/api/analytics/reviews/games"
curl "http://127.0.0.1:8000/api/predict/730"
curl "http://127.0.0.1:8000/api/analytics/metacritic"
curl "http://127.0.0.1:8000/api/analytics/publishers"
# v3 新增
curl "http://127.0.0.1:8000/api/analytics/ai"
curl "http://127.0.0.1:8000/api/analytics/reviews/samples?appid=105600&n=2"
curl "http://127.0.0.1:8000/api/games/730"
curl "http://127.0.0.1:8000/api/nope"        # 404 统一错误包

# 重跑评论 baseline（写 review_summary）
D:/anaconda3/python.exe scripts/analyze_reviews_baseline.py

# 数据校验（30 项应全 PASS；可加 --strict 严检）
D:/anaconda3/python.exe scripts/validate.py
D:/anaconda3/python.exe scripts/validate.py --strict

# 环境与产物自检（依赖 / 库行数 / 13 个运行产物 / 模型 76·90 维 / 19 条路由；期望全 PASS）
D:/anaconda3/python.exe scripts/verify_env.py

# 自动化测试（应 341 passed≈48s；2026-12-25 重跑；12-24 为 202，A 侧 v3.6 四条口径 + 代码复核共新增 129 条 → 331，v3.7 图片字段再新增 10 条 → 341）
D:/anaconda3/python.exe -m pytest tests -q
```

---

## 7. 文档索引

| 文档 | 用途 |
|---|---|
| `docs/B任务书_需求与接口.md`（本文） | 入口：需求清单 + 接口速查 + 规范 |
| `docs/API文档.md` | 19 条路由完整请求/响应/错误码/字段来源（v3.7，2026-12-25，以 `src/api/main.py` 为准） |
| `docs/B交接_评论与接口.md` | 数据表、`review_summary` 写入约定、前端对接细节、交接清单 |
| `docs/B联动清单_1224.md` | 12-24 v2 升级 + **v3 追加**联动清单（A/B 两侧变更与核对项） |
| `docs/需求底稿.md` | 需求 v1.3（FR1–FR11、页面映射、验收、变更记录） |
| `docs/评论数据质量.md` | 评论口径与实测数字（唯一口径） |
| `docs/模型评估.md` | 模型指标、特征重要性、防泄漏说明、§7 概率校准（Brier/ECE/可靠性分箱） |
| `docs/推荐评估.md` | 推荐离线评估与 v3 扩展评估（分桶/多样性/冷启动/偏好） |
| `docs/实时性对比.md` | 实时 vs 快照一致性（数据是否过时） |
| `docs/Steam项目_代码协作与合并规范.md` | 分支、PR、冲突处理、文件所有权 |
