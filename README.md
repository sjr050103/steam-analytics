# Steam 游戏市场分析与智能推荐系统

基于 Steam 公开数据的游戏市场分析与智能推荐系统，包含数据采集、清洗入库、市场分析、相似推荐、偏好推荐、好评率预测（双模型）和评论分析。

- 数据规模：**5,000 款游戏**（含 95,130 条游戏-标签关系、462 个标签）+ **50,000 条英文评论**（100 款游戏 × 500 条）
- 模型：LightGBM 双模型——全特征模型（5 折 CV AUC 0.8137 / 留出 0.8247，解释现状）+ **发售前模型**（CV AUC 0.8048 / 时间外 0.7882，只用发售前可得信息）
- 接口：FastAPI **17 条**路由，统一返回 `{code, message, data}`，详见 [`docs/API文档.md`](docs/API文档.md)
- 测试：`pytest tests -q` → **102 passed**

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
D:/anaconda3/python.exe scripts/validate.py                          # 数据质量校验（应输出 warnings=0）
D:/anaconda3/python.exe scripts/analyze_reviews_baseline.py          # 评论 baseline → review_summary（100 行）+ review_analysis_summary.json + vader_validation.json
D:/anaconda3/python.exe scripts/review_topics.py                     # 差评主题聚类（K=10）→ data/processed/review_topics.json
D:/anaconda3/python.exe scripts/merge_review_topics.py               # 把主题占比合并进 review_summary.topics
D:/anaconda3/python.exe scripts/review_quality_report.py             # 评论数据质量报告（可选）→ docs/评论数据质量.md

# 2) 训练模型（全特征 + 发售前双模型）→ model_positive_rate.joblib / model_pre_release.joblib / model_metrics.json
D:/anaconda3/python.exe -m src.model.train

# 3) 启动 API（http://127.0.0.1:8000 ，交互文档 http://127.0.0.1:8000/docs ）
D:/anaconda3/python.exe -m uvicorn src.api.main:app --port 8000

# 4) 跑测试
D:/anaconda3/python.exe -m pytest tests -q
```

## 数据流程

```
collect_dataset.py ──► data/raw/steamspy/page_*.json（5,000 款游戏 + tags + 8 个扩展字段）
        │
collect_reviews_dataset.py ──► data/raw/reviews/{appid}/page_*.json（100 款 × 500 条）
        │
        ▼
     etl.py ──► data/steam.db（SQLite：games / game_tags / reviews，review_summary 由分析脚本写入）
        │
        ▼
   validate.py ──► 完整性 / 唯一性 / 一致性 / 关联完整性 校验
        │
        ▼
analyze_reviews_baseline.py ──► review_summary（100 行，date='all'；VADER + 正/负关键词 + 长度分桶）+ review_analysis_summary.json + vader_validation.json
        │
review_topics.py ──► review_topics.json（TF-IDF + NMF，K=10 主题）
        │
merge_review_topics.py ──► 回填 review_summary.topics
```

| 步骤 | 脚本 | 输入 | 输出 |
|---|---|---|---|
| 1. 游戏数据 | `scripts/collect_dataset.py --limit 5000` | FronkonGames `games.csv`（自动下载并缓存到 `data/raw/steam_dataset/`） | `data/raw/steamspy/page_000..004.json`、`manifest.json`（按 `positive+negative` 降序取前 5000 款，含 metacritic/achievements/windows/mac/linux/categories/languages_count/required_age） |
| 2. 评论数据 | `scripts/collect_reviews_dataset.py` | `data/raw/steam_dataset/reviews_everyinfra.parquet`（639 万条，自动下载缓存）+ `data/steam.db` 的 games | `data/raw/reviews/{appid}/page_*.json`、`manifest.json`（选评论量前 100 款、每款随机抽 500 条，`seed=42`） |
| 3. 清洗入库 | `scripts/etl.py [--rebuild]` | 上两步原始 JSON + `scripts/schema.sql` | `data/steam.db`（`--rebuild` 先删旧库重建；`games` 用 `INSERT OR REPLACE`，`reviews` 用 `INSERT OR IGNORE` 按 `review_id` 去重） |
| 4. 质量校验 | `scripts/validate.py` | `data/steam.db` | 控制台 PASS/WARN 报告，验收要求 `warnings=0` |
| 5. 评论分析 | `scripts/analyze_reviews_baseline.py` | `reviews` 表（VADER 情感 + 好评/差评 TF-IDF 关键词 + 长度分桶 + VADER 与 `voted_up` 一致率） | `review_summary`（100 行，含 `positive_keywords`）、`data/processed/review_analysis_summary.json`、`data/processed/vader_validation.json` |
| 6. 主题聚类 | `scripts/review_topics.py` + `scripts/merge_review_topics.py` | `reviews` 表差评（`voted_up=0`） | `data/processed/review_topics.json`、`review_summary.topics` |
| 7. 质量报告 | `scripts/review_quality_report.py` | 原始 parquet + `reviews` 表 | `data/processed/review_quality.json`、`docs/评论数据质量.md` |
| 8. 实时对比 | `scripts/compare_live_vs_snapshot.py` | `data/raw/steamspy_live/`（A-2 实时采集）+ `data/steam.db` | `data/processed/live_vs_snapshot.json`、`docs/实时性对比.md` |

> 说明：数据文件（`data/`）不入库，需本地运行脚本生成或向 A 索取数据包；`review_summary` 由 `analyze_reviews_baseline.py` 写入、`merge_review_topics.py` 回填 `topics`，`etl.py` 不会清空它；`--rebuild` 重建库后需重新运行第 5、6 步。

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
- 健康检查：`GET http://127.0.0.1:8000/api/health` → `{"code":0,"message":"ok","data":{"status":"up","db_exists":true}}`
- 全部路由、参数、响应示例与错误码见 [`docs/API文档.md`](docs/API文档.md)。

### 训练模型（双模型）

```bash
D:/anaconda3/python.exe -m src.model.train
```

- 目标：`positive_rate >= 0.8` 记为正类（正类占比 0.7228）；样本 5,000。
- **全特征模型**（76 维）：11 数值 + 15 genres + 50 tags，含 `average_forever`、`ccu`、`owners_mid` 等发售后市场表现；防泄漏：不使用 `positive` / `negative` / `positive_rate` 及其派生。
- **发售前模型**（90 维）：11 数值（价格/年份/名称/成就/平台/类别/语言/年龄等）+ 2 开发商历史口碑 + 15 genres + 12 categories + 50 tags；**不含**任何发售后字段；开发商历史口碑严格只用发行年份更早的作品。
- 输出：`data/processed/model_positive_rate.joblib`、`data/processed/model_pre_release.joblib`、`data/processed/model_metrics.json`（全特征 CV/留出 + `pre_release` 的 CV / `temporal_2023` / `rolling` / `model_comparison`）。
- 未训练时 `GET /api/predict/{appid}` 返回 `code=500`（模型未训练）。

### 跑测试

```bash
D:/anaconda3/python.exe -m pytest tests -q
```

- 当前 **102 passed**；`tests/` 下按职责分为三类：接口（TestClient 覆盖 17 条路由、`{code,message,data}` 结构、404/422 分支）、模块（`market` / `similar` / `preference` / `predict` 的签名、字段、确定性、性能）、数据质量（用真实 `data/steam.db` 断言行数、无孤儿/重复、取值范围、v2 字段与产物等）。
- 测试只读数据库，不写库；`tests/e2e/` 为前端 UI 自动化测试（B 负责）。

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
├─ data/                              原始数据与处理结果（不入 Git）
│  ├─ raw/
│  │  ├─ steam_dataset/               games.csv、reviews_everyinfra.parquet（原始大数据集缓存）
│  │  ├─ steamspy/                    page_*.json、manifest.json（5,000 款游戏快照）
│  │  ├─ reviews/                     {appid}/page_*.json、manifest.json（100 款 × 500 条评论）
│  │  └─ steamspy_live/               A-2 实时 SteamSpy 数据（仅用于时效性对比，不作主数据源）
│  ├─ processed/                      model_positive_rate.joblib、model_pre_release.joblib、model_metrics.json、
│  │                                  review_analysis_summary.json、review_topics.json、vader_validation.json、
│  │                                  review_quality.json、live_vs_snapshot.json、recommend_eval.json、market_extra.json
│  └─ steam.db                        SQLite：games / game_tags / reviews / review_summary
├─ scripts/
│  ├─ collect_dataset.py              游戏数据：FronkonGames 官方数据集 → 前 5000 款（含 8 个扩展字段）
│  ├─ collect_reviews_dataset.py      评论数据：everyinfra 数据集 → 100 款 × 500 条抽样
│  ├─ etl.py                          清洗入库（games / game_tags / reviews）
│  ├─ validate.py                     数据质量校验
│  ├─ schema.sql                      数据库表结构
│  ├─ analyze_reviews_baseline.py     评论分析 baseline（VADER + 正/负关键词 + 长度分桶 + VADER 校验）→ review_summary
│  ├─ review_topics.py                差评主题聚类（TF-IDF + NMF，K=10）→ review_topics.json
│  ├─ merge_review_topics.py          合并主题占比到 review_summary.topics
│  ├─ review_quality_report.py        评论数据质量报告（D6）
│  ├─ compare_live_vs_snapshot.py     实时抓取 vs 官方快照一致性对比（D4）
│  └─ eval_recommend.py               相似推荐类型一致性评估（hit@10 / Jaccard / 稀有类型）
├─ src/
│  ├─ analysis/market.py              市场指标（9 个函数：overview / by_year / by_genre / price_bands /
│  │                                  positive_rate_distribution / top_tags / top_games /
│  │                                  metacritic_vs_positive_rate / publisher_concentration）
│  ├─ recommend/similar.py            相似推荐（标签 TF-IDF + 余弦相似度，单次 < 1s；含 shared_tags / reason）
│  ├─ recommend/preference.py         偏好推荐（硬过滤 + 打分：标签 0.5 / 好评率 0.3 / 销量 0.2；含 score_breakdown）
│  ├─ model/features.py               特征构造（全特征 76 维 + 发售前 90 维）
│  ├─ model/train.py                  训练（全特征 + 发售前双模型、时间外/滚动验证、三模型对比）
│  ├─ model/predict.py                预测（predict_positive_rate / predict_pre_release / get_model_metrics）
│  ├─ api/main.py                     FastAPI 入口（17 条路由，统一返回包）
│  └─ web/                            看板页面（Vue3 + ECharts，B 负责）
├─ tests/                             接口、模块、数据质量自动化测试（pytest；tests/e2e 为 UI 自动化测试）
├─ docs/                              文档（索引见 `docs/README.md`：需求底稿、接口契约、API 文档、模型评估、评论数据质量、实时性对比、B 交接/任务书/联动清单等）
├─ deploy/                            部署配置（Docker 等）
├─ requirements.txt
└─ README.md
```

## 数据来源与局限

### 数据来源

| 数据 | 来源 | 许可 | 快照/采集时间 | 规模 |
|---|---|---|---|---|
| 游戏元数据 | **FronkonGames/steam-games-dataset** 官方 `games.csv`（经 hf-mirror 下载） | MIT | 数据集快照 **2026-12-20**，采集 2026-12-23 | 全量 156,468 款，按评论数取**前 5,000** 款；`game_tags` 95,130 行、462 个标签；含 metacritic/achievements/平台/类别/语言等 8 个扩展字段 |
| 英文评论 | **everyinfra/steam-player-reviews-dataset**（`data/dataset.parquet`） | CC-BY-4.0 | 采集 2026-12-23 | 原始约 639 万条；抽样 **100 款 × 500 = 50,000 条**（`seed=42`） |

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
8. **模型局限**：全特征模型依赖热度/时长类特征（解释现状，不能用于未上市新游）；发售前模型强依赖开发商历史口碑（0.4571），2025 年滚动 AUC 降至 0.7381（样本仅 194 款）；概率未校准，预测结果仅作参考。
9. **市场分析局限**：Metacritic 仅 38.6%（1,930 款）游戏有分，结论只代表有媒体评分的游戏；发行商按原始字符串分组（多发行商未拆分）。

## 协作

- 主分支 `main` 只放可运行版本，不直接 push。
- 分支命名：A 用 `a/xxx`，B 用 `b/xxx`。
- 数据文件、`steam.db`、`.env` 不入库（见 `.gitignore`：`data/raw/`、`data/processed/`、`*.db` 均被忽略）。
- 详细规范见 `docs/Steam项目_总计划.md` 与 `docs/Steam项目_代码协作与合并规范.md`；给 B 的 v2 联动说明见 `docs/B联动清单_1224.md`。
