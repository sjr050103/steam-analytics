# 关键数字速查（给 PPT 与报告）

> **现状注（2026-12-25，v3.7）**：当前测试基线为 **341 passed**（`pytest tests -q`，约 48s；12-24 为 202，v3.6 时点 331，v3.7 图片字段 +10）；接口文档 / 接口契约已 **v3.7**（新增 `header_image` / `screenshots` 图片字段与 `data/game_media.json`）。本文出现的 202 / 331 passed、v3.5 / v3.6 均为当时时点值；PPT / 报告定稿数字以 `docs/API文档.md` v3.7 与仓库最新实测为准。

> 用途：PPT 文案与报告写作时集中核对，每条数字均从仓库真实文件/DB/JSON 查得（2026-12-24 实测），并标来源与口径注意点。
> 2026-12-25 归档注（A）：Docker 一键启动（`deploy/`）与前端 Playwright 35 条已合入 main；Docker 实跑与 e2e 口径见同目录《PPT每页文案.md》第 16/18 页与 Q&A #15。
> 口径优先级：**`data/processed/*.json` 与 `data/steam.db` > README/文档正文**；文档与 JSON 不一致处在 §7 单列。
> 仓库根：`steam-analytics/`；数据快照时间：**2026-12-20**（FronkonGames `games.csv`，`live_vs_snapshot.json`）。
> 模型正类定义：`y = 1 if positive_rate >= 0.8 else 0`（正类占比 72.28%）。所有比率均为 0–1 小数（除标注 pp/%）。

---

## 1. 数据规模与质量

**PPT 一句话结论**：5000 款热门 Steam 游戏 + 9.5 万条标签关系 + 100 款×500 条评论样本；评论数据存在模板/重复/长度与抽样偏差，已在方法与口径中显式处理。

### 1.1 数据规模

| 数字 | 口径/备注 | 来源文件 |
|---|---|---|
| games **5000** 行，**31 列** | 18 基础列 + v2 8 列（metacritic、achievements、windows、mac、linux、categories、languages_count、required_age）+ v3 5 列（about_the_game、website、dlc_count、uses_ai、ai_disclosure）。**v3.6 字段口径**：`achievements` 为成就数原始整数（0–5000、均值 51.6、929 款为 0；730=1 是原值、**不是 0/1 标记**，570=0、240=147、105600=137）；`required_age` 0=未设年龄限制（4359/5000；17 有 511 款、13 有 61 款、18 有 38 款），Beholder(475550)=1 为原始异常值原样保留 | `data/steam.db`（PRAGMA）、README.md、docs/B任务书_需求与接口.md:15 |
| game_tags **95,130** 行，**462** 个不同标签 | `tag_count` 全为 1（官方 CSV 只有标签名无计数），标签热度用“覆盖游戏数”衡量 | `data/steam.db`、README.md:221 |
| reviews **50,000** 行，**100** 款 × 每款 **500** 条 | 选评论量 Top100 款随机抽 500，seed=42；剔除模板/过短/非 ASCII/同游戏重复 | `data/steam.db`、README.md:82 |
| review_summary **100** 行 | 每款游戏 1 行，`date='all'`，含 positive_keywords/topics | `data/steam.db`、scripts/validate.py |
| 原始评论 parquet **6,393,164** 行；匹配 games **5,140,428** 行；过滤后基础行 **4,071,176** | 匹配=appid 属于 5000 款；基础行=分值∈{1,−1} 且 长度≥15 且 非模板 且 非 ASCII<5% | `data/processed/review_quality.json` → `raw` |
| 原始重复：唯一文本 3,462,657；冗余行 608,519（**14.95%**）；重复组 522,111；组内全部行 1,130,630（**27.77%**） | 冗余行=重复组内除首次外的行；27.77% 为“落在重复组内全部行”口径 | `data/processed/review_quality.json` → `raw.duplicates`、docs/评论数据质量.md:23-26 |

### 1.2 评论样本质量

| 数字 | 口径/备注 | 来源文件 |
|---|---|---|
| 样本整体好评率 **0.8685**（43,423 好评 / 6,577 差评） | 样本内 voted_up 均值；全量口径好评率以 games.positive_rate（0.8429）为准 | `review_quality.json` → `sample.positive_rate_overall`、docs/需求底稿.md:87 |
| 抽样 vs 全量好评率平均绝对偏差 **4.27pp**（100 款） | 偏差为负 65 款、为正 35 款 | `review_quality.json` → `consistency`、docs/评论数据质量.md:164 |
| 最大偏差：Batman™: Arkham Knight（appid 208650）**−31.45pp** | 抽样 57.20% vs 全量 88.65% | `review_quality.json` → `consistency.max_abs_diff`、docs/评论数据质量.md:101,165 |
| 样本长度：最短 15 / 最长 8000 / 中位 **135** 字 | 入库已剔除 <15、非 ASCII≥5%、同游戏重复、模板 | `review_quality.json` → `sample` |
| 样本内模板剩余 **0**、同游戏重复 **0**；跨游戏相同文本 **75** 组 / **168** 条 | 跨游戏重复为不同游戏间偶发相同文本 | `review_quality.json` → `sample` |
| 原始模板 `Early Access Review` **809,626** 行，占匹配行 **15.75%** | 占有效分值行 15.8%、占有效长度行 16.29%；抽样已剔除 | `review_quality.json` → `raw.template`、docs/评论数据质量.md:19-20 |
| 长度分桶好评率：<50字 **91.66%**（10,073）→ 50–149字 **89.46%**（16,474）→ 150–499字 **84.96%**（15,113）→ 500字+ **79.28%**（8,340） | 长评更偏差评，属长度偏差，不能外推总体 | `review_quality.json` → `sample.length_buckets`、docs/评论数据质量.md:51-57 |
| VADER 严格一致率 **0.7401** / 宽松 **0.7521**（n=50,000） | 阈值 ±0.05；严格：中性算未命中；宽松：compound<0.05 全算负面。正类 P 0.9121 / R 0.7907 / F1 0.8471；负类 P 0.3196 / R 0.4055 / F1 0.3575 | `vader_validation.json`、`review_analysis_summary.json`、docs/需求底稿.md:223 |
| VADER 混淆：voted_up=1 → 正 34,336 / 中 3,410 / 负 5,677；voted_up=0 → 正 3,308 / 中 602 / 负 2,667 | 词典法，仅作参考，不能宣称“AI 情感分析准确” | `vader_validation.json` → `confusion` |

### 1.3 差评主题（TF-IDF + NMF，K=10，n=6,577 条差评）

差评占 50,000 条样本的 **13.15%**（6,577/50,000）。下表“差评内占比”= 该主题条数 / 6,577；“全局占比”= 该主题条数 / 50,000（供 PPT 换算）。

| 主题 | 条数 | 差评内占比 | 全局占比（/50000） | 来源 |
|---|---:|---:|---:|---|
| 综合体验与剧情 | 1,835 | 27.91% | 3.67% | `review_topics.json`、docs/需求底稿.md:224 |
| Bug与崩溃 | 1,534 | 23.32% | 3.07% | 同上 |
| 运行与联机 | 869 | 13.21% | 1.74% | 同上 |
| 价格与性价比 | 450 | 6.84% | 0.90% | 同上 |
| 内容与定价 | 440 | 6.69% | 0.88% | 同上 |
| 劝退与购买建议 | 408 | 6.20% | 0.82% | 同上 |
| 玩法与重复性 | 329 | 5.00% | 0.66% | 同上 |
| DLC与内容更新 | 257 | 3.91% | 0.51% | 同上 |
| 内购与付费 | 240 | 3.65% | 0.48% | 同上 |
| 性能与优化 | 215 | 3.27% | 0.43% | 同上 |

注意：主题名为算法自动命名，top_words 含大量否定/口语噪声（如“Bug与崩溃”词表出现 great/recommend），PPT 引用名称即可、不要展示词表；`by_app` 覆盖 100 款。来源：`review_topics.json`（method=`tfidf+nmf`，k=10，n_negative_reviews=6577）。

### 1.4 校验与自检

| 数字 | 口径/备注 | 来源文件 |
|---|---|---|
| `validate.py` **30 项 PASS，warnings=0** | 2026-12-24 实测；支持 `--strict` 作门禁 | 实测输出；scripts/validate.py |
| `verify_env.py` **12 PASS / 0 warn / 0 fail** | 2026-12-24 实测；检查 Python 3.13.9、12 依赖、4 表行数、31 列、v3 值、11 个核心 JSON、2 个模型维度（76/90）、19 条路由 | 实测输出；scripts/verify_env.py |

---

## 2. 市场洞察

**PPT 一句话结论**：热门 Steam 游戏平均好评率 84.29%、均价 $8.69、平均时长 1482 分钟；媒体评分与玩家好评中度相关但仅覆盖 38.6%；发行商按评论量看集中度低（HHI 228.2）；AI 披露率 2.18% 且近年上升，但与好评率仅相关、非因果。

### 2.1 总览（overview）

| 数字 | 口径/备注 | 来源文件 |
|---|---|---|
| 游戏数 **5000**；年份 **1997–2026**（30 个年份） | 按 release_year | `data/steam.db`、docs/API文档.md:568,663 |
| 平均好评率 **0.8429** | `AVG(games.positive_rate)`（5,000 款简单平均） | `data/steam.db`、docs/API文档.md:568 |
| 平均价格 **$8.69** | `AVG(games.price)`，美元 | 同上 |
| 平均游玩时长 **1,481.83** 分钟 | `AVG(games.average_forever)` | 同上 |
| 免费 **725** 款 / 付费 **4,275** 款 | `price = 0` 计免费 | `data/steam.db` |
| 全量评论合计：好评 119,689,067 / 差评 18,724,514；加权好评率 0.8647 | `SUM(positive)`、`SUM(negative)`；与简单平均 0.8429 口径不同，引用需注明 | `data/steam.db` |
| Top5 标签（覆盖游戏数）：Singleplayer 4071 / Action 2977 / Adventure 2781 / Multiplayer 2243 / Indie 2242 | 对应平均好评率 0.8472 / 0.8309 / 0.8448 / 0.8073 / 0.8684 | `scripts/bench_market.py` 实测输出 |

### 2.2 Metacritic vs 玩家好评率

| 数字 | 口径/备注 | 来源文件 |
|---|---|---|
| 样本 **n=1,930**，覆盖率 **0.386**（38.6%） | 仅 `metacritic > 0`；其余 3,070 款无媒体评分，**不得外推全量** | `market_extra.json` → `metacritic_vs_positive_rate` |
| Pearson **0.5209** / Spearman **0.4926** | 中度正相关 | 同上 |
| 平均绝对差 **10.4109pp** / 中位 **9.56pp** | 差 = positive_rate×100 − metacritic | 同上 |
| 分档平均好评率：<60 → 0.6655（n=64）；60–69 → 0.7832（n=217）；70–79 → 0.8375（n=756）；80–89 → 0.8945（n=790）；90+ → 0.9268（n=103） | 单调上升 | 同上 |
| 分歧 Top 案例：C&C4 Tiberian Twilight 媒体 64 / 玩家 0.1667（−47.33pp）；Viridi 46 / 0.9199（+45.99pp）；FNAF4 51 / 0.9334（+42.34pp）；TEKKEN 8 91 / 0.5407（−36.93pp） | 差 = 玩家好评率×100 − 媒体分 | 同上 → `top_divergences` |

### 2.3 发行商集中度

| 数字 | 口径/备注 | 来源文件 |
|---|---|---|
| 发行商 **2,369** 家；总评论 **137,764,372** | 按 `games.publisher` 原始字符串分组（未清洗），评论量=`positive+negative` 汇总 | `market_extra.json` → `publisher_concentration` |
| Valve：35 款 / 17,187,983 条 / **12.48%** | 第 1 名 | 同上 |
| Ubisoft 3.98%（93 款）/ Electronic Arts 3.35%（84 款）/ Rockstar Games 2.47%（16 款）/ Bethesda Softworks 2.22%（55 款） | Top2–5 | 同上 |
| CR5 **0.245** / CR10 **0.3233** / CR20 **0.4179** | TopN 发行商评论量份额合计 | 同上 |
| HHI **228.2** | 按份额平方×10000；远低于 1500，属**低集中度**，不是垄断 | 同上 |

### 2.4 AI 使用披露（v3）

| 数字 | 口径/备注 | 来源文件 |
|---|---|---|
| 披露 **109 / 5000 = 2.18%** | `uses_ai=1` 表示商店页披露使用 AI | `market_v3.json` → `ai_disclosure` |
| 披露组 n=109：平均好评率 **0.8066** / 中位 0.8262 / 均价 **$10.88** | 未披露组 n=4891：**0.8437** / 0.8761 / **$8.65** | 同上 → `review_rate` |
| 按年份披露率：2023 **2.84%**（11/387）、2024 **6.22%**（26/418）、2025 **8.25%**（16/194）、2026 **14.29%**（2/14） | 2025/2026 样本少；2026 仅 14 款不可过度解读 | 同上 → `by_year` |
| 按品类披露率前几：Early Access **10.75%**（30/279）、Massively Multiplayer **6.92%**（20/289）、Simulation **4.41%**（56/1270）、Free To Play **3.94%**（21/533）、Strategy 3.31%、Casual 3.26%、RPG 2.67%、Indie 2.13%、Action 1.96%、Adventure 1.69% | 品类为多标签，各品类披露数之和 > 109 | 同上 → `by_genre` |
| 注意 | **相关不等于因果**；披露组含 PUBG 等大型在线游戏，且“披露”受监管/舆论影响 | docs/需求底稿.md:93,263 |

### 2.5 DLC 结构（v3）

| 数字 | 口径/备注 | 来源文件 |
|---|---|---|
| DLC 总数 **26,257**；均值 **5.25** / 中位 **1** / 最大 **1,066**；有 DLC 游戏 **2,907** 款 | `dlc_count` 汇总 | `market_v3.json` → `dlc` |

| 档位 | 游戏数 | 平均好评率 | 均价 | 平均 owners_mid |
|---|---:|---:|---:|---:|
| 0 | 2,093 | 0.8381 | $7.07 | 1,347,568.08 |
| 1–2 | 1,660 | 0.8633 | $8.87 | 1,638,271.08 |
| 3–5 | 561 | 0.8329 | $9.90 | 1,523,859.18 |
| 6–20 | 507 | 0.8167 | $11.94 | 2,223,905.33 |
| 21+ | 179 | 0.8155 | $13.09 | 3,904,972.07 |

来源：`market_v3.json` → `dlc.buckets`。注意：DLC 数与好评率/拥有量是**描述性相关**，非因果；档位游戏数合计 5000。

### 2.6 详情字段覆盖（v3）

| 数字 | 口径/备注 | 来源文件 |
|---|---|---|
| 简介 about_the_game 非空 **4,973**（**99.46%**） | 5,000 款中 | `market_v3.json` → `detail_coverage` |
| 官网 website 非空 **3,956**（**79.12%**） | 同上 | 同上 |
| ai_disclosure 非空 **109** | 仅 `uses_ai=1` 有文本 | 同上 |

### 2.7 实时性对比（快照 vs SteamSpy 实时，3 天窗口）

**PPT 一句话结论**：2026-12-20 官方快照与 2026-12-23 SteamSpy 实时榜单在交集 1,214 款上好评率高度一致（Pearson 0.9903、平均绝对差 0.62pp），说明快照在 3 天窗口内基本可用；但实时侧为估算值，仅用于时效性校验，不作主数据源。

| 数字 | 口径/备注 | 来源文件 |
|---|---|---|
| 实时榜单 1,824 款 / 详情 1,501 款；快照 5,000 款；**交集 1,214** 款；仅实时 610、仅快照 3,786 | appid 匹配 | `live_vs_snapshot.json` → `coverage`、docs/实时性对比.md |
| 好评率：平均绝对差 **0.62pp**，中位 0.22pp，P90 1.52pp，P95 2.73pp，最大 13.8pp（Detention +13.80） | 实时−快照有符号均值 −0.01pp；实时更高 535 / 更低 679 | 同上 → `positive_rate`、`top_rate_deviation` |
| 好评率相关：Pearson **0.9903** / Spearman **0.9887** | n=1,214 | 同上 |
| 评论数 3 天变化：好评 +179,019 / 差评 +144,074 / 合计 **+323,093**；中位 +36 条（+0.12%） | 增长 752 款 / 减少 460 款；差评增长 722 款 | 同上 → `review_counts` |
| CCU：n=1,213，实时中位 518 vs 快照中位 402，比值 **1.1836**，Spearman **0.9328** | 瞬时值，受采集时段影响大，不作同比 | 同上 → `ccu` |
| 游玩时长：average_forever 中位差 −3.5 分钟；median_forever 0.0 分钟 | n=1,214，仅说明量级 | 同上 → `playtime` |
| 价格一致 661 款（**54.45%**），不一致 553 款；实时折扣 1,007 vs 快照 124 | 促销时点不同；实时侧单位已由分换算为美元 | 同上 → `price` |
| 拥有量同档 954 款（**78.58%**），升档 213 / 降档 47 | owners 为区间估算，仅比档位 | 同上 → `owners` |
| 探测 30 次成功 30（**100%**），平均延迟 475ms / p50 382ms / p95 735ms | 请求间隔 1500ms，总耗时 80.2s | 同上 → `probe_stats` |

---

## 3. 推荐系统

**PPT 一句话结论**：基于标签 TF-IDF 余弦的相似推荐在类型画像上显著优于随机（genre_jaccard 0.5483 vs 0.2391，2.29×）；hit@10 因热门样本已饱和（随机基线 0.9623）不能单独作证；MMR 多样性重排 λ=0.7 是唯一同时满足多样性与相关性阈值的方案，已作为可选参数集成（默认关闭）。

### 3.1 相似推荐离线评估（v3，全量 4987 款可评估）

口径：hit@10 = 源游戏主类型（genres 首个非空片段）出现在 Top10 任一推荐中；n=4987（5000 中 13 款无 genres 跳过，推荐列表仍参与多样性统计）。来源：`recommend_eval.json`、`recommend_eval_v3.json`、docs/推荐评估.md。

| 指标 | 相似推荐 | 随机基线 | lift | 备注 |
|---|---:|---:|---:|---|
| hit@10（n=4987） | **0.9856** | 0.9623 | 1.0242 | 已接近饱和，区分度弱，不能夸大 |
| genre_jaccard（Top10 均值） | **0.5483** | 0.2391 | **2.2932** | 更有区分度的核心证据 |
| rare_genre_hit（主类型占比<10%，n=1429） | **0.9748** | 0.8719 | 1.118 | 冷门主类型同样占优 |
| 分类型 hit（例）：Action n=2604 0.9892 / 基线 0.9992；Racing n=59 1.0000 / 0.2373；Free To Play n=31 0.8387 / 0.7097 | — | — | — | 大类型基线可高于模型，再次说明 hit 饱和 |

分桶（`recommend_eval_v3.json` → `similar`）：

| 维度 | 桶 | n | genre_jaccard | hit@10 | 推荐项评论数中位 |
|---|---|---:|---:|---:|---:|
| 标签数 | ≤8 | 75 | 0.4958 | 0.9333 | 4245 |
| 标签数 | 9–12 | 165 | 0.5122 | 0.9758 | 4740 |
| 标签数 | ≥13 | 4747 | 0.5504 | 0.9867 | 6196 |
| 评论数 | <1000 | 0 | — | — | —（结构性为空，数据集最小 reviews_total=1908） |
| 评论数 | 1000–10000 | 3304 | 0.5365 | 0.9827 | 5388 |
| 评论数 | >10000 | 1683 | 0.5714 | 0.9911 | 8244 |
| 年代 | 1990s | 4 | 0.8937 | 1.0000 | 13942.5 |
| 年代 | 2000s | 209 | 0.6209 | 0.9904 | 8117 |
| 年代 | 2010s | 2517 | 0.5578 | 0.9817 | 6093 |
| 年代 | 2020s | 2257 | 0.5303 | 0.9894 | 5987 |

### 3.2 多样性与热门偏差（v3，n_lists=5000，50,000 个推荐项）

| 数字 | 口径/备注 | 来源文件 |
|---|---|---|
| pairwise_genre_jaccard **0.5124** | 每个 Top10 列表内 45 对推荐项 genres 集合 Jaccard 均值（越低越多样） | `recommend_eval_v3.json` → `diversity` |
| distinct_genres **6.2052** | 单列表覆盖不同 genre 数均值 | 同上 |
| rec_reviews_median **6129** vs 全量中位 **5688.5**；hot_bias_ratio **1.0774** | 推荐项评论数中位仅高 7.74%，无明显爆款偏置 | 同上、docs/推荐评估.md:137-142 |
| low_review_ratio **0.0** | 推荐项 reviews_total<100 比例，结构性为 0（数据集最小 1908） | 同上 |

### 3.3 冷启动（v3 口径：源游戏标签数 ≤6）

| 数字 | 口径/备注 | 来源文件 |
|---|---|---|
| n=**34**（占 0.68%）；hit@10 **0.9118**；genre_jaccard **0.4824**；推荐项评论数中位 4245 | 低于全量 0.5483 约 0.066，仍可用 | `recommend_eval_v3.json` → `cold_start`、docs/推荐评估.md:121-123 |
| 注意 | MMR 实验的“冷启动”用 **≤8 标签（n=75）**，不是同一口径 | `exp_recommend_mmr.json` → `sample` |

### 3.4 偏好推荐评估（200 组随机用例，seed=42，真实调用 recommend_by_preference）

| 数字 | 口径/备注 | 来源文件 |
|---|---|---|
| 用例 **200** 组；有结果 **174** 组；空结果 **26** 组 | 空结果来自严格条件组合（高价+高好评+免费+标签交集），属预期 | `recommend_eval_v3.json` → `preference`、docs/推荐评估.md:147-165 |
| 返回结果项总数 **1,643**；平均每组 **8.215** 条（全部 200 组为分母；仅 174 组则约 9.44 条） | top=10 | 同上 |
| 过滤违规 **0**（0/1643）；reason 空 **0**（0/1643） | 逐条校验 free_only/价格/最低好评率 | 同上 |
| 分项加和与总分最大误差 **0.0001**；score 均值 **0.9094**；matched_tags 非空率 **1.0** | score 偏高因只统计每组 Top 结果 | 同上 |
| 注意 | 仅规则一致性检验，无真实用户反馈，**不能推断用户满意度** | docs/推荐评估.md:195 |

### 3.5 MMR 多样性重排实验（`exp_recommend_mmr.json`，全量 5000 源游戏，候选池=前 50，top=10）

| λ | hit@10 | genre_jaccard | pairwise_genre_jaccard | distinct_genres | pairwise_tag_jaccard | distinct_tags | hot_bias_ratio | 重排耗时(ms) | 是否达标 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1.0（基线） | 0.9856 | 0.5483 | 0.5124 | 6.2052 | 0.3787 | 57.4624 | 1.0774 | 2.62 | — |
| 0.9 | 0.9886 | 0.5436 | 0.4972 | 6.3818 | 0.3592 | 59.9076 | 1.0491 | 2.49 | 否（多样性未达标） |
| 0.8 | 0.9906 | 0.5361 | 0.4788 | 6.5996 | 0.3368 | 62.6482 | 1.0215 | 2.47 | 否（多样性未达标） |
| **0.7** | **0.9910** | **0.5223** | **0.4534** | **6.8942** | **0.3088** | **66.1284** | **0.9809** | 2.46 | **是（唯一）** |
| 0.5 | 0.9928 | 0.4852 | 0.4018 | 7.4346 | 0.2489 | 73.7588 | 0.9171 | 2.44 | 否（genre_jaccard 降 0.0631 超阈值） |

判定阈值：多样性 `pairwise 相对降 ≥10%` 或 `distinct_genres +≥0.5`；相关性 `hit@10 降幅 ≤0.01` 且 `genre_jaccard 降幅 ≤0.03`。
λ=0.7：pairwise 相对降 **11.51%**、distinct +**0.6890**、hit 降幅 −0.0054（实际略升）、genre_jaccard 降幅 0.0260 → 达标，**已以 `diversify=true` 可选参数集成，默认关闭**。
一致性：λ=1.0 与 `similar_games` 全量 5000 款逐一比对 **0 处不一致**；基线指标与 v3 逐项相同。
冷启动（≤8 标签，n=75）：λ=1.0 hit 0.9333 / jaccard 0.4958 / pairwise 0.4746 / distinct 7.3733；λ=0.7 hit 0.9467 / jaccard 0.4573 / pairwise 0.3875 / distinct 8.4533。
注意：**逐游戏效果不保证**（如 Terraria appid 105600 pairwise 0.6165 → 0.6469 反升；标签≤8 的冷启动 genre_jaccard 降 0.0385，建议该场景不用，见 docs/API文档.md:437）；hit 略升不能解读为相关性变强。

---

## 4. 预测模型（LightGBM，500 树，random_state=42）

**PPT 一句话结论**：全特征模型留出 AUC 0.8247、发售前模型时间外 AUC 0.7882，概率校准良好（ECE 0.0373 / 0.0400）；第一重要特征是平均时长（现状解释）与开发商历史口碑（发售前预测 0.4571）；三项改进实验均未达集成门槛，保持现有模型不变。

### 4.1 全特征模型（76 维，n=5000，正类占比 0.7228）

| 数字 | 口径/备注 | 来源文件 |
|---|---|---|
| 5 折分层 CV：AUC **0.8137 ± 0.0215**；F1 **0.8639 ± 0.0153**；Accuracy **0.7938** | 训练集内 CV | `model_metrics.json` → `cv` |
| 80/20 分层留出（4000/1000）：AUC **0.8247**；F1 **0.8630**；Accuracy **0.7910** | 主指标，PPT 首选 | `model_metrics.json` → `holdout` |
| 校准（严格 holdout，仅在 X_train 重训）：Brier **0.1437**；log_loss **0.4470**；ECE **0.0373**；AUC 0.8247 | n=1000，正类 0.723；ECE<0.05 可把 probability 当概率用 | `model_calibration.json` → `full_model.strict_holdout` |
| 全量模型在留出集打分（有泄漏，仅参考）：Brier 0.0454 / log_loss 0.1866 / ECE 0.1149 / AUC 0.9943 | **不要对外引用**，对外一律用 strict_holdout | `model_calibration.json` → `full_model_on_holdout`、docs/模型评估.md:179-180 |
| Top 特征（importance）：average_forever **0.4371**、ccu_log 0.1046、median_forever 0.0994、name_length 0.0737、release_year 0.0682、price 0.0635 | 依赖热度/时长类售后特征，只解释现状、不能预测未上市新游 | `model_metrics.json` → `feature_importance` |
| 错误分析（严格 holdout，阈值 0.5）：TP 658 / FP 144 / FN 65 / TN 133；Precision 0.8204 / Recall 0.9101；FP 占错误 68.90% | 偏正向预测 | `model_error_analysis.json` → `full_model.confusion_matrix` |

### 4.2 发售前模型（90 维，仅用发售前可得信息）

| 数字 | 口径/备注 | 来源文件 |
|---|---|---|
| 5 折 CV：AUC **0.8048 ± 0.0178**；F1 **0.8619 ± 0.0085**；Accuracy **0.7884** | 比全特征 CV 仅低 0.009 | `model_metrics.json` → `pre_release.cv` |
| 时间外验证（≤2022 训练 3987 / ≥2023 测试 1013）：AUC **0.7882**；F1 **0.8426**；Accuracy **0.7621**；Brier **0.1623**；log_loss 0.5013；ECE **0.0400** | 测试集正类 0.7019 | `model_metrics.json`、`model_calibration.json` → `pre_release.temporal_2023` |
| 滚动验证 AUC：2022 **0.7723**（n=378）、2023 **0.8111**（n=387）、2024 **0.7969**（n=418）、2025 **0.7381**（n=194） | 2025 样本少、波动大 | `model_metrics.json` → `pre_release.rolling` |
| 三模型对比（CV AUC）：LR **0.7757**、RF **0.8009**、LGBM **0.8048** | LightGBM 最优 | `model_metrics.json` → `pre_release.model_comparison` |
| Top 特征：developer_prior_positive_rate **0.4571**、achievements 0.0817、languages_count 0.0678、name_length 0.0651、price 0.0607、categories_count 0.0557 | 开发商历史口碑占近一半 | `model_metrics.json` → `pre_release.feature_importance` |
| 分组（时间外）：has_history n=356，AUC **0.7827**，Brier 0.1839，F1 0.7904，Acc 0.7051，正类 0.6348；no_history n=657，AUC **0.7890**，Brier 0.1506，F1 0.8680，Acc 0.7930，正类 0.7382 | 两组相当，不宜解读为“无历史更好”；说明模型不只靠历史特征 | `model_calibration.json` → `temporal_2023.by_developer_history` |
| 时间外分年份：2023 AUC 0.8111 / 2024 0.8036 / 2025 0.7199 / 2026 0.6667（n=14，仅供参考） | 2025/2026 样本少、不确定性高 | `model_calibration.json` → `by_year` |
| 错误分析（时间外，阈值 0.5）：TP 645 / FP 175 / FN 66 / TN 127；Precision 0.7866 / Recall 0.9072；FP 占错误 72.61% | 错误集中在 2025 新游、10–20 价格带等 | `model_error_analysis.json` → `pre_release.confusion_matrix` |

### 4.3 改进实验（均未集成，生产模型未改动）

集成门槛：AUC 提升 ≥ +0.005 且 Brier 不升（文本特征另要求多种子均值达标）。来源：`exp_model_improve.json`、`exp_model_text_robust.json`、docs/模型评估.md §11–§12。

| 实验 | 最佳变体 | ΔAUC | ΔBrier | 结论 | 来源 |
|---|---|---:|---:|---|---|
| 开发商历史贝叶斯平滑（发售前时间外 split） | m=5 | **+0.0010** | 0.0000 | 未达门槛，不集成（m=10 −0.0027；m=20 0.0000；laplace −0.0089） | `exp_model_improve.json` → `developer_prior_smoothing` |
| 开发商别名归一（同上 split） | conservative −0.0098；full −0.0065 | −0.0065~−0.0098 | +0.0036~+0.0039 | 合并且 42/59 组（213/324 行，4.26%/6.48%），AUC 反降且有误合并风险，不做 | `exp_model_improve.json` → `developer_alias` |
| 简介文本·手工特征（全特征 76→95 维，单 split） | manual | −0.0010 | +0.0005 | 未达门槛 | `exp_model_improve.json` → `text_features` |
| 简介文本·TF-IDF 200（单 split） | tfidf_200 | −0.0064 | +0.0024 | 未达门槛 | 同上 |
| 简介文本·TF-IDF 500（单 split seed=42） | tfidf_500（76→576 维） | **+0.0078** | −0.0034 | 单次达标，但稳健性复验失败 | 同上；`exp_model_text_robust.json` |
| 文本复验 A：固定 split，仅换 LGBM random_state 0/1/2（3 种子） | tfidf_500 | 均值 +0.0042（门槛 +0.005） | 均值 −0.0022 | 略低于门槛，不集成 | `exp_model_improve.json` → `robustness_seed_check` |
| 文本复验 B：5 个 split 种子 42/7/2024/123/999 | tfidf_500 | 均值 **−0.0022 ± 0.0063**，仅 2/5 种子提升 | 均值 **+0.0038 ± 0.0045** | `robust=false`，**不集成**（正式结论） | `exp_model_text_robust.json` → `conclusion` |
| 文本复验·发售前时间外 split（单 split） | 90+TF-IDF 500（590 维） | +0.0102 | +0.0010 | Brier 升，仅 1 split，不足以集成 | 同上 → `pre_release_model` |

注意：文本特征实验**未合入生产**，PPT/简历**不能写“已使用文本特征/TF-IDF”**；可写“做了文本特征探索并因跨种子不稳健而放弃，体现实验严谨性”。两种稳健性检查口径不同（3 种子固定 split vs 5 个 split 种子），引用时注明。

### 4.4 阈值与误判成本实验（第 4 轮新增，不改生产阈值 0.5）

来源：`exp_model_threshold.json`、docs/模型评估.md §14；脚本 `scripts/exp_model_threshold.py`。两 split 基线（AUC/Brier/0.5 阈值混淆矩阵）与 §4.2/错误分析逐项一致。

| 数字 | 口径/备注 | 来源文件 |
|---|---|---|
| F1 最优阈值：发售前 **0.40**（F1 0.8474 vs 0.50 时 0.8426，+0.0048）；全特征 **0.35**（F1 0.8688 vs 0.8630，+0.0058） | 0.35–0.55 区间 F1 平坦（发售前极差 0.0048，全特征 0.0097）；最优阈值在测试集上选出，存在乐观偏差 | `exp_model_threshold.json` → `threshold_sweep` |
| 误判成本比最优阈值（发售前 / 全特征）：1:1 → 0.56 / 0.57；1:2 → 0.34 / 0.33；1:3 → 0.30 / 0.32；1:0.5 → 0.64 / 0.70（顶到上界） | 成本比 1:3 表示漏判比误报贵 3 倍；方向与 F1 最优相反；各情景相对 0.50 成本降 3%–22%；**成本比是假设情景** | `exp_model_threshold.json` → `cost_analysis` |
| 分组阈值 0.33–0.62 且两 split 方向不一致（5-10 价格带 0.42 vs 0.58；2024–2025 新游 0.35 vs 0.43） | 所有分组 n≥30，但测试集内挑选，不支持按组硬编码阈值 | `exp_model_threshold.json` → `group_analysis` |
| 结论：**保持生产阈值 0.50**，对外说明“0.5 为默认硬分类阈值，可按业务成本在验证集内调整，0.35–0.55 区间 F1 不敏感” | 若改阈值需在训练集/CV 内选并同步 `predicted_class`/`label` 与所有按 0.5 口径的 F1/Acc/混淆矩阵数字 | docs/模型评估.md §14.4 |

### 4.5 回归与三档分类对照实验（第 5 轮新增，不改生产模型）

来源：`exp_model_regression.json`、docs/模型评估.md §15；脚本 `scripts/exp_model_regression.py`。两 split 二分类基线（F1/Acc/AUC）与 §4.2/§14 逐项复现一致；所有方案均未超过二分类，**保持二分类生产模型（76/90 维、阈值 0.5）**。

| 数字 | 口径/备注 | 来源文件 |
|---|---|---|
| 回归 `LGBMRegressor` 预测 `positive_rate`（0–1 连续）：全特征 MAE **0.0677** / RMSE 0.0960 / Pearson 0.6170 / Spearman 0.6301；发售前 MAE **0.0817** / RMSE 0.1127 / Pearson 0.5250 / Spearman 0.5624 | 无越界预测（全特征 0.5468–0.9970；发售前 0.5428–0.9825） | `exp_model_regression.json` → `regression` |
| 回归按 `pred>=0.8` 还原二分类：全特征 F1 0.8548（−0.0082）/ Acc 0.7880（−0.0030）；发售前 F1 0.8411（−0.0015）/ Acc 0.7710（+0.0089）；排序 AUC 0.8316 / 0.7916（+0.0069 / +0.0034） | 配对 bootstrap n=2000：全特征 ΔF1 95%CI [−0.0053, 0.021]、ΔAcc [−0.017, 0.022]；发售前 ΔF1 [−0.0121, 0.0149]、ΔAcc [−0.0287, 0.0099] → 提升不显著 | 同上 → `comparison.bootstrap` |
| 三档 A（<0.70 / 0.70–0.85 / ≥0.85）：全特征 Acc 0.6670、macro-F1 0.5561、high-only F1 0.8404；发售前 Acc 0.6269、macro-F1 0.4645、high-only F1 0.8242 | low/mid 类 F1 差（全特征 0.4205 / 0.4532；发售前 0.2062 / 0.4052） | `three_class` → `A_070_085` |
| 三档 B（<0.70 / 0.70–0.80 / ≥0.80）：全特征 Acc 0.7560、macro-F1 0.5115、high-only F1 0.8687（+0.0057）/ Acc 0.7920；发售前 Acc 0.7147、macro-F1 0.4351、high-only F1 0.8453（+0.0027）/ Acc 0.7562 | 三档 B 的 high 判定 vs 二分类基线：全特征 ΔF1 95%CI [−0.1563, −0.1193]、ΔAcc [−0.234, −0.184]；发售前 ΔF1 [−0.1775, −0.1383]、ΔAcc [−0.2646, −0.2122] → 显著更差 | `three_class` → `B_070_080`；`comparison.bootstrap` |
| 结论：**保持二分类**（`keep_binary_production=true`）；对外仍输出二分类概率 + 0.5 阈值，回归/三档只作实验对照 | PPT/简历**不能写“已上线三档/回归预测好评率”**；可写“验证了回归与三档分类，因未稳定超过二分类而未采用” | docs/模型评估.md §15.4 |

---

## 5. 工程与测试

**PPT 一句话结论**：FastAPI 19 条统一返回包路由 + 202 条自动化测试（含真实 uvicorn e2e）+ 30 项数据校验 + 12 项环境自检；热路径多数分析接口 1–5ms，8 并发 320 请求 100% 成功。

| 数字 | 口径/备注 | 来源文件 |
|---|---|---|
| 路由 **19** 条，版本 **0.3.0**，统一返回 `{code, message, data}` | 含 404/405/422/500 兜底；OpenAPI 元数据完整；v3.6 起 422 的 `message` 全部中文化（`参数错误：` + 中文原因，多条用 `；` 连接，不再出现英文 Pydantic 描述），业务侧手动校验直接中文、不带 `参数错误：` 前缀 | README.md:7,109；`verify_env.py` 实测 routes=19 |
| 自动化测试 **202 passed**（2026-12-24 实测，含真实 uvicorn e2e，1 条无关第三方 deprecation warning；172 → +3 偏好推荐缓存/排序 → +2 reviews/games 缓存 → +15 边界探测修复 → +3 games/predict 缓存 → +3 缓存隔离/有界淘汰 → +3 reviews/samples 缓存 → +1 缓存 key 归一化） | README 与 docs/B*、契约、总计划、规范均已同步为 202 | 实测 `pytest tests -q`；README.md:8,131 |
| `validate.py` **30 项 PASS，warnings=0** | 完整性/唯一性/一致性/关联完整性 | 实测；README.md:29 |
| `verify_env.py` **12 PASS / 0 warn / 0 fail** | 依赖 12 个可导入；Python 3.13.9 | 实测 |
| 产物：`data/processed/` 现有 **18 个 JSON**（20 个文件 = 18 JSON + 2 joblib） | verify_env 校验其中 11 个核心 JSON；另有 5 个 exp_*.json 实验产物（improve / text_robust / threshold / mmr / regression）、`api_bench.json`、`model_error_analysis.json`；模型 2 个 joblib（76/90 维）；数据包只含 11 JSON + 2 joblib | `ls data/processed/`、`scripts/verify_env.py:55-67` |
| 市场函数缓存基准（`bench_market.py` 2026-12-24 实测）：top_tags(top=20) 冷 **86.5ms** → 热 **0.43ms**；top_tags(top=100) 冷 87.4ms → 热 0.73ms；overview 冷 55.4ms → 热 0.40ms；ai 冷 87.1ms → 热 0.53ms；detail_coverage 冷 47.5ms → 热 0.41ms；metacritic 冷 22.3ms → 热 0.38ms；其余 0.25–0.60ms | 模块级缓存按 db mtime_ns+size 失效；文档口径：top_tags 冷约 87ms（优化前约 410ms），热命中 <1ms；**v3.6（2026-12-25）**：`/api/analytics/tags` 的 `top` 上限已由 100 放开到 500（静默收敛 1–500、默认 20 不变），`top=500` 一次取全 462 个标签、`top=100` 仍 100 条（本行为 12-24 旧时点基准，`top=20`/`top=100` 两组实测仍有效） | 实测输出；docs/API文档.md:107；README.md:108 |
| 接口性能（`docs/API性能.md`，真实单 worker uvicorn，最新一次 12:01 运行）：18/19 条路由 warm p50 <5ms（1.35–3.37ms）；唯一 ≥5ms 为 `preference` **15.06ms**（p95 16.00ms；优化前 85.65 / 110.58ms）；`games` 列表 cold 21.95 → warm p50 **2.42ms**（加缓存前 18.36ms）；`predict/730` cold 1287.45 → warm p50 **3.37ms**（加缓存前 17.26ms）；`reviews/games` warm p50 **1.57ms**（优化前 32.81ms）；`reviews` warm p50 **2.00ms**、`reviews/samples` **1.43ms**（加缓存前 7.17 / 6.53ms）；diversify=true warm p50 4.86ms；8 并发 QPS 124.1 / p95 16.52ms | 单机回环，仅作参考；同日多次运行绝对值有波动（QPS 49.4–125.8），只把同一次运行内 cold→warm 降幅当稳定结论；`data/processed/api_bench.json` 生成于 2026-12-24T12:01:12+08:00 | docs/API性能.md、`api_bench.json` |
| 8 并发 320 请求：成功率 **100%**，总耗时 2.544s，QPS **125.8**，平均 11.59ms，p50 8.88ms，p95 **17.65ms**，max 103.69ms（最新一次 11:44；同日 3 次运行 QPS 68.5 / 68.9 / 125.8、p95 45.91 / 37.69 / 17.65；优化前 QPS 71.2 / p95 111.39ms） | 8 线程 × 8 代表路由轮转 ×5；并发组合含 games 列表与 predict，二者结果缓存命中；单机重复运行波动大；非生产级压测 | docs/API性能.md、README.md:110 |
| 模型推理单次约 20ms（无结果缓存时 warm p50 约 17ms，11:28 测得）；`/api/predict/{appid}` 模型 bundle 按 mtime 缓存，v3.5 起推理结果也缓存（warm p50 3.91ms） | 推理结果已缓存（按 db + 模型文件签名 + appid，404 不缓存，命中深拷贝返回） | docs/API文档.md §1.4、docs/API性能.md |

---

## 6. 口径红线 / 答辩防守（易被问到的坑）

| # | 红线/坑 | 建议说法（防守口径） | 依据 |
|---|---|---|---|
| 1 | **时效性** | 数据为 2026-12-20 官方快照；与 12-23 实时榜单交集 1214 款好评率平均绝对差仅 0.62pp，3 天窗口内可用，但不代表实时行情 | `live_vs_snapshot.json` |
| 2 | **评论无时间戳** | `reviews.timestamp` 全为 0（无真实时间），趋势接口 `trend` 恒为空数组；评论分析全部是“静态截面”，不做时间趋势/情感演化 | docs/需求底稿.md:87；DB 实测 timestamp 全 0 |
| 3 | **抽样偏差** | 评论为 Top100 款×500 条抽样，与全量好评率平均绝对偏差 4.27pp、最大 Batman −31.45pp，且长评更偏差评（91.66%→79.28%）；总体好评率一律以 games.positive_rate 为准 | `review_quality.json` |
| 4 | **情感分是词典法** | VADER 规则词典，与玩家点赞一致率严格 0.7401 / 宽松 0.7521，负类 F1 仅 0.3575；仅作辅助参考，不是“训练的情感模型” | `vader_validation.json` |
| 5 | **模板/重复污染** | 原始数据 15.75% 为 `Early Access Review` 模板、14.95% 冗余重复；已剔除后才入库；只能写“疑似复读/模板污染”，数据缺 steamid/票数，**不能断言刷评** | `review_quality.json`、docs/评论数据质量.md:172 |
| 6 | **Metacritic 覆盖** | 仅 1,930 款（38.6%）有媒体分，结论只代表该子集，不得外推全量；相关 0.52 是中度相关，不是“一致” | `market_extra.json` |
| 7 | **发行商未清洗** | 按 publisher 原始字符串分组（如 “FromSoftware, Inc.,Bandai Namco Entertainment” 合并串、大小写变体未归一），Valve 12.48% 是下限式估计；HHI 228.2 是**低集中度**，不能说“垄断” | `market_extra.json`、docs/需求底稿.md:241 |
| 8 | **AI 披露相关≠因果** | 披露组 0.8066 vs 未披露 0.8437 只是相关；披露组含 PUBG 等大型在线游戏、样本仅 109 款、受披露政策与舆论影响；不能说“用 AI 导致好评率下降” | `market_v3.json`、docs/需求底稿.md:93 |
| 9 | **DLC 描述非因果** | DLC 档位与好评率/拥有量是描述性关联（0 档 0.8381、1–2 档 0.8633 最高后回落），不能推断“加 DLC 提升/降低口碑” | `market_v3.json` |
| 10 | **拥有量不是销量** | owners 为 SteamSpy 区间估算取中值（owners_mid），不是真实销量；owners 口径只用于量级与档位 | docs/需求底稿.md:82、`live_vs_snapshot.json` |
| 11 | **hit@10 饱和** | 随机基线 0.9623 vs 模型 0.9856（lift 仅 1.0242），大类型基线甚至更高；不能拿 hit@10 当“推荐准确率 98.6%”宣传；核心证据用 genre_jaccard 0.5483 vs 0.2391（2.29×） | `recommend_eval.json`、docs/推荐评估.md:59 |
| 12 | **MMR 逐游戏不保证** | λ=0.7 是全量均值达标（pairwise −11.51%），个别游戏多样性反而下降（Terraria 0.6165→0.6469），冷启动（≤8 标签）genre_jaccard 降 0.0385；默认关闭、可选开启 | docs/API文档.md:437、docs/推荐评估.md:256 |
| 13 | **模型预测是概率非事实** | 输出为“成为高口碑（好评率≥0.8）的概率”，阈值 0.5 固定未按业务成本调整；2025 滚动 AUC 0.7381、2026 仅 14 款；概率校准 ECE 0.0373/0.0400 可信但近期年份不确定性更高；**v3.6（2026-12-25）**：`/api/predict/{appid}` 顶层与 `pre_release` 显式返回 `decision_threshold: 0.5`（判档阈值，`predicted_class`/`label` 按 `probability >= 0.5` 判定），响应里的 `threshold: 0.8` 只是正类定义（好评率 ≥0.8 记正类）、**不是判档阈值** | `model_calibration.json`、docs/模型评估.md:250,257 |
| 14 | **文本特征未集成** | TF-IDF 500 单次 +0.0078 但 5 种子均值 −0.0022、仅 2/5 提升，判定不集成；**不能写“已用文本/简介特征”**，只能写“探索并验证不稳健后放弃” | `exp_model_text_robust.json` |
| 15 | **全特征模型不能预测新游** | 依赖 average_forever、ccu 等发售后特征，只解释现状；预测未上市游戏须用发售前 90 维模型 | `model_metrics.json`、README.md:222 |
| 16 | **好评率口径** | 简单平均 0.8429（5000 款均值）≠ 评论加权 0.8647（119,689,067/138,413,581）≠ 抽样评论 0.8685；报告写清用的是哪个 | `data/steam.db` |
| 17 | **标签无计数** | game_tags.tag_count 全为 1，标签热度=覆盖游戏数；库中无精确 `Roguelike` 标签，前端用真实标签 | README.md:221 |
| 18 | **偏好推荐评估边界** | 200 组随机用例只验证规则一致性（0 违规、0 空理由），无真实用户点击/满意度数据 | docs/推荐评估.md:195 |
| 19 | **缓存/性能数字** | 性能为本机单 worker 实测，不同机器/负载有差异；引用注明环境（Python 3.13.9、Windows 11） | docs/API性能.md |

---

## 7. 不一致 / 待核对清单（以 JSON 与 DB 为准）

| # | 项目 | 不一致情况 | 采用口径 |
|---|---|---|---|
| 1 | 自动化测试数 | 已统一为 **202 passed**（2026-12-24 实测：172 + 偏好推荐缓存/排序 3 个 + reviews/games 缓存 2 个 + 第 4 轮边界探测修复 15 个 + 第 5 轮 games/predict 缓存 3 个）；README、docs/B*、接口契约、总计划、协作规范、给B说明均已同步；仅历史变更记录行保留当时的 172/175 | **202 passed**（实测） |
| 2 | 文本特征稳健性均值 | `exp_model_improve.json` 的 3 种子（固定 split，换 random_state 0/1/2）均值 **+0.0042**（Brier −0.0022）；`exp_model_text_robust.json` 的 5 个 split 种子均值 **−0.0022**（Brier +0.0038，2/5 提升） | 以 **`exp_model_text_robust.json`（5 split 种子，−0.0022）** 为正式结论；3 种子结果仅作补充说明。两者均判“不集成” |
| 3 | 差评主题“全局占比” | docs/需求底稿.md:224 把“差评内占比”（27.91% 等）称为“全局占比” | 口径为**占 6,577 条差评的比例**；若按全部 50,000 条样本计算见 §1.3 第四列（综合体验与剧情 3.67% 等），PPT 需写清分母 |
| 4 | 冷启动样本口径 | v3 评估冷启动 = 标签数 **≤6，n=34**（hit 0.9118 / jaccard 0.4824）；MMR 实验冷启动 = 标签数 **≤8，n=75**（hit 0.9333 / jaccard 0.4958） | 两个口径都真实，引用时必须带标签阈值，不可混用 |
| 5 | `data/processed/` 产物数 | verify_env 报“11 个 JSON 均可解析”，实际目录现有 **18 个 JSON**（多出 exp_model_improve / exp_model_text_robust / exp_model_threshold / exp_model_regression / exp_recommend_mmr / api_bench / model_error_analysis） | verify_env 只校验 11 个核心运行产物；实验与基准 JSON 不打包进 B 数据包（docs/B交接:400 说明 exp_*.json 不打包） |
| 6 | 测试输出 warning | `pytest` 有 1 条第三方 StarletteDeprecationWarning（httpx），非项目代码问题 | 不影响通过数 |
| 7 | `scripts/train_model.py` | docs/模型评估.md:377 记录任务书提到的 `scripts/train_model.py` 实际不存在 | 全特征训练逻辑在 `src/model/train.py` |
| 8 | **v3.6 口径（2026-12-25）** | 本速查写于 2026-12-24（`docs/API文档.md` v3.5 时点），文中测试数 202、文档版本 v3.5 及更早引用为历史时点值；`docs/API文档.md` / `docs/接口契约.md` 已升至 **v3.6**（①②③④的就近补注见 §1.1、§5、§6 #13） | 以 `docs/API文档.md` v3.6、`docs/接口契约.md` v3.6 为准；B 侧 21 条验收问题仍在修，状态见 `验收问题清单_给B_2026-12-25.xlsx` |
