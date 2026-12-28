# Steam 游戏市场分析与智能推荐系统

基于 Steam 公开数据的游戏市场分析与智能推荐系统，包含数据采集、清洗入库、市场分析、相似推荐、偏好推荐、好评率预测（双模型）和评论分析。

- 数据规模：**5,000 款游戏**（含 95,130 条游戏-标签关系、462 个标签；v3 补齐简介/官网/DLC 数/AI 披露）+ **50,000 条英文评论**（100 款游戏 × 500 条）+ **封面/截图索引 `data/game_media.json`**（v3.7：`header_image` 非空 4996 / 5000、缺 4 款，`screenshots` 5000 款全有、共 14,998 个 Steam CDN URL，不进 `steam.db`）
- 模型：LightGBM 双模型——全特征模型（5 折 CV AUC 0.8137 / 留出 0.8247 / ECE 0.0373，解释现状）+ **发售前模型**（CV AUC 0.8048 / 时间外 0.7882 / ECE 0.0400，只用发售前可得信息）
- 接口：FastAPI **19 条**路由，统一返回 `{code, message, data}`（含 404/405/422/500 统一错误包）；v3.7 起 5 条路由条目末尾带 `header_image`、详情另带 `screenshots`（Steam CDN 直链，不落库、不代理），详见 [`docs/API文档.md`](docs/API文档.md)
- 测试：`pytest tests -q` → **343 passed**（约 52s；2026-12-26 重跑，含 A 侧 U13 同名同封面去重 + U19 评论样本 HTML 实体解码新增 2 条；12-24 为 202，A 侧 v3.6 四条口径 + 代码复核共新增 129 条 → 331，v3.7 图片字段再新增 10 条 → 341，批次2 同日 A 侧再新增 2 条 → 343；含真实 uvicorn e2e，1 条无关第三方 StarletteDeprecationWarning）；前端 UI 自动化 `npx playwright test` → **99 passed**（35 条原有 + 27 条批次1验收 + 18 条批次2验收 + 7 条批次3 + 10 条批次4/5 + 2 条封面修复，见 `tests/e2e/specs/`；约 3 分钟；2026-12-28 B 封面修复 PR #11 合入 `5f6f3a1` 后复验）；`scripts/validate.py` 30 项全 PASS
- 部署：`docker compose -f deploy/docker-compose.yml up -d --build` 一键起 api（:8000）+ web（:8080，nginx 反代 `/api`），无需挂载数据卷

## 环境

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
pip install -r requirements.txt
```

> 本文档命令中的 `D:/anaconda3/python.exe` 为本机已装好依赖的解释器；如在其它环境，替换为你的 `python` 即可。
> 所有命令均在仓库根目录 `steam-analytics/` 下执行。

## 快速开始

```bash
# 1) 数据全流程（首次约需下载 542MB CSV + 600MB parquet，之后走本地缓存）
D:/anaconda3/python.exe scripts/collect_dataset.py --limit 5000      # 游戏：取前 5000 款 → data/raw/steamspy/page_*.json
D:/anaconda3/python.exe scripts/collect_reviews_dataset.py           # 评论：100 款 × 500 条 → data/raw/reviews/{appid}/page_*.json
D:/anaconda3/python.exe scripts/etl.py --rebuild                     # 清洗入库 → data/steam.db（games / game_tags / reviews / review_summary）
D:/anaconda3/python.exe scripts/validate.py                          # 数据质量校验（30 项，应输出 warnings=0；--strict 有 WARN 时退出码 1）
D:/anaconda3/python.exe scripts/analyze_reviews_baseline.py          # 评论 baseline → review_summary（100 行）+ review_analysis_summary.json + vader_validation.json
D:/anaconda3/python.exe scripts/review_topics.py                     # 差评主题聚类（K=10）→ data/processed/review_topics.json
D:/anaconda3/python.exe scripts/merge_review_topics.py               # 把主题占比合并进 review_summary.topics
D:/anaconda3/python.exe scripts/review_quality_report.py             # 评论数据质量报告（可选）→ docs/评论数据质量.md
D:/anaconda3/python.exe scripts/analyze_market_v3.py                 # 市场洞察（AI 披露 / DLC 结构 / 详情覆盖）→ data/processed/market_v3.json
D:/anaconda3/python.exe scripts/build_game_media.py                  # v3.7 图片索引（封面/截图 CDN URL）→ data/game_media.json（不进 steam.db）

# 2) 训练模型（全特征 + 发售前双模型）→ model_positive_rate.joblib / model_pre_release.joblib / model_metrics.json
D:/anaconda3/python.exe -m src.model.train

# 3) 启动 API（http://127.0.0.1:8000 ，交互文档 http://127.0.0.1:8000/docs ）
D:/anaconda3/python.exe -m uvicorn src.api.main:app --port 8000

# 4) 跑测试（含真实 uvicorn 的 tests/e2e）
D:/anaconda3/python.exe -m pytest tests -q

# 5) 可选：评估与基准
D:/anaconda3/python.exe scripts/eval_model_calibration.py            # 概率校准 + 新开发商分组 → model_calibration.json
D:/anaconda3/python.exe scripts/eval_recommend_quality.py            # 推荐分桶/多样性/偏好评估 → recommend_eval_v3.json
D:/anaconda3/python.exe scripts/eval_recommend.py                    # 相似推荐 hit@10 / Jaccard → recommend_eval.json
D:/anaconda3/python.exe scripts/bench_market.py                      # 市场函数冷/热耗时基准
D:/anaconda3/python.exe scripts/bench_api.py                         # 接口级性能实测（真实 uvicorn，19 路由冷/热 + 8 并发）→ api_bench.json

# 6) 环境自检（git pull 后 / 演示前跑一遍：依赖、库行数、11 个核心 JSON 产物、模型维度、19 条路由）
D:/anaconda3/python.exe scripts/verify_env.py                        # 全部 PASS 退出码 0；--strict 时 WARN 也算失败
```

## 数据流程

```
collect_dataset.py ──► data/raw/steamspy/page_*.json（5,000 款游戏 + tags + 13 个扩展字段）
        │
collect_reviews_dataset.py ──► data/raw/reviews/{appid}/page_*.json（100 款 × 500 条）
        │
        ▼
     etl.py ──► data/steam.db（SQLite：games / game_tags / reviews，review_summary 由分析脚本写入）
        │
        ▼
   validate.py ──► 30 项完整性 / 唯一性 / 一致性 / 关联完整性校验（--strict 可作门禁）
        │
        ▼
analyze_reviews_baseline.py ──► review_summary（100 行，date='all'；VADER + 正/负关键词 + 长度分桶）+ review_analysis_summary.json + vader_validation.json
        │
review_topics.py ──► review_topics.json（TF-IDF + NMF，K=10 主题）
        │
merge_review_topics.py ──► 回填 review_summary.topics
        │
analyze_market_v3.py ──► market_v3.json（AI 披露 / DLC 结构 / 详情覆盖度）
        │
build_game_media.py ──► game_media.json（v3.7：封面 header_image / 截图 screenshots 的 Steam CDN URL 索引，按 appid；不进 steam.db）
```

| 步骤 | 脚本 | 输入 | 输出 |
|---|---|---|---|
| 1. 游戏数据 | `scripts/collect_dataset.py --limit 5000` | FronkonGames `games.csv`（自动下载并缓存到 `data/raw/steam_dataset/`） | `data/raw/steamspy/page_000..004.json`、`manifest.json`（按 `positive+negative` 降序取前 5000 款，含 v2 8 列 + v3 5 列：about_the_game/website/dlc_count/uses_ai/ai_disclosure） |
| 2. 评论数据 | `scripts/collect_reviews_dataset.py` | `data/raw/steam_dataset/reviews_everyinfra.parquet`（639 万条，自动下载缓存）+ `data/steam.db` 的 games | `data/raw/reviews/{appid}/page_*.json`、`manifest.json`（选评论量前 100 款、每款随机抽 500 条，`seed=42`） |
| 3. 清洗入库 | `scripts/etl.py [--rebuild]` | 上两步原始 JSON + `scripts/schema.sql` | `data/steam.db`（`--rebuild` 先删旧库重建；`games` 用 `INSERT OR REPLACE`，`reviews` 用 `INSERT OR IGNORE` 按 `review_id` 去重） |
| 4. 质量校验 | `scripts/validate.py [--strict]` | `data/steam.db` | 控制台 30 项 PASS/WARN 报告，验收要求 `warnings=0` |
| 5. 评论分析 | `scripts/analyze_reviews_baseline.py` | `reviews` 表（VADER 情感 + 好评/差评 TF-IDF 关键词 + 长度分桶 + VADER 与 `voted_up` 一致率） | `review_summary`（100 行，含 `positive_keywords`）、`data/processed/review_analysis_summary.json`、`data/processed/vader_validation.json` |
| 6. 主题聚类 | `scripts/review_topics.py` + `scripts/merge_review_topics.py` | `reviews` 表差评（`voted_up=0`） | `data/processed/review_topics.json`、`review_summary.topics` |
| 7. 质量报告 | `scripts/review_quality_report.py` | 原始 parquet + `reviews` 表 | `data/processed/review_quality.json`、`docs/评论数据质量.md` |
| 8. 实时对比 | `scripts/compare_live_vs_snapshot.py` | `data/raw/steamspy_live/`（A-2 实时采集）+ `data/steam.db` | `data/processed/live_vs_snapshot.json`、`docs/实时性对比.md` |
| 9. 市场洞察 v3 | `scripts/analyze_market_v3.py` | `data/steam.db` 的 v3 列 | `data/processed/market_v3.json` |
| 10. 图片索引（v3.7） | `scripts/build_game_media.py`（可选 `--max-shots`（默认 3）、`--raw`、`--db`、`--out`） | `data/raw/steam_dataset/games.csv` 的 `Header image` / `Screenshots` 列 + `data/steam.db` 的 games appid | `data/game_media.json`（约 2.9 MB，按 appid 索引：`header_image` 4996 非空 / 缺 4 款，`screenshots` 每款 ≤3 张共 14,998 条；**不进 `steam.db`**） |

> 说明：`data/steam.db` 与 `data/processed/` 已入库（克隆/拉取即可用，无需再传数据包；`data/raw/` 原始抓取数据仍不入库，重跑采集脚本可再生成）；`review_summary` 由 `analyze_reviews_baseline.py` 写入、`merge_review_topics.py` 回填 `topics`，`etl.py` 不会清空它；`--rebuild` 重建库后需重新运行第 5、6、7、9 步。v3.7 的 `data/game_media.json` 也随仓库入库（约 2.9 MB），`--rebuild` 不改它，需要刷新时重跑第 10 步即可（`data/raw/` 不在仓库内时该步需要原始 `games.csv`）。

## 常用命令

### 启动 API

```bash
D:/anaconda3/python.exe -m uvicorn src.api.main:app --port 8000
# 开发时自动重载：
D:/anaconda3/python.exe -m uvicorn src.api.main:app --reload --port 8000
# 或直接运行入口脚本：
D:/anaconda3/python.exe -m src.api.main
```

- 接口文档（Swagger UI）：`http://127.0.0.1:8000/docs`
- 健康检查：`GET http://127.0.0.1:8000/api/health` → `{"code":0,"message":"ok","data":{"status":"up","version":"0.3.0","db_exists":true,"model_exists":true,"pre_release_model_exists":true,"reviews":50000}}`（db 或全特征模型缺失时 `status="degraded"`）
- 错误包：业务错误、未匹配路由（404 `接口不存在：...`）、方法不允许（405）、未捕获异常（500，不暴露堆栈）统一返回 `{"code": <http_status>, "message": "...", "data": null}`。
- 性能：分析类接口按 db 文件 mtime 做进程内缓存（命中 <1ms）；`top_tags` 冷启动约 90ms（实测 87–112ms，视机器负载；优化前约 410ms）；`/api/games` 列表结果（按 db 签名 + `data/game_media.json` 文件签名（v3.7））与 `/api/predict/{appid}` 推理结果（按 db / 模型文件签名）均做有界进程内缓存（命中深拷贝返回，warm p50 约 2.4ms / 3.4ms；未命中时约 22ms / 首次约 1.3s 加载两模型）；偏好推荐全库快照按 db 文件签名缓存，warm p50 约 13–28ms（优化前 85.65ms；绝对值随机器负载波动），首次请求约 180–440ms 建快照；`/api/analytics/reviews`、`reviews/games`、`reviews/samples` 均按 db 签名缓存，warm p50 约 1.4–2.0ms（加缓存前 6.5–32.8ms）。
- 全部路由（19 条）、参数、响应示例与错误码见 [`docs/API文档.md`](docs/API文档.md)（v3.7，2026-12-25：5 条路由条目末尾新增 `header_image`、详情另增 `screenshots`（0–3 张，缺 4 款封面为 `null`，media 缺失降级为 `null`/`[]`）；含 v3.6 `/api/analytics/tags` 的 `top` 上限 500、`/api/predict/{appid}` 新增 `decision_threshold: 0.5`、422 `message` 全中文、`achievements`/`required_age` 字段口径）；`GET /api/recommend/similar/{appid}?diversify=true` 可选启用 MMR 多样性重排（默认关闭，λ=0.7）；2026-12-26 批次2 起前端档位显示名为「特别好评档（好评率 ≥ 0.8）」/「未达特别好评档」、预测数字标「档位概率」（≠ 预测好评率，基准率 72.3% = 3,614/5,000），总览/游戏库/发行年份卡已加 Top 5,000 样本口径注脚。
- 接口级性能实测见 [`docs/API性能.md`](docs/API性能.md)：19 条路由中 18 条 warm p50 < 5ms（最新一次运行 1.35–3.37ms）；唯一 ≥5ms 的是 `preference`（15.06ms）；8 并发 320 请求成功率 100%（QPS 124.1，p95 16.52ms；同日多次运行 QPS 49–126 有波动，单机单 worker，仅作参考）。

### 训练模型（双模型）

```bash
D:/anaconda3/python.exe -m src.model.train
```

- 目标：`positive_rate >= 0.8` 记为正类（正类占比 0.7228）；样本 5,000。
- **全特征模型**（76 维）：11 数值 + 15 genres + 50 tags，含 `average_forever`、`ccu`、`owners_mid` 等发售后市场表现；防泄漏：不使用 `positive` / `negative` / `positive_rate` 及其派生。
- **发售前模型**（90 维）：13 数值（11 基础：价格/年份/名称/成就/平台/类别/语言/年龄等 + 2 开发商历史口碑）+ 15 genres + 12 categories + 50 tags；**不含**任何发售后字段；开发商历史口碑严格只用发行年份更早的作品。
- 输出：`data/processed/model_positive_rate.joblib`、`data/processed/model_pre_release.joblib`、`data/processed/model_metrics.json`（全特征 CV/留出 + `pre_release` 的 CV / `temporal_2023` / `rolling` / `model_comparison`）；`scripts/eval_model_calibration.py` 另产出 `model_calibration.json`（Brier/ECE/可靠性分箱 + 开发商历史分组）。
- 校准与分组（v3 评估）：全特征严格 holdout Brier 0.1437 / ECE 0.0373；发售前时间外 Brier 0.1623 / ECE 0.0400（均 <0.05，概率可信，无需额外校准）；时间外无开发商历史组（n=657）AUC 0.7890 与有历史组（n=356，0.7827）相当。
- 未训练时 `GET /api/predict/{appid}` 返回 `code=500`（模型未训练）。

### 跑测试

```bash
D:/anaconda3/python.exe -m pytest tests -q
```

- 当前 **343 passed**（约 52s；2026-12-26 重跑，含 A 侧 U13/U19 新增 2 条；12-24 为 202，A 侧 v3.6 四条口径 + 代码复核共新增 129 条 → 331，v3.7 图片字段再新增 10 条 → 341，批次2 同日 A 侧再新增 2 条 → 343；1 条无关第三方 StarletteDeprecationWarning）；`tests/` 按职责分为六类：接口（TestClient 覆盖 19 条路由、`{code,message,data}` 结构、404/422/405/500 分支、games 新筛选、OpenAPI 元数据）、模块（`market` / `similar`（含 `diversify` 重排）/ `diversity` / `preference` / `predict` 的签名、字段、确定性、缓存与性能）、数据质量（用真实 `data/steam.db` 断言行数、无孤儿/重复、取值范围、v2/v3 字段与产物）、校验脚本（`test_validate.py`）、环境自检（`test_verify_env.py`）与端到端（`tests/e2e/test_e2e.py`：真实起 uvicorn 进程跑完 19 条路由 + 错误包 + 8 并发）。
- 测试只读数据库，不写库；前端 UI 自动化（Playwright，**99 条** = 35 条原有 + 27 条批次1验收用例 `tests/e2e/specs/07-acceptance.spec.js` + 18 条批次2验收用例 `tests/e2e/specs/08-next-batch.spec.js` + 7 条批次3文案/排版用例 `tests/e2e/specs/09-copy.spec.js` + 10 条批次4/5中英并排、版式与收尾用例 `tests/e2e/specs/10-i18n.spec.js`（I1–I9、L1） + 2 条封面修复用例 `tests/e2e/specs/02-games.spec.js`（分页封面正常显示、封面偶发失败自动重试））在 `tests/e2e/specs/`，由 B 维护（2026-12-25 B 修复批次1 合入 `a17b126` 后复验 62 passed；2026-12-26 B 批次2 PR #6 合入 `84f53ff` 后 80 passed；2026-12-26 B 批次3 PR #7 合入 `411ea59` 后 A 侧只读复验 87 passed；2026-12-26 B 批次4 PR #8 合入 `81f85fe` 后 A 侧只读复验 95 passed；2026-12-26 B 批次5 PR #10 合入 `a65a162` 后 A 侧只读复验 97 passed；2026-12-28 B 封面修复 PR #11 合入 `5f6f3a1` 后 A 侧复验 99 passed）。

### 跑看板与 UI 自动化（B 交付，2026-12-24 合入）

```bash
# 看板（Vue3 + Vite，默认 127.0.0.1:5173，/api 代理到 127.0.0.1:8000，需先启动 API）
cd frontend
npm ci
npm run dev          # 开发服务；npm run build 产出 frontend/dist

# UI 自动化（Playwright，99 条 = 35 条原有 + 27 条批次1验收用例 07-acceptance.spec.js + 18 条批次2验收用例 08-next-batch.spec.js + 7 条批次3用例 09-copy.spec.js + 10 条批次4/5用例 10-i18n.spec.js（I1–I9、L1） + 2 条封面修复用例 02-games.spec.js（分页封面正常显示、封面偶发失败自动重试）；自动拉起 8000 后端与 5173 前端；浏览器优先本机 Chrome，无 Chrome 自动回退 Edge）
cd tests/e2e
npm ci
npx playwright test  # 期望 99 passed（35 条原有 + 27 条批次1验收 + 18 条批次2验收 + 7 条批次3 C1–C7 + 10 条批次4/5 I1–I9/L1 + 2 条封面修复，约 3 分钟）；可用 PYTHON / PLAYWRIGHT_CHANNEL 覆盖解释器与浏览器通道
```

### 一键启动（Docker，B 交付，2026-12-24 合入）

```bash
docker compose -f deploy/docker-compose.yml up -d --build   # api(:8000) + web(:8080, nginx 反代 /api)
# 打开 http://127.0.0.1:8080 ；自检见 deploy/README.md
```

- `deploy/`：`Dockerfile.api`（python:3.13-slim + libgomp1 + 内置 `data/steam.db` 与 `data/processed/`，非 root，HEALTHCHECK）、`Dockerfile.web`（node:22-alpine 构建 → nginx:1.27-alpine 托管 + `/api` 反代）、`docker-compose.yml`（无 volume；数据更新 = 重建镜像）、`nginx.conf`、`README.md`、`.env.example`
- 注（v3.7）：`Dockerfile.api` 已 COPY `data/game_media.json`（`COPY data/game_media.json ./data/game_media.json`，位于 `data/processed/` 之后）→ 容器内封面/截图正常返回；A 机无 Docker 守护进程未重建镜像复测，若该文件缺失则降级为 `header_image=null`、`screenshots=[]`（接口不报错，详见 `deploy/README.md`）
- 根 `.dockerignore`（构建上下文 = 仓库根）：排除 `data/raw`、`frontend/node_modules`、`tests`、`docs` 等；**不排** `data/`、`*.db`、`deploy/`
- 验证状态（2026-12-25）：B 本机实跑通过（api healthy、web Up、`http://127.0.0.1:8080/api/health` code=0）；**A 机无 Docker 守护进程，容器未在 A 机复测**
- 详见 `deploy/README.md`（含自检清单与常见问题）

### 重新生成评论汇总与主题

```bash
D:/anaconda3/python.exe scripts/analyze_reviews_baseline.py
D:/anaconda3/python.exe scripts/review_topics.py
D:/anaconda3/python.exe scripts/merge_review_topics.py
# 可选参数：--db data/steam.db --out data/processed/review_analysis_summary.json
```

## 目录结构

```
steam-analytics/
├─ data/                              steam.db 与 processed/ 入库；raw/ 原始数据不入 Git
│  ├─ raw/
│  │  ├─ steam_dataset/               games.csv、reviews_everyinfra.parquet（原始大数据集缓存）
│  │  ├─ steamspy/                    page_*.json、manifest.json（5,000 款游戏快照）
│  │  ├─ reviews/                     {appid}/page_*.json、manifest.json（100 款 × 500 条评论）
│  │  └─ steamspy_live/               A-2 实时 SteamSpy 数据（仅用于时效性对比，不作主数据源）
│  ├─ processed/                      model_positive_rate.joblib、model_pre_release.joblib、model_metrics.json、
│  │                                  model_calibration.json、review_analysis_summary.json、review_topics.json、
│  │                                  vader_validation.json、review_quality.json、live_vs_snapshot.json、
│  │                                  recommend_eval.json、recommend_eval_v3.json、market_extra.json、market_v3.json、
│  │                                  api_bench.json、model_error_analysis.json、exp_model_improve.json、
│  │                                  exp_model_text_robust.json、exp_recommend_mmr.json、exp_model_threshold.json、
│  │                                  exp_model_regression.json、exp_model_regression_robust.json
│  ├─ game_media.json                  v3.7：封面/截图 URL 索引（约 2.9 MB，按 appid；不进 steam.db）
│  └─ steam.db                        SQLite：games（v3 共 31 列）/ game_tags / reviews / review_summary
├─ scripts/
│  ├─ collect_dataset.py              游戏数据：FronkonGames 官方数据集 → 前 5000 款（含 v2 8 列 + v3 5 列）
│  ├─ collect_reviews_dataset.py      评论数据：everyinfra 数据集 → 100 款 × 500 条抽样
│  ├─ etl.py                          清洗入库（games / game_tags / reviews）
│  ├─ validate.py                     数据质量校验（30 项，--strict 可作门禁）
│  ├─ schema.sql                      数据库表结构
│  ├─ analyze_reviews_baseline.py     评论分析 baseline（VADER + 正/负关键词 + 长度分桶 + VADER 校验）→ review_summary
│  ├─ review_topics.py                差评主题聚类（TF-IDF + NMF，K=10）→ review_topics.json
│  ├─ merge_review_topics.py          合并主题占比到 review_summary.topics
│  ├─ review_quality_report.py        评论数据质量报告（D6）
│  ├─ compare_live_vs_snapshot.py     实时抓取 vs 官方快照一致性对比（D4）
│  ├─ analyze_market_v3.py            v3 市场洞察（AI 披露 / DLC 结构 / 详情覆盖）→ market_v3.json
│  ├─ build_game_media.py             v3.7 图片索引：games.csv 的 Header image / Screenshots → data/game_media.json
│  ├─ bench_market.py                 市场模块冷/热耗时基准
│  ├─ bench_api.py                    接口性能基准（真实 uvicorn：19 路由 cold/warm + 并发）→ api_bench.json
│  ├─ verify_env.py                   环境与数据自检（依赖 / 库行数 / 产物 / 模型维度 / 路由数）
│  ├─ exp_model_improve.py            模型改进对照实验（平滑 / 别名归一 / 简介文本特征）→ exp_model_improve.json
│  ├─ exp_model_text_robust.py        文本特征稳健性复验（5 个 split 种子）→ exp_model_text_robust.json
│  ├─ exp_recommend_mmr.py            MMR 多样性重排全量评估（λ 对照）→ exp_recommend_mmr.json
│  ├─ exp_model_threshold.py          阈值扫描与误判成本实验（0.30–0.70 / FP:FN 成本比）→ exp_model_threshold.json
│  ├─ exp_model_regression.py         回归 / 三档分类对照实验（排序 AUC、F1/Acc、配对 bootstrap）→ exp_model_regression.json
│  ├─ exp_model_regression_robust.py  回归 / 三档分类多 split 种子稳健性复验（5 种子）→ exp_model_regression_robust.json
│  ├─ eval_model_errors.py            模型错误分析（混淆矩阵 / FP-FN Top10 / 分组错误率）→ model_error_analysis.json
│  ├─ eval_recommend.py               相似推荐类型一致性评估（hit@10 / Jaccard / 稀有类型）
│  ├─ eval_recommend_quality.py       推荐质量扩展评估（分桶 / 多样性 / 冷启动 / 偏好）→ recommend_eval_v3.json
│  └─ eval_model_calibration.py       模型概率校准与开发商历史分组评估 → model_calibration.json
├─ src/
│  ├─ analysis/market.py              市场指标（12 个函数：overview / by_year / by_genre / price_bands /
│  │                                  positive_rate_distribution / top_tags / top_games /
│  │                                  metacritic_vs_positive_rate / publisher_concentration /
│  │                                  ai_disclosure / dlc_structure / detail_coverage；按 db mtime 缓存）
│  ├─ recommend/similar.py            相似推荐（标签 TF-IDF + 余弦相似度，单次 < 1s；含 shared_tags / reason；可选 diversify MMR 重排）
│  ├─ recommend/diversity.py          MMR 多样性重排纯函数 mmr_rerank（标签 Jaccard 冗余度，λ 可调；默认 0.7）
│  ├─ recommend/preference.py         偏好推荐（硬过滤 + 打分：标签 0.5 / 好评率 0.3 / 拥有量 0.2；含 score_breakdown；全库快照缓存 + 两阶段打分）
│  ├─ model/features.py               特征构造（全特征 76 维 + 发售前 90 维；开发商历史上下文缓存）
│  ├─ model/train.py                  训练（全特征 + 发售前双模型、时间外/滚动验证、三模型对比）
│  ├─ model/predict.py                预测（predict_positive_rate / predict_pre_release / get_model_metrics；模型缓存）
│  └─ api/main.py                     FastAPI 入口（19 条路由，统一返回包 + 全局异常处理 + 结果缓存）
├─ frontend/                          看板前端（Vue3 + ECharts + Element Plus + Vite；B 交付）
│  ├─ src/views/                      四页：OverviewView / GamesView / GameDetailView / PreferenceView / ReviewsView
│  ├─ src/api/index.js                统一 API 封装（{code,message,data} 解包）
│  └─ vite.config.js                  开发端口 5173，/api 代理 127.0.0.1:8000
├─ tests/                             接口、模块、数据质量、校验脚本自动化测试（pytest）
│  └─ e2e/                            真实 uvicorn 端到端（Pytest：19 路由 + 错误包 + 并发）+ Playwright UI 自动化（specs/，99 条 = 35 条原有 + 27 条批次1验收用例 07-acceptance.spec.js + 18 条批次2验收用例 08-next-batch.spec.js + 7 条批次3用例 09-copy.spec.js + 10 条批次4/5用例 10-i18n.spec.js（I1–I9、L1） + 2 条封面修复用例 02-games.spec.js（分页封面正常显示、封面偶发失败自动重试））
├─ docs/                              文档（索引见 `docs/README.md`：需求底稿、接口契约、API 文档、模型评估、推荐评估、评论数据质量、实时性对比、B 交接/任务书/联动清单等）
├─ deploy/                            Docker 一键启动（B 交付）：Dockerfile.api / Dockerfile.web / nginx.conf / docker-compose.yml / README.md
├─ .dockerignore                      构建上下文排除项（仓库根；不排 data/、*.db、deploy/）
├─ requirements.txt
└─ README.md
```

## 数据来源与局限

### 数据来源

| 数据 | 来源 | 许可 | 快照/采集时间 | 规模 |
|---|---|---|---|---|
| 游戏元数据 | **FronkonGames/steam-games-dataset** 官方 `games.csv`（经 hf-mirror 下载） | MIT | 数据集快照 **2026-12-20**，采集 2026-12-23/24 | 全量 156,468 款，按评论数取**前 5,000** 款；`game_tags` 95,130 行、462 个标签；v2 8 列 + v3 5 列（简介/官网/DLC 数/AI 披露） |
| 英文评论 | **everyinfra/steam-player-reviews-dataset**（`data/dataset.parquet`） | CC-BY-4.0 | 采集 2026-12-23 | 原始约 639 万条；抽样 **100 款 × 500 = 50,000 条**（`seed=42`） |
| 封面 / 截图（v3.7） | 同一份 `games.csv` 的 `Header image` / `Screenshots` 列（Steam CDN URL 原样） | MIT | 同 2026-12-20 快照 | `data/game_media.json`：5000 款全部有键；`header_image` 非空 4996（缺 4 款：91700 / 203290 / 210770 / 461430），`screenshots` 5000 款全有（每款 2–3 张，共 14,998 条，最多 3 张） |

- 采集清单（含快照时间、抽样参数、app 列表）分别写入 `data/raw/steamspy/manifest.json` 与 `data/raw/reviews/manifest.json`。
- 评论抽样规则：`review_score ∈ {1, -1}`、文本长度 ≥ 15、剔除 Steam 模板 `Early Access Review`、非 ASCII 占比 < 5%、同游戏同文本去重、每款随机 500 条；`review_id` 由 `ev_{appid}_{文本哈希}` 生成。

### 局限（报告与页面需注明）

1. **时效性**：游戏数据为 **2026-12-20 快照**，价格、在线人数、好评率会随时间变化；报告与页面需注明快照日期。实时 SteamSpy 数据仅用于时效性对比，不作主数据源。
2. **评论无时间戳**：`reviews.timestamp` 恒为 0，无法做评论量/情感的时间趋势，也不能做时间切分验证；`review_summary.date` 固定为 `'all'`，`/api/analytics/reviews` 的 `trend` 恒为空数组，不能当时间趋势解读。同时无游玩时长（`playtime_forever=0`）、无 `steamid`，无法做用户级分析。
3. **抽样偏差**：评论覆盖 100 款高评论量游戏、每款 500 条；抽样好评率与全量好评率（`games.positive_rate`）**平均绝对偏差 4.27pp**（最大 31.45pp：Batman™: Arkham Knight）。总体好评率一律以 `games.positive_rate` 为准。
4. **模板与重复**：原始数据中 **15.75%** 为模板文本 `Early Access Review`，已在上游剔除；剔除模板后同游戏重复文本约 **14.95%**（疑似复读，不能断言“刷评”）。入库样本内模板与同游戏重复均为 0；跨游戏相同文本 75 组 168 条（通用短句，属正常现象）。
5. **长度偏差**：长评更偏向差评（`<50字` 91.66% 好评 → `50-149字` 89.46% → `150-499字` 84.96% → `500字+` 79.28% 好评），评论长度分布需结合该偏差解读。
6. **情感分为词典法**：VADER 与玩家点赞的严格一致率 **74.01%**（宽松 75.21%），前端展示情感分需标注“词典法，仅供参考”；页面总体口碑请用玩家真实 `voted_up` 好评率。
7. **标签无计数**：`game_tags.tag_count` 目前全为 1（官方 CSV 的 Tags 只有标签名），标签热度以“覆盖游戏数”衡量；库中没有精确的 `Roguelike` 标签，前端请使用 `/api/analytics/tags` 返回的真实标签。
8. **模型局限**：全特征模型依赖热度/时长类特征（解释现状，不能用于未上市新游）；发售前模型第一重要特征是开发商历史口碑（0.4571），但无历史组时间外 AUC 0.7890 与有历史组 0.7827 相当；2025 年滚动 AUC 降至 0.7381（样本仅 194 款）、2026 仅 14 款；概率校准已评估（ECE 0.0373 / 0.0400，<0.05，可信），但近期年份不确定性更高，预测结果仅作参考。
9. **市场分析局限**：Metacritic 仅 38.6%（1,930 款）游戏有分，结论只代表有媒体评分的游戏；发行商按原始字符串分组（多发行商未拆分）。
10. **AI 披露口径**：`uses_ai=1` 指开发商在 Steam 商店页**披露**使用 AI（109/5000 = 2.18%），未披露不等于未使用；披露组平均好评率 0.8066 低于未披露组 0.8437，但**相关不等于因果**（披露组含 PUBG 等大型在线游戏，且 2024 年后披露要求才生效）；按年份 2023 2.84% / 2024 6.22% / 2025 8.25%（n=194）/ 2026 14.29%（n=14，样本少）。
11. **DLC 与详情字段**：DLC 数量 5 档好评率 0.8381 / 0.8633 / 0.8329 / 0.8167 / 0.8155（0 / 1-2 / 3-5 / 6-20 / 21+），差异有限、仅作描述不作因果；`about_the_game` 覆盖 99.46%（4,973 款）、`website` 79.12%（3,956 款）。
12. **推荐多样性重排（可选）**：`diversify=true` 的离线收益是全量均值（Top10 类型两两 Jaccard 0.5124 → 0.4534，−11.51%），**逐游戏不保证**（如 Terraria 105600 该值 0.6165 → 0.6469 略升）；相关性有真实代价（genre_jaccard 0.5483 → 0.5223）；标签数 ≤8 的冷启动组 genre_jaccard 降 0.0385，建议该场景不开启。默认关闭。
13. **模型改进实验未集成**：贝叶斯平滑（m=5 ΔAUC +0.0010）、开发商别名归一（ΔAUC −0.0065~−0.0098）、简介文本 TF-IDF（单次 split +0.0078，5 个种子均值 −0.0022）均未达“AUC +0.005 且 Brier 不升”门槛，生产特征保持 76/90 维不变（详见 `docs/模型评估.md` §11–§12）。
14. **分类阈值保持 0.5**：F1 最优阈值为发售前 0.40（F1 +0.0048）/ 全特征 0.35（+0.0058），0.35–0.55 区间 F1 波动 ≤0.01（发售前 0.0048 / 全特征 0.0097）；误判成本比 1:1~1:0.5 时最优阈值 0.56–0.70、1:2~1:3 时 0.30–0.34，方向相反且为测试集内选择，分组阈值两 split 不一致，因此不改生产阈值（详见 `docs/模型评估.md` §14）。
15. **回归与三档分类未替代二分类**：直接回归 `positive_rate`（MAE 0.0677 / 0.0817，排序 AUC +0.0069 / +0.0034，但按 0.8 判定 F1 降 0.0082 / 0.0015）与三档分类（A 口径 Acc 0.6670 / 0.6269；B 口径 high 即 ≥0.8，F1 +0.0057 / +0.0027 但 Precision 降约 0.02）均未稳定超过二分类，生产模型保持二分类不变（详见 `docs/模型评估.md` §15）。
16. **封面与截图（v3.7）**：`header_image` / `screenshots` 是上游快照（2026-12-20）里的 Steam CDN 直链，**不落库、不代理、不转存**，CDN 链接可能随上游更新失效（前端需占位/兜底）；**4 款无封面**（91700 / 203290 / 210770 / 461430 → `null`，截图仍返回）；**62 款**游戏的资源 URL 指向同系列其它 appid 目录（上游原样，未修正）；封面文件名有 `header.jpg`（4833 款）与 `header_alt_assets_<N>.jpg`（163 款）两种。

## 协作

- 主分支 `main` 只放可运行版本，不直接 push。
- 分支命名：A 用 `a/xxx`，B 用 `b/xxx`。
- **数据已入库**（2026-12-24 起）：`data/steam.db` 与 `data/processed/` 随仓库分发，`git pull` 即可，不再传数据包；`data/raw/`（约 1.2GB 原始抓取数据）、`.env` 仍不入库（见 `.gitignore`）。单文件 `steam.db` 约 45MB，GitHub 单文件上限 100MB 内可直接托管。
- 详细规范见 `docs/Steam项目_总计划.md` 与 `docs/Steam项目_代码协作与合并规范.md`；给 B 的联动说明见 `docs/B联动清单_1224.md`（含 v3 追加）；历史数据包 `B数据包_steam数据与模型_v3.zip` 仅作离线备份，正常协作以仓库内 `data/` 为准。
