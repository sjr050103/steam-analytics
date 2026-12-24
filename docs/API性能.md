# API 性能实测

本文数字来自 `scripts/bench_api.py` 的真实运行结果（单机、回环网络、单 worker uvicorn），原始数据见 `data/processed/api_bench.json`（生成时间 2026-12-24T11:19:22+08:00）。所有数字均为本机实测，未做任何修饰。

## 测试方法

- **服务**：真实启动 `uvicorn src.api.main:app --host 127.0.0.1 --port <空闲端口> --workers 1 --log-level warning` 子进程，脚本退出时 terminate/kill。
- **环境**：Python 3.13.9、uvicorn 0.58.0、httpx 0.28.1 sync、Windows-11-10.0.26300-SP0。
- **就绪检查**：轮询 `GET /api/health`（超时 30s）。因此 `/api/health` 的 cold 已不含进程启动与模块导入开销。
- **单路由测速**：每条路由第 1 次请求记为 **cold**（含首次模块导入、模型加载、进程内缓存填充）；随后预热 2 次，再连续请求 20 次记为 **warm**。每次均校验 HTTP 200 且返回包 `code == 0`。耗时由 `time.perf_counter()` 在客户端侧测量，包含 HTTP 往返与 JSON 序列化。
- **统计口径**：mean 为算术平均，p50/p95 为最近秩百分位（nearest-rank），单位 ms，保留 2 位小数。
- **并发测试**：`ThreadPoolExecutor` 8 线程，每线程独立 `httpx.Client`（keep-alive 连接上限 4）并用 Barrier 同步起跑；对 8 条代表路由（overview、tags、metacritic、publishers、reviews、similar、predict、games）轮转各 5 次，共 320 请求。
- **数据**：只读 `data/steam.db`（games 5000 款、reviews 50000 条抽样），不写库。

## 全部 19 条路由实测

| 方法 | 路径（代表参数） | cold ms | warm mean | warm p50 | warm p95 | warm max | 状态 |
|---|---|---:|---:|---:|---:|---:|---|
| GET | `/api/health` | 29.57 | 3.53 | 3.40 | 4.51 | 4.79 | OK |
| GET | `/api/games?page=1&page_size=20` | 18.69 | 18.40 | 18.29 | 19.12 | 19.26 | OK |
| GET | `/api/games/730` | 3.90 | 3.31 | 3.23 | 4.14 | 4.14 | OK |
| GET | `/api/recommend/similar/730?top=10` | 319.96 | 3.14 | 3.08 | 3.80 | 4.04 | OK |
| POST | `/api/recommend/preference` `{"tags":["Action","Indie"],"price_max":20,"top":10}` | 182.05 | 16.16 | 14.53 | 19.28 | 42.25 | OK |
| GET | `/api/analytics/overview` | 63.32 | 1.62 | 1.44 | 2.51 | 2.76 | OK |
| GET | `/api/analytics/tags?top=20` | 88.96 | 1.80 | 1.70 | 2.52 | 2.67 | OK |
| GET | `/api/analytics/price` | 20.10 | 1.57 | 1.41 | 2.02 | 2.75 | OK |
| GET | `/api/analytics/year` | 19.29 | 1.95 | 1.78 | 3.17 | 3.23 | OK |
| GET | `/api/analytics/genre?top=10` | 35.82 | 1.87 | 1.71 | 2.64 | 3.36 | OK |
| GET | `/api/analytics/positive-rate` | 4.21 | 1.53 | 1.39 | 2.42 | 2.46 | OK |
| GET | `/api/analytics/top-games?top=10` | 17.68 | 1.86 | 1.69 | 2.36 | 2.99 | OK |
| GET | `/api/analytics/metacritic` | 616.98 | 1.70 | 1.52 | 2.52 | 2.65 | OK |
| GET | `/api/analytics/publishers` | 23.52 | 1.79 | 1.64 | 2.63 | 2.91 | OK |
| GET | `/api/analytics/ai` | 166.89 | 2.73 | 2.52 | 3.88 | 3.92 | OK |
| GET | `/api/analytics/reviews?appid=105600` | 6.57 | 4.23 | 4.14 | 4.80 | 4.95 | OK |
| GET | `/api/analytics/reviews/games?limit=20` | 33.95 | 33.05 | 32.81 | 34.32 | 34.65 | OK |
| GET | `/api/analytics/reviews/samples?appid=105600&n=3` | 4.98 | 3.66 | 3.52 | 4.32 | 4.87 | OK |
| GET | `/api/predict/730` | 1217.37 | 17.33 | 17.30 | 18.64 | 20.36 | OK |

补充：`GET /api/recommend/similar/730?top=10&diversify=True`（同属相似推荐路由的变体，不计入 19 条）：cold 6.34 ms，warm mean 5.66 / p50 6.08 / p95 6.96 / max 7.04 ms，状态 OK。

## 并发测试（8 线程 / 320 请求）

| 指标 | 实测值 |
|---|---:|
| 总请求数 | 320 |
| 总耗时 | 3.053 s |
| QPS | 104.8 |
| 成功数 / 成功率 | 320 / 100.00% |
| 平均延迟 | 22.77 ms |
| p50 | 11.78 ms |
| p95 | 68.29 ms |
| max | 124.40 ms |

## 结论

1. **热命中 < 5 ms 的接口**：多数分析类接口（overview、tags、price、year、genre、positive-rate、top-games、metacritic、publishers、ai）warm p50 在 1.4–2.5 ms，依赖按 db mtime 失效的进程内缓存；`similar`（3.08 ms）、`health`（3.40 ms）、`games/{appid}`（3.23 ms）、`reviews/samples`（3.52 ms）、`reviews`（4.14 ms）也都在 5 ms 内。`diversify=true` 需额外做 MMR 重排，warm p50 6.08 ms。
2. **热请求在十几到几十 ms 的接口**：
   - `games` 列表 18.29 ms：每次新建 SQLite 连接做 COUNT + 排序分页；
   - `predict/730` 17.30 ms：每次走模型推理（含全特征与发售前两个模型），模型对象有缓存但推理不缓存；
   - `recommend/preference` 14.53 ms：偏好推荐需对全库候选打分（2000–5000 条）。**优化前后对比**：优化前 warm p50 85.65 ms / p95 110.58 ms、并发 p95 111.39 ms；本轮加入“全库快照缓存（games 行 + 标签倒排，按 db 文件签名失效）”并把返回 dict / 文案构造推迟到排序后的 Top 之后，重测为 warm p50 14.53 ms / p95 19.28 ms（约 6 倍提升，56 组参数输出与优化前逐字节一致）；代价是冷请求首次建快照 cold 从约 87 ms 升到 182.05 ms（进程生命周期内只发生一次）；
   - `reviews/games` 32.81 ms：对 50000 条评论做全表 GROUP BY 聚合，无缓存，cold≈warm，是当前热路径最慢接口。
3. **cold 首次开销来源**：`predict/730` 1217.37 ms 来自首次加载两个 joblib 模型并推理；`metacritic` 616.98 ms 来自首次 `import pandas` 与统计计算；`similar` 319.96 ms 来自首次构建标签 TF-IDF 矩阵；`preference` 182.05 ms 来自首次构建全库快照；`ai` 166.89 ms、`tags` 88.96 ms、`overview` 63.32 ms 来自首次模块导入/建缓存；其余路由约 4–36 ms 为首次导入分析模块与查询。
4. **并发表现与瓶颈**：8 并发下 100.00% 成功，QPS 104.8，p50 11.78 ms、p95 68.29 ms。混合负载中 `reviews/games`（~33 ms）、`games`/`predict`（~18 ms）拉高了 p95；单机重复运行存在波动（受调度与磁盘/缓存状态影响），引用时以实际复现为准。提示：当前是单 worker 单机测试，不能视为高并发生产级压测；FastAPI 同步端点在线程池中执行，受 Python GIL 限制，SQLite 每请求新建只读连接；若需更高并发，可考虑多 worker 或为 `reviews/games` 聚合加缓存。

## 复现

在仓库根目录执行：

```bash
D:/anaconda3/python.exe scripts/bench_api.py
```

脚本约 15 秒完成，结果覆盖写入 `data/processed/api_bench.json` 并打印控制台表格。不同机器（CPU、磁盘、Python/依赖版本）以及同一机器的负载状态都会导致结果有差异，引用时请注明测试环境并以实际复现为准。
