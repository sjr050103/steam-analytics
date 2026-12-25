# B 交接：评论数据、接口与前端对接

> 日期：2026-12-24（v3 口径）｜ 读者：队友 B（评论分析 / 前端 / 测试 / Docker）｜ 维护：A
> 配套：`docs/API文档.md`（含各路由真实响应示例）、`docs/接口契约.md`、`docs/需求底稿.md`、`docs/评论数据质量.md`（数据质量数字以它为准）、`docs/B联动清单_1224.md`（12-24 v2 + **v3 追加**联动清单）
> 本文只写"可以直接照做"的约定与口径；接口实现以 `src/api/main.py` 为准，若与本文不一致请回报 A。
> **2026-12-25 更新**：口径跟进 `docs/API文档.md` v3.7 / `docs/接口契约.md` v3.7（2026-12-25）——`/api/analytics/tags` 的 `top` 上限 100→500（见 §4.3）、`/api/predict/{appid}` 新增 `decision_threshold: 0.5`（见 §4.4）、422 `message` 全中文、`achievements`/`required_age` 口径（见 `docs/接口契约.md` v3.6）；**v3.7 图片字段**：`/api/games`、`/api/games/{appid}`、`/api/analytics/top-games`、`/api/recommend/similar/{appid}`、`/api/recommend/preference` 的条目末尾新增 `header_image`（Steam 封面 URL 或 `null`），详情另新增 `screenshots`（0–3 张，可能为 `[]`），见 §4.4 表与 `docs/API文档.md` §1.5；自动化测试现状 **341 passed**（约 48s；12-24 为 202，A 侧 v3.6 四条口径 + 代码复核共新增 129 条 → 331，v3.7 图片字段再新增 10 条 → 341）。下方带日期（2026-12-24）的时点记录保留原样。

## 0. 一页速览

> **⚠️ 2026-12-24 更新（数据入库）**：`data/steam.db` 与 `data/processed/` 已纳入 Git，B 直接 `git pull` 即可，不再需要解压数据包；`data/raw/` 仍不入库。


- `reviews` 表已入库 **50,000 条 / 100 款游戏**（每款恰好 500 条），来源 everyinfra 评论数据集（CC-BY-4.0），**无时间戳、无游玩时长、无 steamid**。
- `games` 5000 款（v2 新增 `metacritic, achievements, windows, mac, linux, categories, languages_count, required_age` 8 列；**v3 新增 `about_the_game, website, dlc_count, uses_ai, ai_disclosure` 5 列，共 31 列**）、`game_tags` 95130 行（462 个标签，`tag_count` 全为 1）。
- 评论分析脚本：`scripts/analyze_reviews_baseline.py`（A 交付，B 可直接跑或改）；产出 `review_summary` 表（**100 行**，`date='all'`，新增 `positive_keywords`、`topics` 两列）+ `data/processed/review_analysis_summary.json`。**当前状态：v2 已落地，`review_summary` 已有 100 行**；配套 `data/processed/review_topics.json`（K=10 主题）、`data/processed/vader_validation.json`（VADER 一致率校验）。
- 接口：**19 条路由**（v3 新增 `GET /api/analytics/ai`、`GET /api/analytics/reviews/samples`）。`GET /api/analytics/reviews?appid=` 含 `length_distribution`、`positive_keywords`、`topics`、`vader_agreement`；`GET /api/analytics/reviews/games` 返回 100 款（支持 `limit`）；`GET /api/analytics/metacritic`、`GET /api/analytics/publishers`、`GET /api/analytics/ai`；`GET /api/predict/{appid}` 含 `pre_release` 与 `decision_threshold`（0.5，判档阈值；`threshold` 0.8 为正类定义）；相似/偏好推荐新增 `shared_tags`/`reason`、`score_breakdown`（`reason` 文案为“玩家拥有”，`owners` 为拥有量权重）。其余见 `docs/API文档.md` 与 `docs/B联动清单_1224.md` 的“v3 追加”。
- **前端口径红线**：页面上的"总体好评率"一律用 `games.positive_rate`（全量口径）；评论模块的"抽样好评率"必须标注"抽样 500 条"；**不得写"刷评"**；AI 披露组好评率差异只是相关不是因果。

---

## 1. 已就绪的数据

### 1.1 `reviews` 表（50,000 条 / 100 款）

| 字段 | 类型 | 实际情况与说明 |
|---|---|---|
| `review_id` | TEXT PK | 规则 `ev_{appid}_{md5(appid + ":" + review_text)[:16]}`，如 `ev_105600_54baa7da51b70329`；由 `scripts/collect_reviews_dataset.py` 生成，全局唯一 |
| `appid` | INTEGER | 100 款游戏，每款 **500** 条 |
| `steamid` | TEXT | **全部为空字符串 `''`**（原始数据集没有用户 ID）→ 做不了用户级去重/检测 |
| `voted_up` | INTEGER | 真实推荐标签：1=好评，0=差评（50,000 条中 43423 好评 / 6577 差评，整体 86.85% 好评） |
| `timestamp` | INTEGER | **全部为 0（无真实时间戳）** → 不能做时间趋势/按日期聚合；`review_summary.date` 固定 `'all'` |
| `playtime_forever` | INTEGER | **全部为 0** → 不能做"游玩时长 vs 好评率"分析 |
| `review_text` | TEXT | 英文评论文本，长度 15–8000 字符，中位长度 135 字；入库前已剔除 `Early Access Review` 模板、非 ASCII 占比 ≥5% 的文本、同游戏重复文本；跨游戏相同文本 75 组 168 条（正常现象，非同一游戏内重复） |

数据来源与抽样脚本：`scripts/collect_reviews_dataset.py`（everyinfra/steam-player-reviews-dataset，CC-BY-4.0，原始约 639 万条；按 `review_score ∈ {1,-1}`、长度 ≥15、剔除模板、非 ASCII 占比 <5%、同游戏同文本去重过滤后，取评论量前 100 款、每款随机抽 500 条，`seed=42`）。原始入库 JSON 在 `data/raw/reviews/{appid}/page_*.json`。

### 1.2 100 款有评论的游戏（抽样好评率 vs 全量好评率）

"抽样好评率" = `reviews.voted_up` 均值（仅 500 条样本）；"全量好评率" = `games.positive_rate`；偏差 = 抽样 − 全量（百分点 pp）。

> **完整 100 款逐款对照表见 `docs/评论数据质量.md` §3**（唯一口径，勿手抄/伪造全表）。下表仅摘录偏差最大的几款便于核对：

| appid | 名称 | 评论数 | 抽样好评率 | 全量好评率 | 偏差(pp) |
|---|---|---|---|---|---|
| 208650 | Batman™: Arkham Knight | 500 | 57.20% | 88.65% | **-31.45** |
| 12210 | Grand Theft Auto IV: The Complete Edition | 500 | 60.20% | 82.48% | -22.28 |
| 271590 | Grand Theft Auto V Legacy | 500 | 67.60% | 87.41% | -19.81 |
| 218620 | PAYDAY 2 | 500 | 70.60% | 89.91% | -19.31 |
| 214950 | Total War: ROME II - Emperor Edition | 500 | 71.20% | 87.24% | -16.04 |
| 275850 | No Man's Sky | 500 | 67.60% | 83.13% | -15.53 |
| 381210 | Dead by Daylight | 500 | 64.00% | 79.05% | -15.05 |
| 4000 | Garry's Mod | 500 | 81.80% | 96.80% | -15.00 |
| 268500 | XCOM® 2 | 500 | 71.00% | 84.75% | -13.75 |

- **平均绝对偏差 4.27pp**（100 款实测，脚本 `scripts/review_quality_report.py`）；偏差为负（抽样低于全量）65 款、为正 35 款。
- 偏差最大的是 **Batman™: Arkham Knight（appid 208650，−31.45pp）**；其次 Grand Theft Auto IV（−22.28pp）、Grand Theft Auto V Legacy（−19.81pp）、PAYDAY 2（−19.31pp）、Total War: ROME II（−16.04pp）。
  > 注：本表与 `docs/评论数据质量.md` 为脚本实测口径（唯一口径），旧稿数字已作废，统一以 100 款实测为准。
- 偏差方向以"抽样偏低"为主（好评越高的游戏越容易抽到更多差评/中性评价），因此**抽样好评率不能当作游戏总体好评率**。

### 1.3 `games` 与 `game_tags`

- `games`：5000 款，来源 FronkonGames 官方 `games.csv`（2026-12-20 快照）；`positive_rate = positive/(positive+negative)`，无 NULL。v2 新增 8 列：`metacritic`（0 表示无媒体评分）、`achievements`、`windows`、`mac`、`linux`、`categories`（逗号分隔）、`languages_count`、`required_age`；**v3 新增 5 列**：

| 字段 | 类型 | 实际情况与说明 |
|---|---|---|
| `about_the_game` | TEXT | 商店页游戏简介英文纯文本（约 1.8k 字）；**4973/5000 有值（99.46%）**，空串表示无简介 |
| `website` | TEXT | 官网 URL；**3956/5000 有值（79.12%）**，空串不显示链接 |
| `dlc_count` | INTEGER | DLC 数量，范围 0–1066；均值 5.25、中位 1、总 DLC 26257；**有 DLC 的游戏 2907 款**（无 DLC 2093 款） |
| `uses_ai` | INTEGER | 0/1：是否在 Steam 商店页披露使用 AI（来自 games.csv 的 Uses AI 列）；**109 款为 1（2.18%）** |
| `ai_disclosure` | TEXT | AI 披露原文，仅 `uses_ai=1` 的 109 款有文本，其余为空串 |

  - `GET /api/games/{appid}` 自动返回全部 31 列 + `tags` + `categories_list`（数组，原 `categories` 字符串保留）+ `reviews_total`。
  - v3 相关口径：披露组（n=109）平均好评率 0.8066 / 中位 0.8262 / 均价 10.88；未披露组（n=4891）0.8437 / 0.8761 / 8.65——**仅相关，不能写成因果**；DLC 5 档（`0 / 1-2 / 3-5 / 6-20 / 21+`）款数 2093 / 1660 / 561 / 507 / 179，好评率 0.8381 / 0.8633 / 0.8329 / 0.8167 / 0.8155，差异只是描述。详见 `docs/B联动清单_1224.md` v3-6。
- `game_tags`：95130 行、462 个标签；`tag_count` **全为 1**（官方 CSV 只有标签名、没有计数），所以标签排序在计数相同时按字母序。
- 标签命名注意：库里**没有精确的 `Roguelike`**。想筛肉鸽类请用真实标签：`Action Roguelike`（197 款）、`Rogue-like`（365 款）、`Rogue-lite`（318 款）、`Roguelike Deckbuilder`（45 款）、`Traditional Roguelike`（11 款）、`Roguevania`（9 款）。前端下拉/示例请从 `GET /api/analytics/tags` 或 `GET /api/games/{appid}` 的 `tags` 取真实值，不要硬编码不存在的标签。

---

## 2. 评论数据局限与口径（写代码/写报告都要遵守）

1. **无时间戳** → FR5 已改为"情感分布 + **评论长度分布** + 差评关键词"；接口 `trend` 字段保留但恒为 `[]`（时间趋势待未来拿到带时间戳数据再做）。前端不要画"评论量趋势"折线图，可放一个空状态提示。
2. **无游玩时长 / 无 steamid** → 不做"游玩时长 vs 好评率"、不做用户级行为分析；`playtime_forever` 全 0、`steamid` 全空，前端不要展示这两个字段。
3. **模板已剔除**：原始命中行中 **15.75%** 是 Steam 模板 `Early Access Review`（实测 809,626 条，脚本口径），抽样脚本已剔除（同时剔除长度 <15、非 ASCII 占比 ≥5%、同游戏重复文本）；入库样本内同游戏重复文本为 0；跨游戏相同文本 75 组 168 条（通用短句出现在不同游戏，属正常现象）。
4. **长评更偏差评**：按当前入库 `reviews` 表实测（50,000 条 / 100 款，长度=字符数，中位 135 字）：`<50字` 91.66% → `50-149字` 89.46% → `150-499字` 84.96% → `500字+` 79.28%（好评率，条数 10,073 / 16,474 / 15,113 / 8,340），越长越偏负面；以 D6 `docs/评论数据质量.md` 为准。解读时只写“长评样本中差评占比更高”，**不要推断“长评用户更苛刻”或因果**。
5. **疑似复读/模板污染，不得断言“刷评”**：原始数据剔除模板后同游戏重复文本的冗余行占 **14.95%**（落在重复组内的全部行占 27.77%，两种口径均见 `docs/评论数据质量.md`），疑似复读；入库样本已按同游戏文本去重；由于缺 steamid/时间戳/票数（`review_votes` 列损坏不可用），做不了用户级检测，报告与页面措辞只能写“疑似复读/样本偏差/需谨慎解读”，**禁止写“刷评”“水军”等结论**。
6. **总体好评率口径**：总览页、详情页、排行榜、口碑页的游戏总体口碑一律用 `games.positive_rate`；`/api/analytics/reviews?appid=` 里的 `length_distribution[].positive_rate` 与 `sentiment_distribution` 是**抽样 500 条**口径，展示时必须标注"抽样 500 条评论"。
7. **VADER 一致率**：`vader_agreement` 为全局指标（n=50000）：严格一致率 **0.7401**、宽松 **0.7521**；严格口径下正类 P 0.9121 / R 0.7907 / F1 0.8471，负类 P 0.3196 / R 0.4055 / F1 0.3575。VADER 仅作词典法参考，差评一律以 `voted_up=0` 为准。
8. **Metacritic 覆盖**：仅 **1930 款**有媒体评分（coverage 0.386）；Pearson 0.5209 / Spearman 0.4926 / 平均绝对差 10.41pp；分歧 Top3：C&C4 −47.33pp、Viridi +45.99pp、FNAF4 +42.34pp。展示必须标注样本量。
9. **AI 披露（v3）**：`uses_ai=1` 仅表示开发商在 Steam 商店页披露使用 AI，**109/5000=2.18%**；披露组平均好评率 0.8066 vs 未披露 0.8437，只能写“披露组略低”，**不能写成“AI 导致好评率低”**；`by_year` 2023 年 2.84%、2024 年 6.22%、2025 年 8.25%（n=194）、2026 年 14.29%（**n=14，仅 2 款披露**），2025/2026 样本少，不要外推；`by_genre` 前 10 中 Early Access 披露率最高（10.75%）。
10. **DLC 分档（v3）**：5 档 `0/1-2/3-5/6-20/21+` 好评率 0.8381/0.8633/0.8329/0.8167/0.8155，**差异不显著、仅相关**，与价格/体量混杂，不能写“DLC 越多口碑越差”。
11. **拥有量不是销量（v3 文案修正）**：`owners_mid` 是玩家拥有量，偏好推荐 `reason` 为“约 N 万玩家拥有 / 约 N 玩家拥有 / 拥有量未知”，`score_breakdown.owners` 为拥有量权重 20%，不要写“销量”。
12. **评论样本（v3）**：`/api/analytics/reviews/samples` 返回抽样 500 条内的短评样本（优先 80–400 字符，text ≤500 字符），不是全量评论，展示时仍需标注“抽样 500 条评论”。

---

## 3. `review_summary` 表写入约定（B1 评论分析）

### 3.1 表结构（已存在，不要改表结构）

```sql
CREATE TABLE review_summary (
    appid INTEGER NOT NULL,
    date TEXT NOT NULL,
    review_count INTEGER DEFAULT 0,
    positive_rate REAL,
    sentiment_score REAL,
    negative_keywords TEXT,
    positive_keywords TEXT,
    topics TEXT,
    PRIMARY KEY (appid, date)
);
```

> v2 新增两列：`positive_keywords`（好评 TF-IDF 关键词 JSON 数组）、`topics`（差评主题占比 JSON 数组，元素 `{"topic_id", "name", "share"}`）。

### 3.2 写入约定

- 每款游戏 **1 行**，共 **100 行**；`date` 固定为字符串 `'all'`；用 `INSERT OR REPLACE INTO review_summary (...) VALUES (...)`。
- `review_count`：该游戏在 `reviews` 表中的条数（当前均为 500）。
- `positive_rate`：`voted_up` 均值，`round(x, 4)`（**抽样口径**，不是 `games.positive_rate`）。
- `sentiment_score`：每条评论 VADER `compound`（[-1,1]）的均值，`round(x, 4)`。
- `negative_keywords`：JSON 数组字符串，`json.dumps(list[str], ensure_ascii=False)`；无差评写 `"[]"`。
- `positive_keywords`：好评（`voted_up=1`）文本 TF-IDF 权重最高的 10 个关键词，JSON 数组字符串；无好评写 `"[]"`。
- `topics`：该游戏差评在全局 K=10 主题上的占比，JSON 数组字符串，元素 `{"topic_id": int, "name": str, "share": float}`（按 `share` 降序，`share` 保留 4 位）；无差评时仍写 10 个主题、`share` 全为 0（当前库内 appid 8930 即如此）。主题名称/代表词/全局占比来自 `data/processed/review_topics.json`。
- **只允许写 `review_summary` 表**，不得改表结构、不得写其他表；其余表只读（`sqlite3.connect('file:data/steam.db?mode=ro', uri=True)`；写 `review_summary` 时单独用可写连接）。
- 脚本产出另写 `data/processed/review_analysis_summary.json`（给前端/报告用）：`{"generated_at", "apps": [{"appid", "name", "review_count", "positive_rate", "sentiment_score", "sentiment_distribution": {"positive", "neutral", "negative"}, "length_distribution": [{"bucket", "reviews", "positive_rate"}], "negative_keywords": [...], "positive_keywords": [...], "topics": [...]}]}`（实际结构以脚本产出的 json 为准）。

### 3.3 分析口径（baseline 已按此实现，B 可改进但保持字段语义）

- **VADER 情感分**：`from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer`；`compound = sia.polarity_scores(text)["compound"]`；分类：`compound >= 0.05` → positive，`<= -0.05` → negative，其余 neutral（仅用于 summary json 的情感分布展示，`review_summary` 表里没有分布字段）。
- **差评定义**：用真实标签 `voted_up = 0`，**不要**用 VADER 的 negative 当差评。
- **差评关键词**：对每款游戏的差评文本做 TF-IDF：`TfidfVectorizer(ngram_range=(1,2), stop_words="english", token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z']+\b", max_features=2000)`，文本先把 `♥` 替换为空格并转小写；取权重均值最高的 **10 个** 关键词/短语。
- **长度分桶**（按字符数，固定 4 档顺序）：`"<50字"`、`"50-149字"`、`"150-499字"`、`"500字+"`（左闭右开，最后一档含 500 及以上）；每档 `{"bucket", "reviews": int, "positive_rate": float|None}`，`positive_rate` = 该档 `voted_up` 均值 round 4，0 条为 `None`。
- **正/负关键词**：对每款游戏的好评 / 差评分别做 TF-IDF（参数同差评关键词），各取权重最高的 10 个词，分别写入 `positive_keywords` / `negative_keywords`。
- **差评主题聚类**：对全部差评（6577 条）做 K=10 主题聚类，全局主题名称与占比：综合体验与剧情 27.91%、Bug与崩溃 23.32%、运行与联机 13.21%、价格与性价比 6.84%、内容与定价 6.69%、劝退与购买建议 6.20%、玩法与重复性 5.00%、DLC与内容更新 3.91%、内购与付费 3.65%、性能与优化 3.27%（脚本 `scripts/review_topics.py`，输出 `data/processed/review_topics.json`）。每款游戏的 `topics[].share` 为该款差评的主题分布，不是全局占比。
- **VADER 一致率校验**：`scripts/analyze_reviews_baseline.py` 产出 `data/processed/vader_validation.json`；以玩家 `voted_up` 为真值，VADER 严格口径（中性算未命中）一致率 0.7401、宽松口径（positive/negative 命中即算）0.7521，n=50000。

### 3.4 baseline 脚本

- 路径：`scripts/analyze_reviews_baseline.py`（A 已交付，可直接运行；B 可在此基础上改进）。
- 用法：`D:/anaconda3/python.exe scripts/analyze_reviews_baseline.py`（可选 `--db`、`--out`，无参数可跑）。
- 运行后自检：

```bash
D:/anaconda3/python.exe -c "import sqlite3; c=sqlite3.connect('file:data/steam.db?mode=ro',uri=True); print(c.execute('select count(*) from review_summary').fetchone())"
# 期望 (100,)
D:/anaconda3/python.exe scripts/validate.py   # 仍应全 PASS、warnings=0
```

- B 可在此基础上改进（例如：关键词权重/频次、停用词表、按差评数加权等），但需保持：`review_summary` 的 100 行、`date='all'`、字段语义不变；`/api/analytics/reviews` 的返回结构不变。若需新增字段/改表结构，先同步 A 并更新 `docs/接口契约.md`。

---

## 4. 接口说明（前端直接对接）

统一返回包：`{"code": 0, "message": "ok", "data": ...}`（响应头 `Content-Type: application/json; charset=utf-8`）；错误也统一为 `{code, message, data: null}`，HTTP 状态码与 `code` 一致：404 游戏不存在/未匹配路由（`接口不存在：GET /api/nope`）、405 方法不允许（`方法不允许：PUT /api/health`）、422 参数错误、500 模块未就绪/模型未训练/未捕获异常（`服务内部错误：TypeError`），**不再返回 FastAPI 默认的 `{"detail": ...}`**（v3 增强）。CORS 已开 `allow_origins=["*"]`，本地前端（如 Vite `localhost:5173`）可直接请求 `http://127.0.0.1:8000`，或用 Vite proxy 转发 `/api`。全部路由的真实响应示例见 `docs/API文档.md`（v3.6，若与本文不一致以 `src/api/main.py` 为准）。

### 4.1 `GET /api/analytics/reviews?appid={appid}`

返回 `data` 字段：

| 字段 | 类型 | 来源与含义 |
|---|---|---|
| `appid` | int | 请求的 appid |
| `name` | str | `games.name` |
| `sentiment_distribution` | `{"positive": int, "negative": int}` | 来自 `reviews.voted_up` 的计数（抽样 500 条口径：positive = `voted_up=1` 条数，negative = `voted_up=0` 条数；**注意不是 VADER 的正/中/负**，也没有 neutral 字段） |
| `avg_sentiment_score` | float \| null | 来自 `review_summary.sentiment_score` 的均值（VADER compound 均值，round 4）；`review_summary` 无数据时为 `null` → 需先跑 D1/B1 脚本 |
| `trend` | list | **恒为 `[]`**（无时间戳；D2 契约规定保留字段、返回空数组） |
| `top_keywords` | `[{"keyword": str, "count": int}]` | 来自 `review_summary.negative_keywords`（JSON 数组解析后按关键词聚合，按 `count` 降序、`keyword` 升序取前 15）；`date='all'` 单行时每个关键词 `count` 都是 1，前端可直接展示关键词标签/词云，**不要把 count 当频次做比例图** |
| `positive_keywords` | `list[str]` | 来自 `review_summary.positive_keywords`（好评 TF-IDF 关键词，最多 10 个，按权重顺序）；与 `top_keywords` 一起做正/负双词云或双标签列 |
| `topics` | `[{"topic_id": int, "name": str, "share": float, "top_words": list[str]}]` | 来自 `review_summary.topics` + `data/processed/review_topics.json` 的全局主题元信息；`share` 为该主题在本款差评中的占比（0–1，按 `share` 降序），可直接画主题占比/饼图；无差评时仍返回 10 项、`share` 全为 0（当前库内 appid 8930 如此） |
| `vader_agreement` | `{"n": int, "strict_accuracy": float, "lenient_accuracy": float, "note": str}` \| null | 全局 VADER 与玩家点赞一致率（来自 `data/processed/vader_validation.json`）：n=50000、严格 0.7401、宽松 0.7521；文件缺失时为 `null`。**不是单款游戏指标** |
| `length_distribution` | `[{"bucket": str, "reviews": int, "positive_rate": float\|null}]` | 来自 `reviews` 表按 `length(review_text)` 分 4 档（固定顺序 `<50字`、`50-149字`、`150-499字`、`500字+`，左闭右开，最后一档含 500+），每项 `reviews` 为条数、`positive_rate` 为该档 `voted_up` 均值 round 4（0 条为 null）；4 档条数之和 = 该游戏 `reviews` 条数（500）。**D2 已合入** |

- 错误分支：`appid` 不存在 → HTTP 404，`{"code": 404, "message": "游戏 {appid} 不存在", "data": null}`（超大 appid 如 999999999 同样返回 404 统一包）；`appid` 非整数 → 422（统一返回包 `{code, message, data}`）。
- 说明：`length_distribution` 与 `/api/analytics/reviews/games` 已随 D2 合入 `src/api/main.py`；`trend` 恒为 `[]`（不把 `date='all'` 当时间点返回）。
- 真实响应示例（`GET /api/analytics/reviews?appid=105600`，取自 `docs/API文档.md` 实测）：

```json
{
  "code": 0, "message": "ok",
  "data": {
    "appid": 105600, "name": "Terraria",
    "sentiment_distribution": {"positive": 487, "negative": 13},
    "avg_sentiment_score": 0.5272,
    "trend": [],
    "top_keywords": [
      {"keyword": "game", "count": 1}, {"keyword": "gone", "count": 1},
      {"keyword": "isnt", "count": 1}, {"keyword": "just", "count": 1},
      {"keyword": "just lousy", "count": 1}, {"keyword": "play", "count": 1},
      {"keyword": "slimes", "count": 1}, {"keyword": "slimes suck", "count": 1},
      {"keyword": "suck", "count": 1}, {"keyword": "work", "count": 1}
    ],
    "positive_keywords": ["game", "fun", "minecraft", "terraria", "like", "good", "play", "great", "best", "hours"],
    "topics": [
      {"topic_id": 1, "name": "Bug与崩溃", "share": 0.3847, "top_words": ["..."]},
      {"topic_id": 3, "name": "运行与联机", "share": 0.3846, "top_words": ["..."]},
      {"topic_id": 0, "name": "综合体验与剧情", "share": 0.0769, "top_words": ["..."]}
    ],
    "vader_agreement": {"n": 50000, "strict_accuracy": 0.7401, "lenient_accuracy": 0.7521,
                        "note": "VADER 词典法与玩家点赞的一致率（严格口径：中性算未命中），仅供参考"},
    "length_distribution": [
      {"bucket": "<50字", "reviews": 119, "positive_rate": 0.9748},
      {"bucket": "50-149字", "reviews": 188, "positive_rate": 0.9787},
      {"bucket": "150-499字", "reviews": 132, "positive_rate": 0.9621},
      {"bucket": "500字+", "reviews": 61, "positive_rate": 0.9836}
    ]
  }
}
```

### 4.2 `GET /api/analytics/reviews/games?limit=100`

- 返回 `data` 为列表（**100 条**，仅含有评论的游戏；`limit` 默认 100、范围 1–100）：`[{"appid": int, "name": str, "reviews": int, "positive_rate": float}]`。
- `reviews` = `reviews` 表条数（当前全部为 500）；`positive_rate` = **`games.positive_rate`（全量口径）**；按 `reviews` 降序、`appid` 升序（全部 500 条 → 实际按 appid 升序）。
- 用途：口碑页/预测页的游戏下拉选择器。前端可直接用它的 `positive_rate` 展示"总体好评率"，不要用抽样评论好评率。

### 4.3 `GET /api/analytics/tags?top=20`

- 返回 `[{"tag": str, "games": int, "avg_positive_rate": float|null}]`，按 `games` 降序、`tag` 升序；`top` 默认 20、静默收敛范围 **1–500**（v3.6，原 1–100）。
- 用途：总览页 Top 标签条形图、偏好页标签下拉（全部标签 462 个，接口上限 500，传 `top=500` 可一次取全；`top=100` 仍返回 100 条）。
- 注意：没有精确 `Roguelike`；`tag_count` 全为 1。

### 4.4 其余路由（共 19 条，详见 `docs/API文档.md`；v3 新两条见 4.5 / 4.6）

| 方法 | 路径 | 用途 | 关键字段 |
|---|---|---|---|
| GET | `/api/health` | 健康检查（v3 增强） | `status`（`up`/`degraded`）、`version`("0.3.0")、`db_exists`、`model_exists`、`pre_release_model_exists`、`reviews`(50000) |
| GET | `/api/games` | 游戏列表/搜索/筛选/排序/分页 | `q, tag, developer, publisher, uses_ai, has_dlc, min_metacritic, min_price, max_price, min_score, sort=reviews\|positive_rate\|price\|release_year\|ccu, order=asc\|desc, page, page_size` → `{total, page, page_size, items}`（每个 `items[i]` 末尾另有 `header_image`，v3.7）；非法 `sort`/`order`/价格/`min_score`/`min_metacritic` 返回 422（v3 新增 `developer`/`sort`/`order`，v3.1 新增 `publisher`/`uses_ai`/`has_dlc`/`min_metacritic`） |
| GET | `/api/games/{appid}` | 游戏详情 + 标签（v3 新增 5 列 + `categories_list`） | `games.*`（v2 8 列 + **v3 `about_the_game, website, dlc_count, uses_ai, ai_disclosure`**）+ `tags: [str]` + `categories_list: [str]` + `reviews_total` + `header_image`（string\|null，v3.7）+ `screenshots`（string[]，0–3 张，可能为 `[]`，v3.7）；不存在 404 |
| GET | `/api/recommend/similar/{appid}` | 相似推荐 TopN（`top` 默认 10，上限 50；`diversify` 默认 false，true 时 MMR 重排 λ=0.7） | `{appid, name, diversify, lambda, items: [{appid, name, score, common_tags, shared_tags, reason, positive_rate, price, release_year, genres, header_image}]}`；`shared_tags` 最多 5 个，`reason` 为中文可直接展示；`diversify=true` 时 items 的 `score` 不再降序；不存在 404 |
| POST | `/api/recommend/preference` | 偏好推荐 | 请求体 `{tags, price_min, price_max, min_positive_rate, free_only, top}` → `{total_candidates, items: [{appid, name, score, score_breakdown: {tag_match, positive_rate, owners}, matched_tags, reason, positive_rate, price, release_year, genres, owners_mid, header_image}]}`；`reason` 文案“约 N 万玩家拥有”（v3 修正）；`price_min > price_max` 返回 422（v3） |
| GET | `/api/analytics/overview` | 市场总览 | `total_games, total_tags, avg_positive_rate, avg_price, avg_playtime_minutes, free_games, paid_games, year_min, year_max, top_genres` |
| GET | `/api/analytics/price` | 价格带分布（固定 7 档） | `[{band, games, avg_positive_rate, avg_owners_mid}]` |
| GET | `/api/analytics/year` | 按年份 | `[{year, games, avg_positive_rate, avg_price, total_reviews}]` |
| GET | `/api/analytics/genre?top=10` | 按品类 | `[{genre, games, avg_positive_rate, avg_price, avg_playtime_minutes}]` |
| GET | `/api/analytics/positive-rate` | 好评率分布（固定 5 档） | `[{bucket, games}]` |
| GET | `/api/analytics/top-games?top=10&by=reviews` | 排行（`by`: reviews/positive_rate/ccu） | `[{appid, name, positive_rate, price, release_year, ccu, reviews_total, owners_mid, header_image}]`（`header_image` 为 v3.7 新增） |
| GET | `/api/predict/{appid}` | 好评率预测（全特征 + 发售前） | `{appid, name, probability, threshold, decision_threshold, label, predicted_class, feature_importance: [{feature, importance}], pre_release: {appid, name, probability, threshold, decision_threshold, label, predicted_class} \| null}`；`threshold` 恒 0.8（正类定义：好评率 ≥ 0.8），`decision_threshold` 恒 0.5（v3.6 新增，判档阈值，`predicted_class`/`label` 按 `probability >= decision_threshold` 判定）；不存在 404，模型缺失 500 |
| GET | `/api/analytics/metacritic` | Metacritic 媒体评分 vs 玩家好评率 | `{n, coverage_rate, pearson, spearman, mean_abs_diff_pp, median_abs_diff_pp, buckets: [{metacritic_band, n, avg_positive_rate}], top_divergences: [{appid, name, metacritic, positive_rate, diff_pp}]}`（n=1930，coverage 0.386） |
| GET | `/api/analytics/publishers` | 发行商评论量集中度 | `{total_publishers, total_reviews, top_publishers: [{publisher, games, reviews, share}], cr5, cr10, cr20, hhi}`（2369 家、总评论 137,764,372、CR5 0.245 / CR10 0.3233 / CR20 0.4179 / HHI 228.2） |
| GET | **`/api/analytics/ai`**（v3 新增） | AI 披露 + DLC 结构 + 详情覆盖度 | `{ai_disclosure, dlc, detail_coverage}`，见 4.5 |
| GET | **`/api/analytics/reviews/samples`**（v3 新增） | 好评/差评评论样本 | `?appid=&n=3`（n 1–10）→ `{appid, name, positive_total, negative_total, positive: [{review_id, text, voted_up}], negative: [...]}`，见 4.6 |

> **v3.7 图片字段（前端对接）**：上表 5 条路由（`/api/games`、`/api/games/{appid}`、`/api/analytics/top-games`、`/api/recommend/similar/{appid}`、`/api/recommend/preference`）的条目末尾新增 `header_image`（string\|null；Steam 封面 URL，直接 `<img :src="it.header_image" loading="lazy">`；缺失为 `null`——当前 4 款：`91700` / `203290` / `210770` / `461430`，需前端占位）；`GET /api/games/{appid}` 末尾另有 `screenshots`（string[]，0–3 张，可能为 `[]`，位于 `header_image` 之后）。图片是 Steam CDN 直链，**不落库、不走后端代理**；`data/game_media.json` 缺失/损坏时统一 `null` / `[]`，接口不报错。旧字段与顺序均未变，B 已有代码不改也不会崩。

### 4.5 `GET /api/analytics/ai`（v3 新增）

返回 `data` 字段（真实响应，节选）：

```json
{"code": 0, "message": "ok", "data": {
  "ai_disclosure": {
    "total_games": 5000, "disclosed": 109, "share": 0.0218,
    "review_rate": {
      "disclosed": {"n": 109, "avg_positive_rate": 0.8066, "median_positive_rate": 0.8262, "avg_price": 10.88},
      "not_disclosed": {"n": 4891, "avg_positive_rate": 0.8437, "median_positive_rate": 0.8761, "avg_price": 8.65}
    },
    "by_year": [{"year": 2025, "games": 194, "disclosed": 16, "share": 0.0825},
                {"year": 2026, "games": 14, "disclosed": 2, "share": 0.1429}],
    "by_genre": [{"genre": "Indie", "games": 2670, "disclosed": 57, "share": 0.0213}, ... 前 10],
    "disclosed_games": [{"appid": 578080, "name": "PUBG: BATTLEGROUNDS", "release_year": 2017,
                         "positive_rate": 0.6054, "ai_disclosure": "Our team uses AI tools..."}, ... 前 10]
  },
  "dlc": {
    "total_games": 5000, "total_dlc": 26257, "mean": 5.25, "median": 1.0, "max": 1066, "games_with_dlc": 2907,
    "buckets": [
      {"bucket": "0", "games": 2093, "avg_positive_rate": 0.8381, "avg_price": 7.07, "avg_owners_mid": 1347568.08},
      {"bucket": "1-2", "games": 1660, "avg_positive_rate": 0.8633, "avg_price": 8.87, "avg_owners_mid": 1638271.08},
      {"bucket": "3-5", "games": 561, "avg_positive_rate": 0.8329, "avg_price": 9.9, "avg_owners_mid": 1523859.18},
      {"bucket": "6-20", "games": 507, "avg_positive_rate": 0.8167, "avg_price": 11.94, "avg_owners_mid": 2223905.33},
      {"bucket": "21+", "games": 179, "avg_positive_rate": 0.8155, "avg_price": 13.09, "avg_owners_mid": 3904972.07}
    ]
  },
  "detail_coverage": {"total_games": 5000, "about_non_empty": 4973, "website_non_empty": 3956,
                      "ai_disclosure_non_empty": 109, "about_coverage": 0.9946, "website_coverage": 0.7912}
}}
```

- `by_year` 含 1997–2026 每年（无披露年份 `share=0.0`）；`by_genre` 固定前 10；`disclosed_games` 前 10。
- 静态同源数据：`data/processed/market_v3.json`；口径红线见 §2 第 9–10 条（相关不等于因果、2025/2026 样本少）。

### 4.6 `GET /api/analytics/reviews/samples?appid=105600&n=2`（v3 新增）

返回 `data` 字段：

| 字段 | 类型 | 含义 |
|---|---|---|
| `appid` / `name` | int / str | 游戏 appid 与名称 |
| `positive_total` / `negative_total` | int | 该游戏 `reviews` 中 `voted_up=1` / `voted_up=0` 的总条数（抽样 500 条口径） |
| `positive` / `negative` | `[{review_id, text, voted_up}]` | 好评 / 差评各最多 `n` 条；优先取长度 80–400 字符的评论（按 `review_id` 升序），不足 n 条时按长度升序补齐；`text` 最多 500 字符；`voted_up` 为布尔值 |

- `n` 自动收敛到 1–10（默认 3）；游戏不存在返回 404；**无评论游戏（如 730）返回 HTTP 200 空数组**：`positive_total=0, negative_total=0, positive=[], negative=[]`。
- 真实响应示例（105600 Terraria，n=2，节选）：

```json
{"code": 0, "message": "ok", "data": {
  "appid": 105600, "name": "Terraria", "positive_total": 487, "negative_total": 13,
  "positive": [{"review_id": "ev_105600_01f411f97e750670",
                "text": "Get minecraft add some awesome bosses a lot of custization a lot of rpg elements and tons of awesome loot and you get this amazing game, get some friends on a server and slay all the enemies 10/10 would play forever.",
                "voted_up": true}],
  "negative": [{"review_id": "ev_105600_0348b3665b133413",
                "text": "MY TERRARIA ISNT WORKING ALL IT SAYS IS Please Launch Game From Your Steam Client SOMEONE HELP ME!",
                "voted_up": false}]
}}
```

- 用途：口碑页“真实评论摘录”卡片（可选 P2）；样本来自抽样 500 条评论，展示时标注“抽样 500 条评论”，不要据此推断整体情感。

---

## 5. 前端四页与接口映射（照 `docs/需求底稿.md` §5，FR5 已改为长度分布）

| 页面 | 核心字段 | 接口 | 注意点 |
|---|---|---|---|
| 总览页 | 游戏总数、Top 标签、价格带分布、好评率分布、平均游玩时长（可加按年份/品类图）；v2 可加媒体评分一致性与发行商集中度；**v3 可选 P2：AI 披露卡片（`/api/analytics/ai` 的 `ai_disclosure`）与 DLC 结构（`dlc`）** | `GET /api/analytics/overview`、`GET /api/analytics/tags?top=20`、`GET /api/analytics/price`、`GET /api/analytics/positive-rate`（可选 `/year`、`/genre`、`/metacritic`、`/publishers`、**`/ai`**） | 好评率/价格带用全量口径；价格带 7 档、好评率 5 档顺序固定，图表不要重排；`/metacritic` 仅 1930 款必须标注样本量；发行商按评论量份额，Top20 + CR5/CR10/CR20/HHI；AI 披露相关不等于因果、2025 n=194 / 2026 n=14 样本少；DLC 档位差异仅描述 |
| 详情页 | 游戏元数据（含 v2 8 列 + **v3 5 列：简介/官网/DLC/AI 披露**）、标签、相似 Top10、共同标签、推荐理由 | `GET /api/games/{appid}`、`GET /api/recommend/similar/{appid}?top=10` | 支持从列表/搜索进入；`common_tags` 最多 3 个、`shared_tags` 最多 5 个；`reason` 为中文可直接展示；appid 不存在展示 404 空态；`about_the_game` 为空不显示、`website` 空串不显示、`uses_ai=1` 才显示 AI 披露徽标；`categories_list` 为数组 |
| 偏好页 | 标签多选、价格区间、免费开关、最低好评率、Top20 推荐列表、推荐理由、得分拆解 | `POST /api/recommend/preference`、`GET /api/analytics/tags`（标签选项） | 标签用真实标签（没有 `Roguelike`）；`min_positive_rate` 传 0–1 小数；`top` 1–100；请求体校验失败会返回 422（含 `price_min > price_max`）；`score_breakdown` 展示 tag_match/positive_rate/owners 三段得分（owners 为**拥有量** 20%，不是销量）；`reason` 文案为“约 N 万玩家拥有” |
| 口碑与预测页 | 游戏选择（100 款）、情感分布（正/负）、平均情感分、**评论长度分布**、差评关键词、好评关键词、差评主题、VADER 一致率、预测概率、档位、特征重要性、发售前模型；**v3 可选 P2：真实评论样本（`/api/analytics/reviews/samples`）** | `GET /api/analytics/reviews/games?limit=100`（下拉）、`GET /api/analytics/reviews?appid=`、`GET /api/predict/{appid}`（可选 **`/api/analytics/reviews/samples?appid=&n=3`**） | **v2**：情感分布 + 评论长度分布 + 正/负关键词双词云 + `topics` 主题占比 + `vader_agreement`（全局参考值）；`trend` 恒空不做趋势图（可放"暂无时间数据"提示）；长度分布 4 档固定顺序，画"条数柱状图 + 各档好评率折线"双轴；`top_keywords` 用标签/词云展示，不用 count 算占比；`sentiment_distribution` 是抽样 `voted_up` 计数，旁边标注"抽样 500 条"；预测概率/档位/特征重要性来自全特征模型（`feature_importance` 前 10，已归一），`pre_release` 展示发售前模型概率/档位（无特征重要性）；**v3 样本**：无评论游戏返回 200 空数组显示空态，样本需标注“抽样 500 条评论” |

**三条核心流程（验收要能走通）**：
1. 列表/搜索 → 进入某游戏详情 → 查看 Top10 相似游戏与推荐理由；
2. 偏好页选标签/价格/最低好评率 → 提交 → 返回 Top20 与理由；
3. 口碑与预测页选游戏 → 同时看到评论情感/长度分布/差评词 + 高口碑预测概率/特征重要性。

---

## 6. B 接下来要做的事

| 编号 | 任务 | 具体做法 | 依赖/验收 |
|---|---|---|---|
| B1 | 评论分析（VADER + TF-IDF 正/负词 + 主题 + 一致率 → `review_summary`） | 直接跑 `scripts/analyze_reviews_baseline.py`（及 `scripts/review_topics.py`、`scripts/merge_review_topics.py`），或在其基础上改进（保持 §3.2 字段语义）；确认 `review_summary` 100 行、`date='all'`、`negative_keywords`/`positive_keywords`/`topics` 为 JSON 数组字符串 | 依赖 v2 数据；验收：`SELECT COUNT(*) FROM review_summary` = 100；`/api/analytics/reviews?appid=105600` 的 `avg_sentiment_score`、`top_keywords`、`positive_keywords`、`topics` 非空；`validate.py` 全 PASS（warnings=0） |
| B2 | Vue3 + ECharts 四页看板 | 按 §5 映射实现总览/详情/偏好/口碑预测四页；统一 axios/fetch 封装处理 `{code, message, data}` 与 404/422/500 | 依赖 D2 接口冻结；四页本地可打开、三条核心流程走通 |
| B3 | UI / e2e 测试 | 用 Playwright/Cypress（或等价工具）覆盖四页加载与三条核心流程，含 404 空态与 `trend` 空状态 | 依赖 B2；测试可重复运行、不写库 |
| B4 | Docker 本地启动 | 前端构建 + FastAPI 服务（`uvicorn src.api.main:app --host 0.0.0.0 --port 8000`），挂载/打包 `data/steam.db`、`data/processed/model_positive_rate.joblib`；注意 `src/api/main.py` 用相对仓库根的 `ROOT` 定位 db 与模型 | 依赖 B2；`docker compose up` 后四页与接口可访问 |
| B5 | PPT 审核 | AI 出初稿后两人审；数据口径引用 `docs/模型评估.md`、`docs/评论数据质量.md`（D6）、`docs/API文档.md`、`docs/推荐评估.md` | 依赖 D5 文档 |
| B6（可选 P2） | v3 看板增强 | 详情页展示 `about_the_game`/`website`/`dlc_count`/`uses_ai`/`ai_disclosure`；总览页 AI 披露卡片（`/api/analytics/ai`）；口碑页评论样本卡片（`/api/analytics/reviews/samples`）；偏好页 `reason`/`owners` 文案改“玩家拥有/拥有量” | 不强制、不影响现有验收；口径守 §2 第 9–12 条 |

---

## 7. 启动与自检命令

```bash
# 仓库根：C:/Users/S1863/WorkBuddy/Steam项目/steam-analytics
# 1) 启动 API（默认 8000；前端联调用）
D:/anaconda3/python.exe -m uvicorn src.api.main:app --port 8000

# 2) 冒烟
curl "http://127.0.0.1:8000/api/health"              # 期望 version=0.3.0, reviews=50000
curl "http://127.0.0.1:8000/api/analytics/reviews?appid=105600"
curl "http://127.0.0.1:8000/api/analytics/reviews/games"
curl "http://127.0.0.1:8000/api/analytics/tags?top=10"
# v3 新增
curl "http://127.0.0.1:8000/api/analytics/ai"         # AI 披露 + DLC + 详情覆盖
curl "http://127.0.0.1:8000/api/analytics/reviews/samples?appid=105600&n=2"
curl "http://127.0.0.1:8000/api/games/730"            # 含 about_the_game/website/dlc_count/uses_ai/ai_disclosure/categories_list
curl "http://127.0.0.1:8000/api/nope"                 # 404 统一包：接口不存在：GET /api/nope

# 3) 跑评论 baseline（写 review_summary + review_analysis_summary.json）
D:/anaconda3/python.exe scripts/analyze_reviews_baseline.py

# 4) 数据校验（30 项全 PASS、warnings=0；可加 --strict）
D:/anaconda3/python.exe scripts/validate.py
D:/anaconda3/python.exe scripts/validate.py --strict

# 4.1) 环境与产物自检（依赖 / 库行数 / 13 个运行产物 / 模型 76·90 维 / 19 条路由；期望全 PASS、退出码 0）
D:/anaconda3/python.exe scripts/verify_env.py

# 5) 训练模型（一般不需要重训，模型与指标已在 data/processed/）
D:/anaconda3/python.exe -m src.model.train

# 6) 自动化测试（期望 341 passed≈48s，含真实 uvicorn e2e；2026-12-25 重跑；12-24 为 202，A 侧 v3.6 四条口径 + 代码复核共新增 129 条 → 331，v3.7 图片字段再新增 10 条 → 341）
D:/anaconda3/python.exe -m pytest tests -q
```

注意：仓库根之外启动 uvicorn 会找不到 `src` 与 `data/steam.db`；Windows 下 bash 路径用正斜杠。

---

## 8. 交接清单

- [ ] 已读本文 §2 口径与红线（总体好评率用 `games.positive_rate`、抽样 500 条需标注、不断言"刷评"、不做趋势）
- [ ] 已确认 `reviews` 50,000 条 / 100 款（每款 500）与字段现状（`timestamp` 全为 0、`steamid` 空、`playtime_forever`=0）
- [ ] 已跑通 `scripts/analyze_reviews_baseline.py`（或自行实现）→ `review_summary` 100 行、`date='all'`
- [ ] 已确认 `/api/analytics/reviews?appid=105600` 返回 `avg_sentiment_score` 非空、`top_keywords`/`positive_keywords`/`topics` 非空、`vader_agreement` 非空、`trend=[]`、`length_distribution` 4 档且条数之和 = 500
- [ ] 已确认 `/api/analytics/reviews/games` 返回 100 条（支持 `limit`）、`positive_rate` 为全量口径
- [ ] 已确认标签从真实数据取（没有 `Roguelike`，用 `Action Roguelike` / `Rogue-like` 等）
- [ ] 已确认 v2 接口均已合入（`length_distribution`、`positive_keywords`、`topics`、`vader_agreement`、`pre_release`、`shared_tags`、`score_breakdown`、`/metacritic`、`/publishers`、`reviews/games?limit`）
- [ ] 已确认 **v3** 接口已合入（`/api/analytics/ai`、`/api/analytics/reviews/samples`、`/api/games` 新参数 `developer/sort/order`（v3.1 追加 `publisher/uses_ai/has_dlc/min_metacritic`）、`/api/games/{appid}` 新 5 列 + `categories_list`、`/api/health` 新字段、404/405/500 统一错误包；**共 19 条路由**），数据包用 **`B数据包_steam数据与模型_v3.zip`**（旧包勿用），`pytest` **341 passed**（2026-12-25 重跑；12-24 为 202，v3.6 时点 331）、`validate.py` 30 项 PASS；**v3.7 图片字段**已合入（5 条路由末尾 `header_image`，详情另有 `screenshots` 0–3 张，缺 4 款封面为 `null`）
- [ ] 已读 v3 口径：AI 披露 109/5000=2.18%、披露组 0.8066 vs 未披露 0.8437 不是因果、2025 n=194 / 2026 n=14 样本少、DLC 5 档差异仅描述、reason 文案“玩家拥有”
- [ ] Vue3 四页按 §5 映射完成（FR5 用长度分布，不画趋势）
- [ ] 三条核心流程走通；UI/e2e 测试通过
- [ ] Docker 本地启动成功
- [ ] 与 A 对齐 `docs/评论数据质量.md`（D6）中的最终数字，再写入报告/PPT

---

## 9. 待确认 / 已知遗留

1. **D1 状态**：v2 已落地（`scripts/analyze_reviews_baseline.py` 可跑，`review_summary` 100 行，`data/processed/review_analysis_summary.json`、`review_topics.json`、`vader_validation.json` 已生成）。B 可复用或改进；改进后重跑并确认 `review_summary` 仍为 100 行、接口字段非空。
2. **D2 状态**：v2 已合入，**v3 已追加**（`src/api/main.py` 共 **19 条路由**：v2 的 `length_distribution`、`positive_keywords`、`topics`、`vader_agreement`、`reviews/games?limit`、`pre_release`、`shared_tags`、`score_breakdown`、`/metacritic`、`/publishers`，`trend` 恒为 `[]`；v3 的 `/api/analytics/ai`、`/api/analytics/reviews/samples`、`/api/games` 新参数、`/api/games/{appid}` 新 5 列 + `categories_list`、`/api/health` 新字段、404/405/500 统一错误包、`price_min > price_max` 返回 422）；真实响应以 `docs/API文档.md`（v3.7）实测为准，若与本文不一致以 `src/api/main.py` 为准。
3. **数字口径已统一（v2，100 款）**：旧稿中的“最大偏差 PAYDAY 2 −19.3pp”“模板 22.3%”“重复 19.7%”“15–49 字 89.2% → 500 字+ 72.9%”以及旧口径的全部质量数字均已作废；统一以 D6 脚本实测 `docs/评论数据质量.md` 为准：平均绝对偏差 4.27pp、最大 Batman™: Arkham Knight −31.45pp、模板 15.75%、重复冗余行 14.95%、长度分桶 91.66% → 89.46% → 84.96% → 79.28%、整体好评率 86.85%、中位长度 135 字、跨游戏相同文本 75 组 168 条。
4. **v2 新增口径**：VADER 严格一致率 0.7401 / 宽松 0.7521（n=50000）；差评主题 K=10（6577 条差评，综合体验与剧情 27.91% 居首）；发售前模型 CV AUC 0.8048 / 时间外 AUC 0.7882；Metacritic 仅 1930 款（coverage 0.386）。
5. `top_keywords[].count` 在 `date='all'` 单行下恒为 1（接口按汇总行计数聚合），前端不要把它当评论频次；若需要关键词权重/频次，可在 B1 的 `review_analysis_summary.json` 里另行输出，接口结构保持不变。
6. `game_tags.tag_count` 全为 1，标签排序并列时按字母序；相似推荐的 `common_tags` 取交集前 3 个、`shared_tags` 取前 5 个（当前实际为字母序）。
7. **v3 新增（2026-12-24 下午）**：`games` 新增 5 列（`about_the_game` 4973 款有值 99.46%、`website` 3956 款 79.12%、`dlc_count` 0–1066 均值 5.25、`uses_ai` 109 款 2.18%、`ai_disclosure` 仅 `uses_ai=1` 有文本）；新增路由 `/api/analytics/ai`（AI 披露 + DLC 5 档 + 详情覆盖）与 `/api/analytics/reviews/samples`（好评/差评各最多 n 条，n 1–10，无评论返回 200 空数组）；`/api/health` 新增 `version`("0.3.0")/`model_exists`/`pre_release_model_exists`/`reviews`，db 或模型缺失时 `status="degraded"`；`/api/games` 新增 `developer`/`sort`/`order` 与 422 校验；统一错误包覆盖 404/405/500；`reason` 文案改为“玩家拥有”；数据包 `B数据包_steam数据与模型_v3.zip`（processed 13 个运行产物，新增 `market_v3.json`、`model_calibration.json`、`recommend_eval_v3.json`；实验/基准产物 `exp_*.json`、`api_bench.json`、`model_error_analysis.json` 不打包，仓库内现有 6 个 `exp_*.json`）；测试 **202 passed**，`validate.py` 30 项 PASS 且支持 `--strict`；新增文档 `docs/推荐评估.md`、`docs/模型评估.md` §7（概率校准）与脚本 `scripts/analyze_market_v3.py`、`bench_market.py`、`eval_model_calibration.py`、`eval_recommend_quality.py`。
