# Steam 游戏市场分析与智能推荐系统

基于 Steam 公开数据的游戏市场分析与智能推荐系统，包含数据采集、清洗入库、市场分析、相似推荐、偏好推荐、好评率预测（双模型）和评论分析，配套 Vue3 可视化看板。

## 核心指标

- **数据规模**：5,000 款游戏（从全量 156,468 款按评论数取前 5,000），95,130 条游戏-标签关系、462 个标签；50,000 条英文评论（100 款 × 500 条）；封面 / 截图索引 `data/game_media.json`（封面 4,996 / 5,000，截图 5,000 款共 14,998 个 Steam CDN 链接）。
- **预测模型**：LightGBM 双模型——全特征模型（76 维，5 折 CV AUC 0.8137 / 留出 0.8247 / ECE 0.0373，解释现状）与发售前模型（90 维，CV AUC 0.8048 / 时间外 0.7882 / ECE 0.0400，只用发售前可得信息）。
- **推荐**：标签 TF-IDF + 余弦相似度的相似推荐（Top10 类型 Jaccard 0.5483，随机基线 0.2391）；偏好推荐（标签 0.5 / 好评率 0.3 / 拥有量 0.2 加权）；可选 MMR（λ=0.7）多样性重排（结果间类型重叠 −11.5%）。
- **接口**：FastAPI 19 条路由，统一返回 `{code, message, data}`，见 [`docs/API文档.md`](docs/API文档.md)。
- **测试**：`pytest tests -q` → 343 passed；Playwright UI 自动化 → 99 passed；`scripts/validate.py` 30 项全 PASS。
- **部署**：`docker compose -f deploy/docker-compose.yml up -d --build` 一键起 api（:8000）+ web（:8080，nginx 反代 `/api`）。

## 环境

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
pip install -r requirements.txt
```

所有命令均在仓库根目录 `steam-analytics/` 下执行。

## 快速开始

仓库已内置 `data/steam.db`、`data/processed/`（模型与评估产物）与 `data/game_media.json`，可直接从训练 / 启动开始；`data/raw/` 原始数据不入库，需要时按下例第 1 步重建。

```bash
# 1) 数据全流程（可选；首次约需下载 542MB CSV + 600MB parquet，之后走本地缓存）
python scripts/collect_dataset.py --limit 5000       # 游戏：按评论数取前 5,000 款
python scripts/collect_reviews_dataset.py            # 评论：100 款 × 500 条
python scripts/etl.py --rebuild                      # 清洗入库 → data/steam.db
python scripts/validate.py                           # 数据质量校验（30 项，warnings=0）
python scripts/analyze_reviews_baseline.py           # 评论情感 baseline（VADER + 关键词 + 长度分桶）
python scripts/review_topics.py                      # 差评主题聚类（TF-IDF + NMF，K=10）
python scripts/merge_review_topics.py                # 回填 review_summary.topics
python scripts/analyze_market_v3.py                  # 市场洞察 → market_v3.json
python scripts/build_game_media.py                   # 封面/截图索引 → data/game_media.json

# 2) 训练模型（全特征 + 发售前双模型）→ model_positive_rate.joblib / model_pre_release.joblib / model_metrics.json
python -m src.model.train

# 3) 启动 API（http://127.0.0.1:8000 ，交互文档 http://127.0.0.1:8000/docs ）
python -m uvicorn src.api.main:app --port 8000

# 4) 跑测试（含真实 uvicorn 的 tests/e2e）
python -m pytest tests -q
```

### 启动看板与 UI 自动化

```bash
cd frontend
npm ci
npm run dev            # http://127.0.0.1:5173 ，/api 代理到 127.0.0.1:8000（需先启动 API）；npm run build 产出 frontend/dist

cd tests/e2e
npm ci
npx playwright test    # 自动拉起 8000 后端与 5173 前端
```

### 环境自检

```bash
python scripts/verify_env.py    # 依赖、库行数、核心 JSON 产物、模型维度、19 条路由
```

### 预测模型要点

- 目标：`positive_rate >= 0.8` 记为正类（正类占比 0.7228）；样本 5,000。
- 全特征模型（76 维）：11 数值 + 15 genres + 50 tags，含 `average_forever`、`ccu`、`owners_mid` 等发售后市场表现；防泄漏：不使用 `positive` / `negative` / `positive_rate` 及其派生。
- 发售前模型（90 维）：13 数值（11 基础 + 2 开发商历史口碑）+ 15 genres + 12 categories + 50 tags；不含任何发售后字段，开发商历史口碑只用发行年份更早的作品。
- 未训练时 `GET /api/predict/{appid}` 返回 `code=500`（模型未训练）。

## 目录结构

```
steam-analytics/
├─ data/
│  ├─ steam.db                         SQLite：games（31 列）/ game_tags / reviews / review_summary
│  ├─ game_media.json                  封面/截图 URL 索引（约 2.9 MB，按 appid；不进 steam.db）
│  ├─ processed/                       模型 joblib、评估指标 JSON、评论分析产物
│  └─ raw/                             原始抓取数据（不入库，可由 scripts/collect_*.py 重建）
├─ scripts/                            采集、ETL、校验、评估与实验脚本
├─ src/
│  ├─ analysis/market.py               市场指标（12 个函数：总览 / 年份 / 类型 / 价格 / 好评率分布 / 标签 /
│  │                                   榜单 / 媒体评分 vs 玩家口碑 / 发行商集中度 / AI 披露 / DLC / 详情覆盖）
│  ├─ recommend/similar.py             相似推荐（标签 TF-IDF + 余弦；含 shared_tags / reason；可选 MMR 重排）
│  ├─ recommend/diversity.py           MMR 重排纯函数 mmr_rerank（λ 可调，默认 0.7）
│  ├─ recommend/preference.py          偏好推荐（硬过滤 + 加权打分 + score_breakdown）
│  ├─ model/features.py                特征构造（全特征 76 维 / 发售前 90 维）
│  ├─ model/train.py                   训练（双模型、时间外 / 滚动验证、模型对比）
│  ├─ model/predict.py                 预测入口（模型缓存）
│  └─ api/main.py                      FastAPI 入口（19 条路由、统一返回包、全局异常处理、结果缓存）
├─ frontend/                           看板前端（Vue3 + ECharts + Element Plus + Vite）
│  └─ src/views/                       五个页面：总览 / 游戏库 / 详情 / 偏好推荐 / 评论口碑
├─ tests/                              接口 / 模块 / 数据质量 / 校验脚本测试（pytest）
│  └─ e2e/                             真实 uvicorn 端到端 + Playwright UI 自动化
├─ docs/                               技术文档（索引见 docs/README.md）
├─ deploy/                             Docker 一键启动（api / web / nginx / compose）
└─ README.md
```

## 数据来源与局限

| 数据 | 来源 | 许可 | 快照/采集时间 | 规模 |
|---|---|---|---|---|
| 游戏元数据 | FronkonGames/steam-games-dataset 的 `games.csv` | MIT | 2026-12-20 快照，2026-12-23/24 采集 | 全量 156,468 款，取评论数前 5,000 款；标签关系 95,130 行、462 个标签 |
| 英文评论 | everyinfra/steam-player-reviews-dataset | CC-BY-4.0 | 2026-12-23 | 原始约 639 万条，抽样 100 款 × 500 = 50,000 条（seed=42） |
| 封面 / 截图 | 同 `games.csv` 的 Header image / Screenshots 列 | MIT | 2026-12-20 快照 | `data/game_media.json`，14,998 个 Steam CDN 链接 |

主要局限：

1. **时效性**：游戏数据为 2026-12-20 快照，价格、在线人数、好评率会随时间变化。
2. **评论无时间戳**：`reviews.timestamp` 恒为 0，且无游玩时长与用户 ID，不能做时间趋势或用户级分析。
3. **抽样偏差**：评论覆盖 100 款高评论量游戏、每款 500 条；抽样好评率与全量好评率平均绝对偏差 4.27pp（最大 31.45pp）。总体好评率一律以 `games.positive_rate` 为准。
4. **情感分为词典法**：VADER 与玩家点赞的严格一致率 74.01%，仅作参考；页面总体口碑以真实 `voted_up` 好评率为准。
5. **模型局限**：全特征模型依赖热度 / 时长类特征，只用于解释现状，不能用于未上市新游；发售前模型近期年份不确定性更高，预测结果仅作参考。
6. **市场分析**：Metacritic 仅 38.6%（1,930 款）游戏有分，结论只代表有媒体评分的游戏；发行商按原始字符串分组（多发行商未拆分）。
7. **AI 披露**：`uses_ai=1` 指开发商在商店页披露使用 AI（2.18%），未披露不等于未使用，相关不等于因果。
8. **封面与截图**：CDN 直链不落库、不代理，可能随上游更新失效；4 款无封面（返回 `null`），截图仍返回。

更完整的评估数据与说明见 `docs/` 下各技术文档。

## 文档

- [`docs/API文档.md`](docs/API文档.md)：19 条路由的请求 / 响应 / 错误码 / 字段来源
- [`docs/API性能.md`](docs/API性能.md)：接口级性能实测（cold / warm p50、p95、并发）
- [`docs/接口契约.md`](docs/接口契约.md)：模块函数签名、API 表、缓存约定
- [`docs/模型评估.md`](docs/模型评估.md)：双模型评估、概率校准、错误分析、阈值与对照实验
- [`docs/推荐评估.md`](docs/推荐评估.md)：相似推荐 / 偏好推荐离线评估、多样性重排实验
- [`docs/评论数据质量.md`](docs/评论数据质量.md)：评论抽样偏差、模板与长度偏差、VADER 校验
- [`docs/实时性对比.md`](docs/实时性对比.md)：实时抓取与官方快照一致性
- [`docs/需求底稿.md`](docs/需求底稿.md)：功能需求、页面-接口映射、数据字典
