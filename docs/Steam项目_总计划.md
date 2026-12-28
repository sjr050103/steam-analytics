# Steam 游戏市场分析与智能推荐系统 — 项目总计划

> 版本：v2.4 ｜ 日期：2026-12-28 ｜ 成员：A（数据/算法/接口）、B（页面/部署/测试）
> 用途：内部工作底稿，用于对齐流程、分工与时间；不是最终报告。最终先交代码和 PPT，报告周日后再补。
> v2.4 说明（2026-12-28）：B 封面加载修复合入——PR #11（分支 `b/cover-fix`，提交 `30f84c4`，父 `ebfce81`）经 A 复验通过后以 GitHub merge commit `5f6f3a1` 合入 main 并推送；2 文件（`frontend/src/views/GamesView.vue` +29/−4 + `tests/e2e/specs/02-games.spec.js` +55），+84 / −4，仅 B 边界；内容：游戏库分页封面换 key + 去掉 `loading="lazy"` + 失败后 600ms / 1400ms 自动重试 2 次（`_retry` 参数）、翻页/筛选清空失败与重试标记；新增 2 条 e2e；e2e 97 → **99 passed**，pytest 仍 **343 passed**（详见 `docs/验收记录_B封面修复_2026-12-28.md`）。
> v2.3 说明（2026-12-26）：B 收尾打磨批次5 合入——PR #10（分支 `b/batch5-polish`，提交 `fb61e4f`，父 `fa04d92`）经 A 验收通过后以 merge commit `a65a162` 合入 main 并推送；7 文件（`frontend/src/` 6 + `tests/e2e/` 1），+114 / −35，仅 B 边界；内容：B5-1~B5-5（`#category_*` 只显中文、`NumText.vue`、芯片配色层级、4 译名、`.zh` 2px）+ 详情页 `similar`/`predict` 异步化；新增 I8/I9；e2e 95 → **97 passed**，pytest 仍 **343 passed**；A 侧实机截图读屏 + 延迟注入（详见 `docs/验收记录_B批次5_2026-12-26.md`）。
> v2.2 说明（2026-12-26）：B 中英并排批次4 合入——PR #8（分支 `b/i18n-labels`，提交 `fdb24cf`，父 `84142a8`）经 A 验收通过后以 merge commit `81f85fe` 合入 main 并推送；13 文件（`frontend/src/` 9 + `tests/e2e/` 4），+976 / −106，仅 B 边界；内容：标签/品类/类别中英并排（`zh-map.json` 462/27/65 对库全覆盖）、口碑页 12 列网格、批次3 残余 6 条、`10-i18n.spec.js` I1–I7 + L1；e2e 87 → **95 passed**，pytest 仍 **343 passed**；A 侧实机逐页截图读屏（详见 `docs/验收记录_B批次4_2026-12-26.md`）。
> v2.1 说明（2026-12-26）：B 文案与排版批次3 合入——PR #7（分支 `b/batch3-copy`，提交 `1fae196`，父 `f81a811`）经 A 验收通过后以 merge commit `411ea59` 合入 main 并推送；22 文件（`frontend/index.html` 1 + `frontend/src/` 12 + `tests/e2e/` 9），+383 / −204，仅 B 边界；内容为批次3 修正单 P0 8 条 + P1 六组 + `09-copy.spec.js` C1–C7；e2e 80 → **87 passed**，pytest 仍 **343 passed**；A 侧实机逐页截图读屏验收（详见 `docs/验收记录_B批次3_2026-12-26.md`）。
> v2.0 说明（2026-12-26）：B 批次2 合入——PR #6（分支 `b/next-batch`，提交 `baa6d23`）经 A 验收通过后以 merge commit `84f53ff` 合入 main 并推送；17 文件（`frontend/src/` 11 文件 + `tests/e2e/` 6 文件），+992 / −181，仅 B 边界（未动 `src/`、`tests/*.py`、`docs/`、`data/`）。内容：交接单 §3.1–3.6 + UX PC 必改 U1/U2/U6/U7/U9/U10/U11/U12/U14 + 可选 U15–U18；新增 `frontend/src/components/CaliberNote.vue`（折叠口径说明）、`tests/e2e/specs/08-next-batch.spec.js`（18 条，N1–N18）。A 侧复验：`npm run build` ✓；Playwright e2e 62 → **80 passed**（约 1.6–3 分钟 = 35 条原有 + 27 条批次1验收 + 18 条批次2验收）；`pytest tests -q` **343 passed**（约 52s；含 A 侧同日 `5e6612f` U13 `/api/recommend/similar` 同名同封面去重 + U19 `/api/analytics/reviews/samples` 正文 `html.unescape` 新增 2 条）。前端显示口径（批次2 起）：接口 `label` 仍为「高口碑 / 一般」，前端显示名改为「特别好评档（好评率 ≥ 0.8）」/「未达特别好评档」，预测数字标「档位概率」并注明「档位概率 ≠ 预测好评率」，基准率 72.3%（3,614/5,000）；样本口径注脚已上总览/游戏库/发行年份卡。§3 / §6 的现状数同步为 343 / 80。
> v1.9 说明（2026-12-25）：B 修复批次1 合入——`b/fix-batch1`（`a17b126`，父 `7d10940`）16 文件（+1050/−61，全在 B 边界：`frontend/src/` 8 文件 + `tests/e2e/` 8 文件，未碰 A 的 `src/ data/ scripts/ tests/*.py docs/`），修复验收清单 BUG-01~21；A 侧只读复验（独立 worktree）：`npm run build` ✓（8.35s）、Playwright e2e 35 → **62 passed**（约 1.6 分钟 = 35 条原有 + 27 条新增验收用例 `tests/e2e/specs/07-acceptance.spec.js`，21 BUG 全覆盖）、pytest 仍 **341 passed**（43.63s，1 条原有 StarletteDeprecationWarning）；A 已 ff 合并进本地 main、**未 push**（领先 origin/main 1 个提交）；附带 v3.7 插图接入（列表封面、详情轮播：封面 + 最多 3 截图、5 秒自动滚动、箭头/圆点、4 款缺封面占位与加载失败兜底、总览 Top10/榜单小封面）、顶栏页面缩放条 70–150%（localStorage 记住）、`<keep-alive>` 后退保留筛选/结果、详情页口碑预测卡（调 `/api/predict`）；7 条不阻塞问题排入下一批 B（游戏库「已应用筛选」提示、偏好推荐拆分条三段等长、评论页「评论量趋势」占位块、0.8 口径显示名、发行年份趋势样本口径注脚、预测卡「查看评论口碑 →」显示条件、CSS zoom 仅 Chromium 系），详见 `docs/验收记录_B修复批次1_2026-12-25.md` 与 `docs/口径_发行年份_样本与全市场_2026-12-25.md`。v1.8 说明（2026-12-25）：v3.7 图片字段上线——5 条路由新增 `header_image`、详情另加 `screenshots`（`data/game_media.json`，不进 `steam.db`）；pytest 现状 331 → **341 passed**（约 48s，v3.7 新增 10 条）；API 文档 / 接口契约升至 **v3.7**；`deploy/Dockerfile.api` 补 COPY `data/game_media.json`。v1.7 说明（2026-12-25）：口径同步——测试数现状由 202 passed 更新为 **331 passed**（约 43s；12-24 为 202，A 侧 v3.6 四条口径 + 代码复核共新增 129 条；1 条无关第三方 StarletteDeprecationWarning）；接口契约 / API 文档引用升至 **v3.6**（2026-12-25：`/api/analytics/tags` 的 `top` 上限 500、`/api/predict/{appid}` 新增 `decision_threshold: 0.5`、422 `message` 全中文、`achievements`/`required_age` 口径）；补充 Docker 验证现状：B 本机实跑通过（api healthy / web Up / `http://127.0.0.1:8080/api/health` code=0），**A 机无 Docker 守护进程、容器未在 A 机复测**。v1.6 说明（2026-12-24）：B 的 Docker 与样式两个 PR 合入 main——`deploy/` 落地（api 镜像 python:3.13-slim + libgomp1 + 内置 data，web 镜像 node:22-alpine 构建 → nginx:1.27-alpine 反代 `/api`，compose 无 volume，根 `.dockerignore`），B 本机实跑通过（api healthy、`/api/health` up、verify_env 12 PASS）；`frontend/src` 字号整体放大一档 + 口碑页长度分布图例避让右 y 轴名。v1.5 说明（2026-12-24）：B 的看板前端合入 main——`frontend/`（Vue3 + ECharts，18 文件）+ `tests/e2e/specs/`（Playwright 35 条）；`deploy/` 仍待 B 的 Docker 提交。v1.4 说明（2026-12-24）：**数据入库**——`data/steam.db` 与 `data/processed/` 纳入 Git，`git pull` 即得，不再传数据包；测试 202 passed、19 条路由、19 JSON + 2 模型。v1.3 说明：按实际交付状态核对了关键事实；下方排期与分工等历史规划内容保留原样。

## 1. 项目基本信息

| 项目 | 内容 |
|---|---|
| 题目 | 基于 Steam 公开数据的游戏市场分析与智能推荐系统 |
| 目标 | 课程与简历兼顾；课程五步流程完整，保留推荐、模型、部署亮点 |
| 交付 | 代码 + PPT，周日 18:00 前提交；报告可推迟几天 |
| 时间 | 周三晚起步，周四至周日每人每天 4–6 小时 |
| 数据 | 游戏：FronkonGames 官方 `games.csv`（2026-12-20 快照）前 **5,000** 款（`games` 31 列 = 基础 18 列 + v2 8 列 + v3 5 列扩展；`game_tags` 95,130 条 / 462 个标签）；评论：everyinfra 英文评论 **100 款 × 500 条 = 50,000 条**（`seed=42`）；SteamSpy 实时抓取仅用于时效性对比 |
| 功能 | 市场看板、相似推荐、偏好推荐、好评率预测（全特征 + 发售前双模型）、评论口碑与差评主题 |
| 技术 | Python + SQLite + FastAPI + pytest；前端 `frontend/` Vue3 + ECharts + Element Plus + Vite（B 负责，A 不参与页面）；`deploy/` Docker 一键启动已落地（2026-12-24，api :8000 + web :8080；B 机实跑验证，A 机无 Docker 守护进程、容器未在 A 机复测） |
| 数据 | **已入库**（v1.4，2026-12-24 起）：`data/steam.db` + `data/processed/` 随 Git 分发，`git pull` 即得；`data/raw/` 原始数据（约 1.2GB）不入库。历史 `B数据包_steam数据与模型_v3.zip` 仅作离线备份 |
| 演示 | 本地启动 |
| 不做 | 登录权限、实时链路、协同过滤主链路、本地大模型、多模型对比 |

## 2. 工作流程框架

`Step 0 立项对齐 → Step 1 需求分析 → Gate 1 需求冻结 → Step 2 数据 Spike → Gate 2 数据 Go/No-Go → Step 3 数据管道 → Step 4 推荐与模型 → Step 5 接口与页面 → Gate 3 联调验收 → Step 6 测试部署 → Step 7 交付`

**原则**：需求不冻结不写代码；数据没验证不铺量；联调不通过不写文档。

| 步骤 | 时间 | 关键动作 | 产出 | 负责人 | 出口标准 |
|---|---|---|---|---|---|
| Step 0 立项 | 周三晚 | 确认目标、范围、分工、截止 | 本计划文档 | A+B | 两人确认 |
| Step 1 需求分析 | 周三晚–周四早 | 业务问题、功能清单、页面字段、接口契约、验收标准 | 需求底稿 v1 | B 主、A 审 | Gate 1：无“待定” |
| Step 2 数据 Spike | 周三晚–周四中午 | 先采 500 条，记录字段完整率、耗时、限流 | Spike 记录、Go/No-Go 结论 | A | Gate 2：字段满足且能扩 5k |
| Step 3 数据管道 | 周四 | 采集 5k、清洗、入库、建评论表 | `steam.db`、数据字典、质量报告 | A | 5k 入库、脚本可重跑 |
| Step 4 推荐与模型 | 周五 | 相似推荐、偏好推荐、LightGBM、评测 | 推荐 v1、模型、指标 | A | Top10 可解释、AUC/F1 有数 |
| Step 5 接口与页面 | 周五–周六 | FastAPI 接口、4 页看板、联调 | 可运行系统 | A 接口、B 页面 | Gate 3：3 条核心流程走通 |
| Step 6 测试部署 | 周六–周日 | 功能/接口/UI 测试、Docker、PPT | 测试报告、部署包、PPT | B 主、A 补 | 本地一键启动、用例通过 |
| Step 7 交付 | 周日 18:00 前 | 修 bug、代码冻结、PPT 定稿、演练 | 代码 + PPT | A+B | 按时提交 |

### 三个 Gate 检查清单

- **Gate 1 需求冻结**：3 个业务问题、4 个页面、页面-字段-接口映射、接口契约、验收标准、待定清零。
- **Gate 2 数据 Go**：500 条样本、字段完整率、限流与耗时、5k 可行性、兜底方案。
- **Gate 3 联调验收**：3 条核心流程、接口字段一致、页面无空数据、错误处理正常。

## 3. 最终分工（v2）

**原则**：A 负责“采集→清洗→推荐/模型→接口”主链路；B 负责“评论分析→页面→测试→部署→PPT”独立支线。接口不拆，全部由 A 写；PPT 由 AI 生成、两人审。

| 模块 | A（数据/算法/接口） | B（页面/部署/测试） |
|---|---|---|
| 数据采集 | 游戏 5k（官方快照）+ 评论 100 款 × 500 条 | — |
| 清洗入库 | ETL、数据字典、建 `reviews` 表 | 确认评论表字段 |
| 市场指标 | 标签、价格、口碑、游玩时长 SQL | — |
| 评论分析 | 评论 baseline / 差评主题 / 质量报告脚本 | 情感 + TF-IDF 差评主题 + `review_summary` 表口径 |
| 推荐 | 相似推荐 + 偏好推荐 + 推荐理由 | — |
| 模型 | LightGBM 双模型（全特征 76 维 + 发售前 90 维）+ 评测 | — |
| 接口 | FastAPI 19 条路由 + 契约（统一返回包 + 404/405/422/500 错误包） | 前端 API 封装 + 接口测试 |
| 页面 | 接口联调支持，不写页面 | 4 页看板（Vue3 + ECharts） |
| 部署 | 后端 Dockerfile | docker-compose、README |
| 测试 | 数据质量脚本、接口自测 | 功能用例、UI 自动化 |
| PPT/演示 | 审内容 | 生成后审核、演示准备 |

**工时估算**：A 约 18h，B 约 20h（Vue3 + ECharts，比 Streamlit 多约 3h）。页面全部归 B，A 不参与；若 B 吃紧，部署/README 再另行协商。

### 文件所有权

- **A**：`scripts/`、`src/api/`、`src/analysis/`（市场指标）、`src/recommend/`、`src/model/`
- **B**：`frontend/`（规划名 `src/web/` 未使用，2026-12-24 已合入）、`src/analysis/reviews.py`（规划名）、`tests/`、`deploy/`、`docs/`、PPT
- **公共文件**：`requirements.txt`、`README.md` 由 B 统一改，A 提需求。
- **v1.3 现状**：`src/analysis/` 当前仅 `market.py`，评论分析实际落在 `scripts/analyze_reviews_baseline.py`、`review_topics.py`、`merge_review_topics.py`、`review_quality_report.py`；`frontend/` 与 `tests/e2e/specs/`（Playwright 80 条 = 35 条原有 + 27 条批次1验收用例 `07-acceptance.spec.js` + 18 条批次2验收用例 `08-next-batch.spec.js`；2026-12-25 B 修复批次1 合入 `a17b126` 后 62 条，2026-12-26 B 批次2 PR #6 合入 `84f53ff` 后 80 条）已于 2026-12-24 合入 main，`deploy/` 已落地 Docker（v1.6）；`tests/` 现有 `test_api.py`、`test_modules.py`、`test_data_quality.py`、`test_validate.py`、`test_recommend_diversity.py`、`test_verify_env.py`、`e2e/test_e2e.py`。

## 4. 推进时间安排

| 日期 | A（你） | B（队友） | 当晚 20:30 验收 |
|---|---|---|---|
| 周三 12/23 晚 | 建仓库/目录；SteamSpy 500 条 Spike，记录字段完整率、耗时、限流 | 读确认单与需求底稿；确认页面字段；前端已定 Vue3，B 负责；今天不写页面 | 500 条 JSON 落盘；字段清单确认 |
| 周四 12/24 | 扩到 5k；清洗入库；建 `games`/`game_tags`/`reviews` 表；数据字典 v1；采 20–30 款评论 | 4 页静态原型；评论分析 baseline（VADER + TF-IDF），等 `reviews` 表 | 5k 入库、SQL 能查 3 张图；`reviews` 表有数据 |
| 周五 12/25 | 市场指标 SQL；相似推荐 v1；偏好推荐 v1；LightGBM 初版 | `review_summary` 结果表；总览页、详情页、偏好页、评论页 | 输入游戏出 Top10；模型有 AUC/F1；4 页能打开 |
| 周六 12/26 | FastAPI 全部接口 + 契约；接口自测；数据质量脚本 | 前端接接口；联调；Docker 部署；功能用例 + UI 自动化 | 3 条核心流程走通；本地一键启动 |
| 周日 12/27 | 修 bug；接口/数据问题；技术章节 | 测试报告；PPT 审核；演示演练 | 12:00 代码冻结；14:00 PPT 定稿；16:00 演练；18:00 提交 |

**每日固定节奏**

- 10:00 站会 10 分钟（周四–周日）：昨天完成、今天计划、阻塞项
- 20:30 合并验收 10 分钟：按当天出口清单逐条过，不通过不合并
- 22:00 更新文档与任务看板

## 5. 交接边界与接口契约

### 5.1 数据表

| 表 | 主要字段 | 产出方 |
|---|---|---|
| `games` | 共 31 列。基础 18 列：appid PK, name, developer, publisher, positive, negative, positive_rate, owners_min, owners_max, owners_mid, price, initial_price, discount, average_forever, median_forever, ccu, genres, release_year；v2 8 列：metacritic, achievements, windows, mac, linux, categories, languages_count, required_age；v3 5 列：about_the_game, website, dlc_count, uses_ai, ai_disclosure | A |
| `game_tags` | appid, tag, tag_count（95,130 行 / 462 个标签；`tag_count` 目前全为 1） | A |
| `reviews` | review_id PK, appid, steamid, voted_up, timestamp, playtime_forever, review_text（50,000 条 / 100 款；`steamid`、`timestamp`、`playtime_forever` 为空占位 0，原始数据无时间戳/游玩时长/steamid） | A |
| `review_summary` | appid, date, review_count, positive_rate, sentiment_score, negative_keywords, positive_keywords, topics（100 行，`date='all'`） | B |

**口径**：好评率 = positive/(positive+negative)，无评论记空；owners 取区间中值；price 为美分除以 100；评论按 `review_id` 去重（`ev_{appid}_{文本哈希}`）；预测特征不含 positive/negative/positive_rate。

### 5.2 接口清单（19 条路由，服务版本 0.3.0；统一返回 `{code, message, data}`，统一错误包 404/405/422/500）

- `GET /api/health`
- `GET /api/games?q=&tag=&developer=&publisher=&uses_ai=&has_dlc=&min_metacritic=&min_price=&max_price=&min_score=&sort=&order=&page=&page_size=`
- `GET /api/games/{appid}`
- `GET /api/recommend/similar/{appid}?top=10&diversify=false`
- `POST /api/recommend/preference`
- `GET /api/analytics/overview`
- `GET /api/analytics/tags`
- `GET /api/analytics/price`
- `GET /api/analytics/year`
- `GET /api/analytics/genre`
- `GET /api/analytics/positive-rate`
- `GET /api/analytics/top-games`
- `GET /api/analytics/metacritic`
- `GET /api/analytics/publishers`
- `GET /api/analytics/ai`
- `GET /api/analytics/reviews?appid=`
- `GET /api/analytics/reviews/games`
- `GET /api/analytics/reviews/samples`
- `GET /api/predict/{appid}`

（完整参数、响应示例与错误码见 `docs/API文档.md` v3.7 与 `docs/接口契约.md` v3.7（2026-12-25）；v3.6 四条口径：tags `top` 1–500、predict `decision_threshold: 0.5`、422 `message` 全中文、`achievements`/`required_age` 原值口径；v3.7 图片：5 条路由新增 `header_image`、详情 `screenshots`（`data/game_media.json`，不进 `steam.db`）。）

### 5.3 交接点

1. A → B：`reviews` 表、接口文档、评论分析 baseline 脚本。
2. B → A：`review_summary` 表结构、页面字段确认。
3. 接口契约 Gate 1 冻结后不改；确需变更走变更记录。

## 6. 验收标准

- 5,000 条游戏入库，采集/清洗脚本可重跑。
- 输入 appid，1 秒内返回 10 条相似游戏，每条带 3 个共同标签。
- 偏好推荐按条件返回 Top20；4 页本地可打开，3 条核心流程走通。
- 模型有 5 折 AUC/F1；评论页能显示情感分布和差评关键词。
- 周日 18:00 前提交代码和 PPT。

**实际达成核对（2026-12-28 更新）**（`pytest tests -q` → **343 passed**（约 93s；2026-12-28 合并后重跑，含 A 侧 U13/U19 新增 2 条；v1.3 当时为 202，A 侧 v3.6 四条口径 + 代码复核 + v3.7 图片字段共新增 139 条 → 341）；`npx playwright test` → **99 passed**（35 条原有 + 27 条批次1验收 + 18 条批次2验收 + 7 条批次3 C1–C7 + 10 条批次4/5 I1–I9/L1 + 2 条封面修复，约 3 分钟；2026-12-28 B 封面修复 PR #11 合入 `5f6f3a1` 后复验）；`scripts/validate.py` → 30 项 PASS、warnings=0）：
- 数据：`games` 5,000 行 / 31 列、`game_tags` 95,130 行、`reviews` 50,000 行（100 款 × 500 条）、`review_summary` 100 行。
- 接口：19 条路由，版本 0.3.0，统一返回包 + 404/405/422/500 错误包。
- 模型：全特征 76 维（5 折 CV AUC 0.8137 / 严格 holdout AUC 0.8247 / Brier 0.1437 / ECE 0.0373）；发售前 90 维（5 折 CV AUC 0.8048 / 时间外 ≤2022→≥2023 AUC 0.7882 / Brier 0.1623）。
- 推荐：相似推荐（标签 Jaccard 等，`shared_tags`/`reason`）+ 偏好推荐（可解释 `reason`，文案用“玩家拥有”而非“销量”）。
- 文档：需求底稿 v1.3、接口契约 v3.7（2026-12-25）、API 文档 v3.7（2026-12-25）、模型评估（含 §7 校准、§13 错误分析、§14 阈值实验、§15 回归与三档、§16 多 seed 稳健性）、推荐评估、评论数据质量、实时性对比、验收记录（B 修复批次1 / 批次2）与发行年份口径说明；数据已入库（v1.4），历史数据包 `B数据包_steam数据与模型_v3.zip` 仅作离线备份。

## 7. 风险与降级

| 风险 | 触发 | 应对 |
|---|---|---|
| SteamSpy 限流/超时 | 请求失败、返回空 | 请求间隔 1.5s、本地缓存 JSON、重试 3 次；兜底 Kaggle Steam Games Dataset |
| 评论接口 429/403 | 连续报错 | 降频、只取 20 款；再降到 10 款；仍不行砍评论分析，保留评论数 |
| Vue3 页面工作量超预期 | 周六仍未完成 4 页 | 优先保 4 页核心功能，砍动画和美化；页面仍归 B，A 不接页面 |
| 时间不足 | 周六仍未联调 | 降级顺序：性能测试 → UI 自动化 → 评论分析 → 模型解释；保基础四件套 + 4 页 + PPT |
| 合并冲突 | 同文件两人改 | 文件所有权 + 功能分支 + 每晚 20:30 合并 |
| 口径不一致 | 字段/指标对不上 | 数据字典先定，变更走变更记录 |

## 8. 待确认项

1. 前端已定 Vue3，B 负责，A 不参与页面；页面进度每晚 20:30 对齐。
2. 每晚合并时间：20:30（可调）。
3. 队友 B 是否确认本计划。

## 9. 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v2.4 | 2026-12-28 | **B 封面修复合入**：PR #11（`b/cover-fix`，`30f84c4`，父 `ebfce81`）经 A 复验通过后以 GitHub merge commit `5f6f3a1` 合入 main 并推送；2 文件（`frontend/src/views/GamesView.vue` +29/−4 + `tests/e2e/specs/02-games.spec.js` +55），+84 / −4，仅 B 边界；内容：游戏库封面换 key + 去掉 lazy + 失败自动重试 2 次（`_retry`）；新增 2 条 e2e；e2e 97 → **99 passed**，pytest 343 passed（`docs/验收记录_B封面修复_2026-12-28.md`） |
| v2.3 | 2026-12-26 | **B 批次5 合入**：PR #10（`b/batch5-polish`，`fb61e4f`，父 `fa04d92`）经 A 验收通过后以 merge commit `a65a162` 合入 main 并推送；7 文件（`frontend/src/` 6 + `tests/e2e/` 1），+114 / −35，仅 B 边界；内容：B5-1~B5-5 + 详情页 `similar`/`predict` 异步化；新增 I8/I9；e2e 95 → **97 passed**，pytest 343 passed；实机截图读屏 + 延迟注入（`docs/验收记录_B批次5_2026-12-26.md`） |
| v2.2 | 2026-12-26 | **B 批次4 合入**：PR #8（`b/i18n-labels`，`fdb24cf`，父 `84142a8`）经 A 验收通过后以 merge commit `81f85fe` 合入 main 并推送；13 文件（`frontend/src/` 9 + `tests/e2e/` 4），+976 / −106，仅 B 边界；内容：标签/品类/类别中英并排（`zh-map.json` 462/27/65 对库全覆盖）、口碑页 12 列网格、批次3 残余 6 条、`10-i18n.spec.js` I1–I7 + L1；e2e 87 → **95 passed**，pytest 343 passed；实机逐页截图读屏（`docs/验收记录_B批次4_2026-12-26.md`） |
| v2.1 | 2026-12-26 | **B 批次3 合入**：PR #7（`b/batch3-copy`，`1fae196`，父 `f81a811`）经 A 验收通过后以 merge commit `411ea59` 合入 main 并推送；22 文件（`frontend/index.html` 1 + `frontend/src/` 12 + `tests/e2e/` 9），+383 / −204，仅 B 边界；内容为批次3 修正单 P0 8 条 + P1 六组 + C1–C7；e2e 80 → **87 passed**，pytest 343 passed；实机逐页截图读屏验收（`docs/验收记录_B批次3_2026-12-26.md`） |
| v2.0 | 2026-12-26 | **B 批次2 合入**：PR #6（`b/next-batch`，`baa6d23`）经 A 验收通过后以 merge commit `84f53ff` 合入 main 并推送；17 文件（`frontend/src/` 11 文件 + `tests/e2e/` 6 文件），+992 / −181，仅 B 边界（未动 `src/`、`tests/*.py`、`docs/`、`data/`）；内容为交接单 §3.1–3.6 + UX PC 必改 U1/U2/U6/U7/U9/U10/U11/U12/U14 + 可选 U15–U18，新增 `frontend/src/components/CaliberNote.vue`（折叠口径说明）与 `tests/e2e/specs/08-next-batch.spec.js`（18 条，N1–N18）；A 侧复验：`npm run build` ✓ / Playwright e2e **80 passed**（约 1.6–3 分钟 = 35 原有 + 27 批次1验收 + 18 批次2验收）/ `pytest tests -q` **343 passed**（约 52s；含 A 侧同日 `5e6612f` U13 `/api/recommend/similar` 同名同封面去重 + U19 `/api/analytics/reviews/samples` 正文 `html.unescape` 新增 2 条）；前端显示口径：接口 `label` 仍为「高口碑 / 一般」，前端显示名改为「特别好评档（好评率 ≥ 0.8）」/「未达特别好评档」、预测数字标「档位概率」（≠ 预测好评率，基准率 72.3% = 3,614/5,000），样本口径注脚已上总览/游戏库/发行年份卡；§3 文件所有权现状与 §6 达成核对同步 343 / 80 |
| v1.9 | 2026-12-25 | **B 修复批次1 合入**：`b/fix-batch1`（`a17b126`，父 `7d10940`）仅 B 边界 16 文件（+1050/−61：`frontend/src/` 8 文件 + `tests/e2e/` 8 文件，未碰 A 的 `src/ data/ scripts/ tests/*.py docs/`），修复 BUG-01~21（21 条），附带 v3.7 插图接入（列表封面 / 详情轮播 / 缺封面占位 / 总览小封面）、页面缩放条 70–150%、`<keep-alive>` 后退保留筛选、详情页口碑预测卡；A 侧只读复验：`npm run build` ✓（8.35s）、Playwright e2e 35 → **62 passed**（约 1.6 分钟 = 35 原有 + 27 新增验收用例 `07-acceptance.spec.js`）、pytest 仍 **341 passed**（43.63s）；ff 合并进本地 main、**未 push**（领先 origin/main 1 个提交）；§3 文件所有权现状与 §6 达成核对同步 e2e 62；新增 `docs/验收记录_B修复批次1_2026-12-25.md`、`docs/口径_发行年份_样本与全市场_2026-12-25.md` |
| v1.8 | 2026-12-25 | v3.7 图片字段：pytest 现状 331 → **341 passed**（约 48s，新增 10 条）；接口契约 / API 文档引用 v3.6 → **v3.7**（5 条路由 `header_image`、详情 `screenshots`、新增 `data/game_media.json`）；`deploy/Dockerfile.api` 补 COPY `data/game_media.json` |
| v1.7 | 2026-12-25 | 口径同步：pytest 现状 202 → **331 passed**（约 43s；A 侧 v3.6 四条口径 + 代码复核共新增 129 条）；接口契约 / API 文档引用 v3.5 → v3.6（2026-12-25）；§6 达成核对更新为 331 passed；补充 Docker 仅 B 机实跑、A 机未复测的验证现状 |
| v1.0 | 2026-12-23 | 初版：确定流程、分工、排期、交接边界 |
| v1.1 | 2026-12-23 | 评论分析归 B；接口全归 A；PPT 两人审；工时 A≈18h、B≈17h |
| v1.2 | 2026-12-23 | 前端确定 Vue3 + ECharts，B 负责，A 不参与页面；B 工时调整为约 20h |
| v1.5 | 2026-12-24 | **前端合入**：`b/frontend`（`8998d7c`）经 review + 复验后 ff 合并——`frontend/` 18 文件、`tests/e2e/` 10 文件；pytest 202 passed、Playwright 35 passed、`npm run build` 通过；后端代码/数据/接口未动 |
| v1.4 | 2026-12-24 | **数据入库**：`data/steam.db`（约 45MB）与 `data/processed/`（19 JSON + 2 模型）纳入 Git，`git pull` 即得，不再传数据包；`data/raw/` 仍不入库；同步测试 202 passed |
| v1.3 | 2026-12-24 | 按实际交付核对关键事实：数据为官方快照 5,000 款（31 列：基础 18 + v2 8 + v3 5 扩展列）+ 评论 100 款 × 500 条（50,000 条）；接口 19 条路由（0.3.0）；测试 172 passed（当时值）、validate 30 项 warnings=0；双模型 76/90 维及指标；排期与分工历史内容未改 |

## 10. 下一步

本计划确认后，按顺序生成：

1. SteamSpy 采集脚本 + 评论采集脚本
2. 建表 SQL + 数据字典
3. 需求底稿文件（功能清单、页面-字段-接口映射、验收清单）
