# B 交接：评论数据、接口与前端对接

> 日期：2026-12-23 ｜ 读者：队友 B（评论分析 / 前端 / 测试 / Docker）｜ 维护：A
> 配套：`docs/API文档.md`（D5a 并行编写，含各路由真实响应示例）、`docs/接口契约.md`、`docs/需求底稿.md`、`docs/评论数据质量.md`（D6 并行编写，数据质量数字以它为准）
> 本文只写"可以直接照做"的约定与口径；接口实现以 `src/api/main.py` 为准，若与本文不一致请回报 A。

## 0. 一页速览

- `reviews` 表已入库 **15000 条 / 30 款游戏**（每款恰好 500 条），来源 everyinfra 评论数据集（CC-BY-4.0），**无时间戳、无游玩时长、无 steamid**。
- `games` 5000 款、`game_tags` 95130 行（462 个标签，`tag_count` 全为 1）。
- 评论分析 baseline 脚本：`scripts/analyze_reviews_baseline.py`（A 交付，B 可直接跑或改）；产出 `review_summary` 表（30 行，`date='all'`）+ `data/processed/review_analysis_summary.json`。**当前状态：D1 已落地，`review_summary` 已有 30 行、`review_analysis_summary.json` 已生成**；B 可直接复用，或在此基础上改进。
- 接口：`GET /api/analytics/reviews?appid=`（D2 后含 `length_distribution`）、`GET /api/analytics/reviews/games`（有评论的 30 款）、`GET /api/analytics/tags`（真实标签）；其余见 `docs/API文档.md`。
- **前端口径红线**：页面上的"总体好评率"一律用 `games.positive_rate`（全量口径）；评论模块的"抽样好评率"必须标注"抽样 500 条"；**不得写"刷评"**。

---

## 1. 已就绪的数据

### 1.1 `reviews` 表（15000 条 / 30 款）

| 字段 | 类型 | 实际情况与说明 |
|---|---|---|
| `review_id` | TEXT PK | 规则 `ev_{appid}_{md5(appid + ":" + review_text)[:16]}`，如 `ev_105600_54baa7da51b70329`；由 `scripts/collect_reviews_dataset.py` 生成，全局唯一 |
| `appid` | INTEGER | 30 款游戏，每款 **500** 条 |
| `steamid` | TEXT | **全部为空字符串 `''`**（原始数据集没有用户 ID）→ 做不了用户级去重/检测 |
| `voted_up` | INTEGER | 真实推荐标签：1=好评，0=差评（15000 条中 13276 好评 / 1724 差评，整体 88.5% 好评） |
| `timestamp` | INTEGER | **全部为 NULL** → 不能做时间趋势/按日期聚合；`review_summary.date` 固定 `'all'` |
| `playtime_forever` | INTEGER | **全部为 0** → 不能做"游玩时长 vs 好评率"分析 |
| `review_text` | TEXT | 英文评论文本，长度 15–8000 字符；入库前已剔除 `Early Access Review` 模板、非 ASCII 占比 ≥5% 的文本、同游戏重复文本 |

数据来源与抽样脚本：`scripts/collect_reviews_dataset.py`（everyinfra/steam-player-reviews-dataset，CC-BY-4.0，原始约 639 万条；按 `review_score ∈ {1,-1}`、长度 ≥15、剔除模板、非 ASCII 占比 <5%、同游戏同文本去重过滤后，取评论量前 30 款、每款随机抽 500 条，`seed=42`）。原始入库 JSON 在 `data/raw/reviews/{appid}/page_*.json`。

### 1.2 30 款有评论的游戏（抽样好评率 vs 全量好评率）

"抽样好评率" = `reviews.voted_up` 均值（仅 500 条样本）；"全量好评率" = `games.positive_rate`；偏差 = 抽样 − 全量（百分点 pp）。

| appid | 名称 | 评论数 | 抽样好评率 | 全量好评率 | 偏差(pp) |
|---|---|---|---|---|---|
| 550 | Left 4 Dead 2 | 500 | 0.9440 | 0.9754 | -3.1 |
| 570 | Dota 2 | 500 | 0.8640 | 0.8033 | +6.1 |
| 620 | Portal 2 | 500 | 0.9780 | 0.9869 | -0.9 |
| 1250 | Killing Floor | 500 | 0.9660 | 0.9586 | +0.7 |
| 4000 | Garry's Mod | 500 | 0.8180 | 0.9680 | -15.0 |
| 8870 | BioShock Infinite: Legacy Edition | 500 | 0.9260 | 0.9340 | -0.8 |
| 22380 | Fallout: New Vegas | 500 | 0.9540 | 0.9608 | -0.7 |
| 48700 | Mount & Blade: Warband | 500 | 0.9760 | 0.9773 | -0.1 |
| 105600 | Terraria | 500 | 0.9740 | 0.9754 | -0.1 |
| 107410 | Arma 3 | 500 | 0.8640 | 0.9042 | -4.0 |
| 113200 | The Binding of Isaac | 500 | 0.9580 | 0.9444 | +1.4 |
| 200510 | XCOM: Enemy Unknown | 500 | 0.9380 | 0.9345 | +0.3 |
| 203160 | Tomb Raider Game of the Year | 500 | 0.9580 | 0.9609 | -0.3 |
| 205100 | Dishonored | 500 | 0.9700 | 0.9764 | -0.6 |
| 212680 | FTL: Faster Than Light | 500 | 0.9540 | 0.9535 | +0.0 |
| 218230 | PlanetSide 2 | 500 | 0.8700 | 0.8087 | +6.1 |
| 218620 | PAYDAY 2 | 500 | 0.7060 | 0.8991 | -19.3 |
| 222880 | Insurgency | 500 | 0.9120 | 0.9194 | -0.7 |
| 230410 | Warframe | 500 | 0.9160 | 0.8705 | +4.5 |
| 241930 | Middle-earth™: Shadow of Mordor™ | 500 | 0.9240 | 0.9243 | -0.0 |
| 250900 | The Binding of Isaac: Rebirth | 500 | 0.9740 | 0.9731 | +0.1 |
| 252950 | Rocket League® | 500 | 0.9460 | 0.8735 | +7.2 |
| 265930 | Goat Simulator | 500 | 0.8800 | 0.9077 | -2.8 |
| 271590 | Grand Theft Auto V Legacy | 500 | 0.6760 | 0.8741 | -19.8 |
| 275850 | No Man's Sky | 500 | 0.6760 | 0.8313 | -15.5 |
| 292030 | The Witcher 3: Wild Hunt | 500 | 0.9740 | 0.9613 | +1.3 |
| 304050 | Trove | 500 | 0.7500 | 0.7975 | -4.7 |
| 311210 | Call of Duty®: Black Ops III | 500 | 0.5560 | 0.8432 | -28.7 |
| 333930 | Dirty Bomb® | 500 | 0.7860 | 0.8128 | -2.7 |
| 391540 | Undertale | 500 | 0.9640 | 0.9676 | -0.4 |

- **平均绝对偏差 4.94pp**（按上表 30 款实测，脚本 `scripts/review_quality_report.py`）。
- 偏差最大的是 **Call of Duty®: Black Ops III（−28.72pp）**，其次 Grand Theft Auto V Legacy（−19.81pp）、PAYDAY 2（−19.31pp）、No Man's Sky（−15.53pp）、Garry's Mod（−15.00pp）。
  > 注：本表与 `docs/评论数据质量.md` 为脚本实测口径（唯一口径），旧稿中“最大 PAYDAY 2 −19.3pp”等数字已作废。
- 偏差方向以"抽样偏低"为主（好评越高的游戏越容易抽到更多差评/中性评价），因此**抽样好评率不能当作游戏总体好评率**。

### 1.3 `games` 与 `game_tags`

- `games`：5000 款，来源 FronkonGames 官方 `games.csv`（2026-12-20 快照）；字段见 `scripts/schema.sql`；`positive_rate = positive/(positive+negative)`，无 NULL。
- `game_tags`：95130 行、462 个标签；`tag_count` **全为 1**（官方 CSV 只有标签名、没有计数），所以标签排序在计数相同时按字母序。
- 标签命名注意：库里**没有精确的 `Roguelike`**。想筛肉鸽类请用真实标签：`Action Roguelike`（197 款）、`Rogue-like`（365 款）、`Rogue-lite`（318 款）、`Roguelike Deckbuilder`（45 款）、`Traditional Roguelike`（11 款）、`Roguevania`（9 款）。前端下拉/示例请从 `GET /api/analytics/tags` 或 `GET /api/games/{appid}` 的 `tags` 取真实值，不要硬编码不存在的标签。

---

## 2. 评论数据局限与口径（写代码/写报告都要遵守）

1. **无时间戳** → FR5 已改为"情感分布 + **评论长度分布** + 差评关键词"；接口 `trend` 字段保留但恒为 `[]`（时间趋势待未来拿到带时间戳数据再做）。前端不要画"评论量趋势"折线图，可放一个空状态提示。
2. **无游玩时长 / 无 steamid** → 不做"游玩时长 vs 好评率"、不做用户级行为分析；`playtime_forever` 全 0、`steamid` 全空，前端不要展示这两个字段。
3. **模板已剔除**：原始命中行中 **15.75%** 是 Steam 模板 `Early Access Review`（实测 809,626 条，脚本口径），抽样脚本已剔除（同时剔除长度 <15、非 ASCII 占比 ≥5%、同游戏重复文本）；入库样本内同游戏重复文本为 0。
4. **长评更偏差评**：按当前入库 `reviews` 表实测（长度=字符数）：`<50字` 92.23% → `50-149字` 90.03% → `150-499字` 87.47% → `500字+` 81.74%（好评率），越长越偏负面；以 D6 `docs/评论数据质量.md` 为准。解读时只写“长评样本中差评占比更高”，**不要推断“长评用户更苛刻”或因果**。
5. **疑似复读/模板污染，不得断言“刷评”**：原始数据剔除模板后同游戏重复文本的冗余行占 **14.95%**（落在重复组内的全部行占 27.77%，两种口径均见 `docs/评论数据质量.md`），疑似复读；入库样本已按同游戏文本去重；由于缺 steamid/时间戳/票数（`review_votes` 列损坏不可用），做不了用户级检测，报告与页面措辞只能写“疑似复读/样本偏差/需谨慎解读”，**禁止写“刷评”“水军”等结论**。
6. **总体好评率口径**：总览页、详情页、排行榜、口碑页的游戏总体口碑一律用 `games.positive_rate`；`/api/analytics/reviews?appid=` 里的 `length_distribution[].positive_rate` 与 `sentiment_distribution` 是**抽样 500 条**口径，展示时必须标注"抽样 500 条评论"。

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
    PRIMARY KEY (appid, date)
);
```

### 3.2 写入约定

- 每款游戏 **1 行**，共 **30 行**；`date` 固定为字符串 `'all'`；用 `INSERT OR REPLACE INTO review_summary (...) VALUES (...)`。
- `review_count`：该游戏在 `reviews` 表中的条数（当前均为 500）。
- `positive_rate`：`voted_up` 均值，`round(x, 4)`（**抽样口径**，不是 `games.positive_rate`）。
- `sentiment_score`：每条评论 VADER `compound`（[-1,1]）的均值，`round(x, 4)`。
- `negative_keywords`：JSON 数组字符串，`json.dumps(list[str], ensure_ascii=False)`；无差评写 `"[]"`。
- **只允许写 `review_summary` 表**，不得改表结构、不得写其他表；其余表只读（`sqlite3.connect('file:data/steam.db?mode=ro', uri=True)`；写 `review_summary` 时单独用可写连接）。
- 脚本产出另写 `data/processed/review_analysis_summary.json`（给前端/报告用），结构见 `docs/下一批任务边界与接口.md` §1：`{"generated_at", "apps": [{"appid", "name", "review_count", "positive_rate", "sentiment_score", "sentiment_distribution": {"positive", "neutral", "negative"}, "length_distribution": [{"bucket", "reviews", "positive_rate"}], "negative_keywords": [...]}]}`。

### 3.3 分析口径（baseline 已按此实现，B 可改进但保持字段语义）

- **VADER 情感分**：`from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer`；`compound = sia.polarity_scores(text)["compound"]`；分类：`compound >= 0.05` → positive，`<= -0.05` → negative，其余 neutral（仅用于 summary json 的情感分布展示，`review_summary` 表里没有分布字段）。
- **差评定义**：用真实标签 `voted_up = 0`，**不要**用 VADER 的 negative 当差评。
- **差评关键词**：对每款游戏的差评文本做 TF-IDF：`TfidfVectorizer(ngram_range=(1,2), stop_words="english", token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z']+\b", max_features=2000)`，文本先把 `♥` 替换为空格并转小写；取权重均值最高的 **10 个** 关键词/短语。
- **长度分桶**（按字符数，固定 4 档顺序）：`"<50字"`、`"50-149字"`、`"150-499字"`、`"500字+"`（左闭右开，最后一档含 500 及以上）；每档 `{"bucket", "reviews": int, "positive_rate": float|None}`，`positive_rate` = 该档 `voted_up` 均值 round 4，0 条为 `None`。

### 3.4 baseline 脚本

- 路径：`scripts/analyze_reviews_baseline.py`（A 已交付，可直接运行；B 可在此基础上改进）。
- 用法：`D:/anaconda3/python.exe scripts/analyze_reviews_baseline.py`（可选 `--db`、`--out`，无参数可跑）。
- 运行后自检：

```bash
D:/anaconda3/python.exe -c "import sqlite3; c=sqlite3.connect('file:data/steam.db?mode=ro',uri=True); print(c.execute('select count(*) from review_summary').fetchone())"
# 期望 (30,)
D:/anaconda3/python.exe scripts/validate.py   # 仍应全 PASS、warnings=0
```

- B 可在此基础上改进（例如：关键词权重/频次、停用词表、按差评数加权等），但需保持：`review_summary` 的 30 行、`date='all'`、字段语义不变；`/api/analytics/reviews` 的返回结构不变。若需新增字段/改表结构，先同步 A 并更新 `docs/接口契约.md`。

---

## 4. 接口说明（前端直接对接）

统一返回包：`{"code": 0, "message": "ok", "data": ...}`；HTTP 状态码与 `code` 一致：404 游戏不存在、422 参数错误、500 模块未就绪/模型未训练。CORS 已开 `allow_origins=["*"]`，本地前端（如 Vite `localhost:5173`）可直接请求 `http://127.0.0.1:8000`，或用 Vite proxy 转发 `/api`。全部路由的真实响应示例见 `docs/API文档.md`（D5a 并行产出）。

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
| `length_distribution` | `[{"bucket": str, "reviews": int, "positive_rate": float\|null}]` | 来自 `reviews` 表按 `length(review_text)` 分 4 档（固定顺序 `<50字`、`50-149字`、`150-499字`、`500字+`，左闭右开，最后一档含 500+），每项 `reviews` 为条数、`positive_rate` 为该档 `voted_up` 均值 round 4（0 条为 null）；4 档条数之和 = 该游戏 `reviews` 条数（500）。**D2 已合入** |

- 错误分支：`appid` 不存在 → HTTP 404，`{"code": 404, "message": "游戏 {appid} 不存在", "data": null}`；`appid` 非整数 → 422（统一返回包 `{code, message, data}`）。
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
    "length_distribution": [
      {"bucket": "<50字", "reviews": 119, "positive_rate": 0.9748},
      {"bucket": "50-149字", "reviews": 188, "positive_rate": 0.9787},
      {"bucket": "150-499字", "reviews": 132, "positive_rate": 0.9621},
      {"bucket": "500字+", "reviews": 61, "positive_rate": 0.9836}
    ]
  }
}
```

### 4.2 `GET /api/analytics/reviews/games`（D2 已合入）

- 返回 `data` 为列表（30 条，仅含有评论的游戏）：`[{"appid": int, "name": str, "reviews": int, "positive_rate": float}]`。
- `reviews` = `reviews` 表条数（当前全部为 500）；`positive_rate` = **`games.positive_rate`（全量口径）**；按 `reviews` 降序、`appid` 升序（全部 500 条 → 实际按 appid 升序）。
- 用途：口碑页/预测页的游戏下拉选择器。前端可直接用它的 `positive_rate` 展示"总体好评率"，不要用抽样评论好评率。

### 4.3 `GET /api/analytics/tags?top=20`

- 返回 `[{"tag": str, "games": int, "avg_positive_rate": float|null}]`，按 `games` 降序、`tag` 升序；`top` 默认 20、范围 1–100。
- 用途：总览页 Top 标签条形图、偏好页标签下拉（可传 `top=100` 或更大范围；全部标签 462 个，接口上限 100）。
- 注意：没有精确 `Roguelike`；`tag_count` 全为 1。

### 4.4 其余路由（详见 `docs/API文档.md`）

| 方法 | 路径 | 用途 | 关键字段 |
|---|---|---|---|
| GET | `/api/health` | 健康检查 | `status`、`db_exists` |
| GET | `/api/games` | 游戏列表/搜索/筛选/分页 | `q, tag, min_price, max_price, min_score, page, page_size` → `{total, page, page_size, items}` |
| GET | `/api/games/{appid}` | 游戏详情 + 标签 | `games.*` + `tags: [str]` + `reviews_total`；不存在 404 |
| GET | `/api/recommend/similar/{appid}` | 相似推荐 TopN（`top` 默认 10，上限 50） | `{appid, name, items: [{appid, name, score, common_tags, reason, positive_rate, price, release_year, genres}]}`；不存在 404 |
| POST | `/api/recommend/preference` | 偏好推荐 | 请求体 `{tags, price_min, price_max, min_positive_rate, free_only, top}` → `{total_candidates, items: [{appid, name, score, matched_tags, reason, positive_rate, price, release_year, genres, owners_mid}]}` |
| GET | `/api/analytics/overview` | 市场总览 | `total_games, total_tags, avg_positive_rate, avg_price, avg_playtime_minutes, free_games, paid_games, year_min, year_max, top_genres` |
| GET | `/api/analytics/price` | 价格带分布（固定 7 档） | `[{band, games, avg_positive_rate, avg_owners_mid}]` |
| GET | `/api/analytics/year` | 按年份 | `[{year, games, avg_positive_rate, avg_price, total_reviews}]` |
| GET | `/api/analytics/genre?top=10` | 按品类 | `[{genre, games, avg_positive_rate, avg_price, avg_playtime_minutes}]` |
| GET | `/api/analytics/positive-rate` | 好评率分布（固定 5 档） | `[{bucket, games}]` |
| GET | `/api/analytics/top-games?top=10&by=reviews` | 排行（`by`: reviews/positive_rate/ccu） | `[{appid, name, positive_rate, price, release_year, ccu, reviews_total, owners_mid}]` |
| GET | `/api/predict/{appid}` | 好评率预测 | `{appid, name, probability, threshold, label, predicted_class, feature_importance: [{feature, importance}]}`；不存在 404，模型缺失 500 |

---

## 5. 前端四页与接口映射（照 `docs/需求底稿.md` §5，FR5 已改为长度分布）

| 页面 | 核心字段 | 接口 | 注意点 |
|---|---|---|---|
| 总览页 | 游戏总数、Top 标签、价格带分布、好评率分布、平均游玩时长（可加按年份/品类图） | `GET /api/analytics/overview`、`GET /api/analytics/tags?top=20`、`GET /api/analytics/price`、`GET /api/analytics/positive-rate`（可选 `/year`、`/genre`） | 好评率/价格带用全量口径；价格带 7 档、好评率 5 档顺序固定，图表不要重排 |
| 详情页 | 游戏元数据、标签、相似 Top10、共同标签、推荐理由 | `GET /api/games/{appid}`、`GET /api/recommend/similar/{appid}?top=10` | 支持从列表/搜索进入；`common_tags` 最多 3 个；`reason` 为中文可直接展示；appid 不存在展示 404 空态 |
| 偏好页 | 标签多选、价格区间、免费开关、最低好评率、Top20 推荐列表、推荐理由 | `POST /api/recommend/preference`、`GET /api/analytics/tags`（标签选项） | 标签用真实标签（没有 `Roguelike`）；`min_positive_rate` 传 0–1 小数；`top` 1–100；请求体校验失败会返回 422 |
| 口碑与预测页 | 游戏选择、情感分布（正/负）、平均情感分、**评论长度分布**、差评关键词、预测概率、档位、特征重要性 | `GET /api/analytics/reviews/games`（下拉）、`GET /api/analytics/reviews?appid=`、`GET /api/predict/{appid}` | **FR5 变更**：情感分布 + 评论长度分布 + 差评词；`trend` 恒空不做趋势图（可放"暂无时间数据"提示）；长度分布 4 档固定顺序，画"条数柱状图 + 各档好评率折线"双轴；`top_keywords` 用标签/词云展示，不用 count 算占比；`sentiment_distribution` 是抽样 `voted_up` 计数，旁边标注"抽样 500 条"；预测概率/档位/特征重要性来自模型（`feature_importance` 前 10，已归一） |

**三条核心流程（验收要能走通）**：
1. 列表/搜索 → 进入某游戏详情 → 查看 Top10 相似游戏与推荐理由；
2. 偏好页选标签/价格/最低好评率 → 提交 → 返回 Top20 与理由；
3. 口碑与预测页选游戏 → 同时看到评论情感/长度分布/差评词 + 高口碑预测概率/特征重要性。

---

## 6. B 接下来要做的事

| 编号 | 任务 | 具体做法 | 依赖/验收 |
|---|---|---|---|
| B1 | 评论分析（VADER + TF-IDF → `review_summary`） | 直接跑 `scripts/analyze_reviews_baseline.py`，或在其基础上改进（保持 §3.2 字段语义）；确认 `review_summary` 30 行、`date='all'`、`negative_keywords` 为 JSON 数组字符串 | 依赖 D1 baseline；验收：`SELECT COUNT(*) FROM review_summary` = 30；`/api/analytics/reviews?appid=105600` 的 `avg_sentiment_score` 非空、`top_keywords` 非空；`validate.py` 全 PASS（warnings=0） |
| B2 | Vue3 + ECharts 四页看板 | 按 §5 映射实现总览/详情/偏好/口碑预测四页；统一 axios/fetch 封装处理 `{code, message, data}` 与 404/422/500 | 依赖 D2 接口冻结；四页本地可打开、三条核心流程走通 |
| B3 | UI / e2e 测试 | 用 Playwright/Cypress（或等价工具）覆盖四页加载与三条核心流程，含 404 空态与 `trend` 空状态 | 依赖 B2；测试可重复运行、不写库 |
| B4 | Docker 本地启动 | 前端构建 + FastAPI 服务（`uvicorn src.api.main:app --host 0.0.0.0 --port 8000`），挂载/打包 `data/steam.db`、`data/processed/model_positive_rate.joblib`；注意 `src/api/main.py` 用相对仓库根的 `ROOT` 定位 db 与模型 | 依赖 B2；`docker compose up` 后四页与接口可访问 |
| B5 | PPT 审核 | AI 出初稿后两人审；数据口径引用 `docs/模型评估.md`、`docs/评论数据质量.md`（D6）、`docs/API文档.md` | 依赖 D5 文档 |

---

## 7. 启动与自检命令

```bash
# 仓库根：C:/Users/S1863/WorkBuddy AI/2026-12-23-11-35-45/steam-analytics
# 1) 启动 API（默认 8000；前端联调用）
D:/anaconda3/python.exe -m uvicorn src.api.main:app --port 8000

# 2) 冒烟
curl "http://127.0.0.1:8000/api/health"
curl "http://127.0.0.1:8000/api/analytics/reviews?appid=105600"
curl "http://127.0.0.1:8000/api/analytics/reviews/games"
curl "http://127.0.0.1:8000/api/analytics/tags?top=10"

# 3) 跑评论 baseline（写 review_summary + review_analysis_summary.json）
D:/anaconda3/python.exe scripts/analyze_reviews_baseline.py

# 4) 数据校验（应全 PASS、warnings=0）
D:/anaconda3/python.exe scripts/validate.py

# 5) 训练模型（一般不需要重训，模型与指标已在 data/processed/）
D:/anaconda3/python.exe -m src.model.train

# 6) 自动化测试（D3 产出后）
D:/anaconda3/python.exe -m pytest tests -q
```

注意：仓库根之外启动 uvicorn 会找不到 `src` 与 `data/steam.db`；Windows 下 bash 路径用正斜杠。

---

## 8. 交接清单

- [ ] 已读本文 §2 口径与红线（总体好评率用 `games.positive_rate`、抽样 500 条需标注、不断言"刷评"、不做趋势）
- [ ] 已确认 `reviews` 15000 条 / 30 款（每款 500）与字段现状（`timestamp` NULL、`steamid` 空、`playtime_forever`=0）
- [ ] 已跑通 `scripts/analyze_reviews_baseline.py`（或自行实现）→ `review_summary` 30 行、`date='all'`
- [ ] 已确认 `/api/analytics/reviews?appid=105600` 返回 `avg_sentiment_score` 非空、`top_keywords` 非空、`trend=[]`、`length_distribution` 4 档且条数之和 = 500
- [ ] 已确认 `/api/analytics/reviews/games` 返回 30 条、`positive_rate` 为全量口径
- [ ] 已确认标签从真实数据取（没有 `Roguelike`，用 `Action Roguelike` / `Rogue-like` 等）
- [ ] 已确认 D2 已合入（`length_distribution`、`/api/analytics/reviews/games`、`trend=[]` 均可用；已确认）
- [ ] Vue3 四页按 §5 映射完成（FR5 用长度分布，不画趋势）
- [ ] 三条核心流程走通；UI/e2e 测试通过
- [ ] Docker 本地启动成功
- [ ] 与 A 对齐 `docs/评论数据质量.md`（D6）中的最终数字，再写入报告/PPT

---

## 9. 待确认 / 已知遗留

1. **D1 状态**：已落地（`scripts/analyze_reviews_baseline.py` 可跑，`review_summary` 30 行，`data/processed/review_analysis_summary.json` 已生成）。B 可复用或改进；改进后重跑并确认 `review_summary` 仍为 30 行、接口字段非空。
2. **D2 状态**：已合入（`src/api/main.py` 已含 `length_distribution`、`/api/analytics/reviews/games`，`trend` 恒为 `[]`）；真实响应以 `docs/API文档.md` 实测为准。
3. **数字口径已统一**：旧稿中的“最大偏差 PAYDAY 2 −19.3pp”“模板 22.3%”“重复 19.7%”“15–49 字 89.2% → 500 字+ 72.9%”均已作废；统一以 D6 脚本实测 `docs/评论数据质量.md` 为准：平均绝对偏差 4.94pp、最大 CoD BO3 −28.72pp、模板 15.75%、重复冗余行 14.95%、长度分桶 92.23% → 90.03% → 87.47% → 81.74%。
4. `top_keywords[].count` 在 `date='all'` 单行下恒为 1（接口按汇总行计数聚合），前端不要把它当评论频次；若需要关键词权重/频次，可在 B1 的 `review_analysis_summary.json` 里另行输出，接口结构保持不变。
5. `game_tags.tag_count` 全为 1，标签排序并列时按字母序；相似推荐的 `common_tags` 取交集前 3 个（当前实际为字母序）。
