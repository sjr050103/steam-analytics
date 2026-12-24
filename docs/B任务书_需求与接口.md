# B 任务书：需求清单 + 接口速查（给 B 的入口文档）

> 更新：2026-12-24 ｜ 适用：B（前端 / 评论分析 / 测试 / 部署 / PPT）｜ 口径：v2（100 款 / 50,000 条评论 / 17 路由）
> 本文是**入口**：第 1–5 节看这一份就够开工；需要完整响应示例查 `docs/API文档.md`，需要数据表与口径细节查 `docs/B交接_评论与接口.md`。
> 协作红线：先 `git pull origin main`；你在 `b/xxx` 分支上开发；**不要改 `src/`、`scripts/`、`data/` 与 A 的文档**；不要 push 到 main，由 A 合并。

---

## 0. 12-24（v2）A 侧已经交付了什么

| 交付物 | 位置 | 状态 |
|---|---|---|
| 数据：games 5000 / game_tags 95130（462 标签）/ reviews 50000（100 款 × 500）/ review_summary 100 | `data/steam.db` | 已入库，`scripts/validate.py` 全 PASS；games 新增 8 列（metacritic、achievements、windows、mac、linux、categories、languages_count、required_age），review_summary 新增 positive_keywords、topics |
| 评论分析（VADER + TF-IDF 正/负词 + 长度分桶 + K=10 主题聚类 + VADER 一致率校验） | `scripts/analyze_reviews_baseline.py`、`scripts/review_quality_report.py` | 已跑，`review_summary` 100 行（`date='all'`）；VADER 严格一致率 0.7401 / 宽松 0.7521 |
| 全部业务模块（市场指标 + 媒体评分/发行商集中度 / 可解释相似推荐 / 可解释偏好推荐 / LightGBM 全特征 + 发售前双模型） | `src/analysis/`、`src/recommend/`、`src/model/` | 可用 |
| 17 条 FastAPI 路由 | `src/api/main.py` | 已冻结，`uvicorn src.api.main:app --port 8000` 可起 |
| 自动化测试 102 条 | `tests/` | `python -m pytest tests -q` → 102 passed |
| 模型与指标 | `data/processed/model_positive_rate.joblib`、`model_pre_release.joblib`、`model_metrics.json` | 全特征 76 维：CV AUC 0.8137 / 留出 AUC 0.8247；发售前 90 维：CV AUC 0.8048 / 时间外 AUC 0.7882 |
| 文档包 | `docs/API文档.md`、`docs/模型评估.md`、`docs/评论数据质量.md`、`docs/实时性对比.md`、`docs/需求底稿.md`(v1.2)、`docs/B交接_评论与接口.md`、`docs/B联动清单_1224.md` | 已完成 |

**一句话**：后端和数据都已就绪并冻结，你可以直接照本文和 `docs/API文档.md` 开工，不需要等 A。

---

## 1. 你要交付什么（需求清单）

| 编号 | 任务 | 具体做法 | 验收标准 | 优先级 |
|---|---|---|---|---|
| B1 | 评论分析（确认/改进） | 直接跑 `scripts/analyze_reviews_baseline.py`，或在其基础上改（必须保持 `review_summary` 字段语义，见 `docs/B交接_评论与接口.md` §3） | `review_summary` 100 行、`date='all'`；`GET /api/analytics/reviews?appid=105600` 的 `avg_sentiment_score`、`top_keywords`、`positive_keywords`、`topics` 非空；`validate.py` 全 PASS | P1（baseline 已可用，可不改） |
| B2 | Vue3 + ECharts 四页看板 | 总览 / 详情 / 偏好 / 口碑与预测，字段映射见 §3；封装 fetch 处理 `{code,message,data}` 与 404/422/500 | 四页本地可打开；三条核心流程走通：①总览→榜单→详情→相似推荐 ②偏好筛选→推荐结果 ③详情→口碑与预测 | **P0** |
| B3 | UI / e2e 测试 | Playwright 或等价工具，覆盖四页加载 + 三条核心流程 + 404 空态 + `trend=[]` 空状态 | 测试可重复运行、不写库、全部通过 | P1 |
| B4 | Docker 本地启动 | 前端构建 + FastAPI（`uvicorn src.api.main:app --host 0.0.0.0 --port 8000`），打包/挂载 `data/steam.db` 与 `data/processed/model_positive_rate.joblib`；注意 `src/api/main.py` 用相对仓库根的 `ROOT` 定位 db 与模型 | `docker compose up` 后四页与接口都可访问 | P1 |
| B5 | PPT 审核 | AI 出初稿后两人审；数字只引用 `docs/评论数据质量.md`、`docs/模型评估.md`、`docs/实时性对比.md` | 数字与文档一致；不出现"刷评/水军"等措辞 | P0 |

**时间节点**：周日 12:00 代码冻结、18:00 提交代码 + PPT（报告可后补几天）。
**建议节奏**：今晚/明早先跑通接口 + 搭 B2 骨架；周五四页成型；周六 B3/B4 + 联调；周日 B5 + 冻结。

---

## 2. 接口速查（17 条，已冻结）

**统一返回**：`{"code": 0, "message": "ok", "data": ...}`；业务错误 `code=404`（游戏不存在）、参数错误 `code=422`、服务端 `code=500`，`data` 均为 `null`，`message` 可直接展示。

| # | 方法 | 路径 | 用途 | 主要参数 |
|---|---|---|---|---|
| 1 | GET | `/api/health` | 健康检查 | — |
| 2 | GET | `/api/games` | 列表（搜索/筛选/分页） | `q, tag, min_price, max_price, min_score, page, page_size` |
| 3 | GET | `/api/games/{appid}` | 游戏详情 + 标签 | 路径 `appid` |
| 4 | GET | `/api/recommend/similar/{appid}` | 相似推荐 | 路径 `appid`，`top=10`（≤50） |
| 5 | POST | `/api/recommend/preference` | 偏好推荐 | JSON 体：`tags[], price_min, price_max, min_positive_rate, free_only, top` |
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
          "ccu":1013936,"reviews_total":8815087,"owners_mid":150000000}, ...]}

// 3) GET /api/games/730（自动含 games 新增 8 列）
{"data":{"appid":730,"name":"Counter-Strike 2","developer":"Valve","publisher":"Valve",
 "positive":7642084,"negative":1173003,"positive_rate":0.8669,"owners_min":100000000,"owners_max":200000000,
 "price":0.0,"release_year":2012,"genres":"Action,Free To Play",
 "metacritic":0,"achievements":1,"windows":1,"mac":0,"linux":1,"categories":"Multi-player,...","languages_count":29,"required_age":0,
 "tags":["Action","FPS",...]}}

// 4) GET /api/recommend/similar/730?top=2（每项新增 shared_tags、reason）
{"data":{"appid":730,"name":"Counter-Strike 2","items":[
  {"appid":240,"name":"Counter-Strike: Source","score":0.777,"common_tags":["Action","Competitive","Difficult"],
   "shared_tags":["Action","Competitive","Difficult","FPS","First-Person"],
   "reason":"共同标签：Action、Competitive、Difficult、FPS、First-Person",
   "positive_rate":0.9626,"price":1.99,"release_year":2004,"genres":"Action"}, ...]}}

// 5) POST /api/recommend/preference  body: {"tags":["Action"],"price_max":20,"top":2}（每项新增 score_breakdown）
{"data":{"total_candidates":2701,"items":[
  {"appid":550,"name":"Left 4 Dead 2","score":0.977,
   "score_breakdown":{"tag_match":0.5,"positive_rate":0.2926,"owners":0.1843},"matched_tags":["Action"],
   "reason":"匹配标签：Action；好评率 98%；约 7500 万份销量","positive_rate":0.9754,"price":1.99,"release_year":2009,"genres":"Action","owners_mid":75000000}, ...]}}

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

// 错误示例
GET /api/games/999999999 → 200 + {"code":404,"message":"游戏 999999999 不存在","data":null}
GET /api/recommend/similar/abc → 200 + {"code":422,"message":"参数错误：appid: Input should be a valid integer, ...","data":null}
```

> 说明：错误响应的 HTTP 状态码统一为 200，业务码在 `code` 字段；前端按 `code` 分支即可。完整字段与更多示例见 `docs/API文档.md` §4–§8。

### 2.2 前端必须处理的 3 个特殊点

1. `GET /api/analytics/reviews` 的 `trend` **恒为 `[]`**（评论无时间戳）→ 不要画趋势折线图，放一个空状态卡片说明“暂无时间维度数据”。
2. `top_keywords[].count` 在 `date='all'` 单行下**恒为 1**，按 `top_keywords` / `positive_keywords` 数组顺序展示即可，不要用它算词频或画词云权重；`topics[].share` 是该主题在本款差评中的占比（0–1），可直接画主题占比。
3. 口碑页的数据是**抽样 500 条评论**口径，标题/脚注必须写“抽样 500 条评论”；页面上的游戏总体好评率一律用 `games.positive_rate`（`/api/games/{appid}` 或 `/api/analytics/reviews/games` 返回的 `positive_rate` 也是全量口径）。
4. `vader_agreement` 是**全局** VADER 与玩家点赞一致率（n=50000，严格 0.7401 / 宽松 0.7521），不是单款游戏指标；展示时注明“词典法参考值”。
5. `/api/predict/{appid}` 同时返回全特征模型（顶层字段）与 `pre_release` 发售前模型；`pre_release` 无 `feature_importance` 字段，模型缺失时可能为 `null`。
6. `/api/analytics/metacritic` 仅覆盖 **1930 款**（coverage 0.386），页面必须标注“仅统计有媒体评分的 1930 款”，不能当作全量结论。

---

## 3. 四页字段映射（照 `docs/需求底稿.md` §5）

| 页面 | 内容 | 接口 |
|---|---|---|
| 总览页 | 游戏总数 / 标签数 / 均价 / 平均时长；Top 标签柱状；价格带柱状；好评率分布；榜单（按评论数/好评率/CCU 切换）；可选：媒体评分 vs 玩家好评率（`metacritic`，仅 1930 款）、发行商集中度（`publishers`，Top20/CR5/CR10/CR20/HHI） | 6、7、8、11、12、16、17（可选 9、10） |
| 详情页 | 元数据（含 metacritic/achievements/平台等 8 个新列）+ 标签 + 总体好评率；相似 Top10 列表（名称、`shared_tags` 共同标签、`reason` 推荐理由、好评率、价格）；支持按 appid 或从榜单/搜索进入 | 3、4（列表搜索用 2） |
| 偏好页 | 标签多选（从 7 取真实标签）、价格区间、最低好评率、仅免费；结果列表带推荐理由（`reason`）、匹配标签与得分拆解（`score_breakdown`：tag_match / positive_rate / owners） | 5（筛选项来自 7、10） |
| 口碑与预测页 | 从 14 取 100 款下拉（`limit` 可调）；情感分布（`sentiment_distribution`）；平均情感分（`avg_sentiment_score`）；评论长度分布（`length_distribution`，4 档，含每档好评率）；差评关键词（`top_keywords`）+ 好评关键词（`positive_keywords`）双词云/标签；差评主题占比（`topics`，K=10）；VADER 一致率（`vader_agreement`）；预测概率/档位/特征重要性（15 顶层全特征模型）+ 发售前模型（15 `pre_release`）；`trend` 空状态 | 13、14、15 |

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

---

## 5. 协作规范

- **分支**：从最新 `main` 切 `b/前端看板`、`b/测试部署` 等；一个分支一件事；完成后提 PR 或告知 A 合并，**不要直接推 main**。
- **只写这些路径**：`frontend/`（新建，放 Vue3 项目）、`deploy/`（Docker 相关）、`tests/e2e/`（或 `frontend/tests/`）、`docs/PPT/` 或 `ppt/`（PPT 产出）、以及你新增的 `scripts/` 评论分析改进（如需改 `scripts/analyze_reviews_baseline.py` 请先和 A 说一声，避免冲突）。
- **不要动**：`src/`、`data/`、`scripts/` 下 A 的采集/ETL/质量脚本、`docs/` 下 A 的文档、`requirements.txt` 根依赖（如需新依赖，放到 `frontend/package.json` 或 `deploy/` 内）。
- **数据不入库**：`data/` 已在 `.gitignore`；`data/steam.db` 与 `model_positive_rate.joblib` 在本地/挂载使用，不要提交。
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

# 重跑评论 baseline（写 review_summary）
D:/anaconda3/python.exe scripts/analyze_reviews_baseline.py

# 数据校验（应全 PASS）
D:/anaconda3/python.exe scripts/validate.py

# 自动化测试（应 102 passed）
D:/anaconda3/python.exe -m pytest tests -q
```

---

## 7. 文档索引

| 文档 | 用途 |
|---|---|
| `docs/B任务书_需求与接口.md`（本文） | 入口：需求清单 + 接口速查 + 规范 |
| `docs/API文档.md` | 17 条路由完整请求/响应/错误码/字段来源 |
| `docs/B交接_评论与接口.md` | 数据表、`review_summary` 写入约定、前端对接细节、交接清单 |
| `docs/B联动清单_1224.md` | 12-24 v2 升级联动清单（A/B 两侧变更与核对项） |
| `docs/需求底稿.md` | 需求 v1.2（FR1–FR9、页面映射、验收、变更记录） |
| `docs/评论数据质量.md` | 评论口径与实测数字（唯一口径） |
| `docs/模型评估.md` | 模型指标、特征重要性、防泄漏说明 |
| `docs/实时性对比.md` | 实时 vs 快照一致性（数据是否过时） |
| `docs/Steam项目_代码协作与合并规范.md` | 分支、PR、冲突处理、文件所有权 |
