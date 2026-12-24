# API 性能实测

本文数字来自 `scripts/bench_api.py` 的真实运行结果（单机、回环网络、单 worker uvicorn），原始数据见 `data/processed/api_bench.json`（生成时间 2026-12-24T11:14:09+08:00）。所有数字均为本机实测，未做任何修饰。

## 测试方法

- **服务**：真实启动 `uvicorn src.api.main:app --host 127.0.0.1 --port <空闲端口> --workers 1 --log-level warning` 子进程，脚本退出时 terminate/kill。
- **环境**：Python 3.13.9、uvicorn 0.58.0、httpx 0.28.1（同步客户端）、Windows-11-10.0.26300-SP0。
- **就绪检查**：轮询 `GET /api/health`（超时 30s）。因此 `/api/health` 的 cold 已不含进程启动与模块导入开销。
- **单路由测速**：每条路由第 1 次请求记为 **cold**（含首次模块导入、模型加载、进程内缓存填充）；随后预热 2 次，再连续请求 20 次记为 **warm**。每次均校验 HTTP 200 且返回包 `code == 0`。耗时由 `time.perf_counter()` 在客户端侧测量，包含 HTTP 往返与 JSON 序列化。
- **统计口径**：mean 为算术平均，p50/p95 为最近秩百分位（nearest-rank），单位 ms，保留 2 位小数。
- **并发测试**：`ThreadPoolExecutor` 8 线程，每线程独立 `httpx.Client`（keep-alive 连接上限 4）并用 Barrier 同步起跑；对 8 条代表路由（overview、tags、metacritic、publishers、reviews、similar、predict、games）轮转各发 5 次，共 320 请求。
- **数据**：只读 `data/steam.db`（games 5000 款、reviews 50000 条抽样），不写库。

## 全部 19 条路由实测

| 方法 | 路径（代表参数） | cold ms | warm mean | warm p50 | warm p95 | warm max | 状态 |
|---|---|---:|---:|---:|---:|---:|---|
| GET | `/api/health` | 5.03 | 3.44 | 3.29 | 4.03 | 4.32 | OK |
| GET | `/api/games?page=1&page_size=20` | 20.48 | 20.24 | 19.63 | 22.02 | 22.15 | OK |
| GET | `/api/games/730` | 4.93 | 3.64 | 3.57 | 4.19 | 4.47 | OK |
| GET | `/api/recommend/similar/730?top=10` | 370.09 | 2.88 | 2.78 | 3.33 | 3.39 | OK |
| POST | `/api/recommend/preference` `{"tags":["Action","Indie"],"price_max":20,"top":10}` | 86.97 | 89.09 | 85.65 | 110.58 | 113.40 | OK |
| GET | `/api/analytics/overview` | 76.11 | 1.93 | 1.81 | 2.42 | 2.85 | OK |
| GET | `/api/analytics/tags?top=20` | 101.04 | 2.05 | 1.88 | 2.74 | 2.91 | OK |
| GET | `/api/analytics/price` | 21.97 | 1.81 | 1.75 | 2.11 | 2.37 | OK |
| GET | `/api/analytics/year` | 20.77 | 2.01 | 2.09 | 2.51 | 2.57 | OK |
| GET | `/api/analytics/genre?top=10` | 35.56 | 1.70 | 1.60 | 2.26 | 2.41 | OK |
| GET | `/api/analytics/positive-rate` | 3.88 | 1.45 | 1.33 | 1.91 | 2.18 | OK |
| GET | `/api/analytics/top-games?top=10` | 19.15 | 1.85 | 1.86 | 2.30 | 2.80 | OK |
| GET | `/api/analytics/metacritic` | 627.34 | 1.83 | 1.73 | 2.58 | 2.61 | OK |
| GET | `/api/analytics/publishers` | 25.61 | 1.72 | 1.68 | 2.16 | 2.24 | OK |
| GET | `/api/analytics/ai` | 187.77 | 2.57 | 2.48 | 3.06 | 3.21 | OK |
| GET | `/api/analytics/reviews?appid=105600` | 6.91 | 4.71 | 4.66 | 5.44 | 5.63 | OK |
| GET | `/api/analytics/reviews/games?limit=20` | 34.93 | 37.88 | 37.37 | 42.01 | 42.46 | OK |
| GET | `/api/analytics/reviews/samples?appid=105600&n=3` | 4.91 | 4.13 | 3.94 | 5.00 | 5.22 | OK |
| GET | `/api/predict/730` | 1431.61 | 19.14 | 18.92 | 20.23 | 22.05 | OK |

补充：`GET /api/recommend/similar/730?top=10&diversify=true`（同属相似推荐路由的变体，不计入 19 条）：cold 7.52 ms，warm mean 6.80 / p50 6.22 / p95 8.41 / max 8.47 ms，状态 OK。

## 并发测试（8 线程 / 320 请求）

| 指标 | 实测值 |
|---|---:|
| 总请求数 | 320 |
| 总耗时 | 4.492 s |
| QPS | 71.2 |
| 成功数 / 成功率 | 320 / 100.00% |
| 平均延迟 | 31.96 ms |
| p50 | 14.28 ms |
| p95 | 111.39 ms |
| max | 175.43 ms |

## 结论

1. **热命中 < 5 ms 的接口**：多数分析类接口（overview、tags、price、year、genre、positive-rate、top-games、metacritic、publishers、ai）warm p50 在 1.3–2.5 ms，依赖按 db mtime 失效的进程内缓存；`similar`（2.78 ms）、`health`（3.29 ms）、`games/{appid}`（3.57 ms）、`reviews/samples`（3.94 ms）、`reviews`（4.66 ms）也都在 5 ms 内。`diversify=true` 需额外做 MMR 重排，warm p50 6.22 ms。
2. **热请求在十几到几十 ms 的接口**：
   - `predict/730` warm p50 18.92 ms：每次走模型推理（含全特征与发售前两个模型），模型对象有缓存但推理不缓存；
   - `games` 列表 19.63 ms：每次新建 SQLite 连接做 COUNT + 排序分页；
   - `reviews/games` 37.37 ms：对 50000 条评论做全表 GROUP BY 聚合，无缓存，cold≈warm；
   - `recommend/preference` 85.65 ms：按偏好扫描全库候选并打分，无缓存，是热路径最慢接口。
3. **cold 首次开销来源**：`predict/730` 1431.61 ms 来自首次加载两个 joblib 模型并推理；`metacritic` 627.34 ms 来自首次 `import pandas` 与统计计算；`similar` 370.09 ms 来自首次构建标签 TF-IDF 矩阵；`ai` 187.77 ms、`tags` 101.04 ms、`preference` 86.97 ms、`overview` 76.11 ms 来自首次模块导入/建缓存；`price`、`year`、`publishers`、`games`、`top-games` 约 19–26 ms 为首次导入分析模块与查询。
4. **并发表现与瓶颈**：8 并发下 100% 成功，QPS 71.2，p50 14.28 ms、p95 111.39 ms。混合负载中 `preference`（~86 ms）、`reviews/games`（~37 ms）、`games`/`predict`（~19 ms）拉高了 p95；同机另一次运行的并发结果为 89.5 QPS、p95 91.47 ms，单机波动主要受调度与磁盘/缓存状态影响。提示：当前是单 worker 单机测试，不能视为高并发生产级压测；FastAPI 同步端点在线程池中执行，受 Python GIL 限制，SQLite 每请求新建只读连接，慢接口（preference、reviews/games）会占用线程并放大尾延迟。若需更高并发，可考虑多 worker、为只读查询加缓存或优化慢接口 SQL/打分逻辑。

## 复现

在仓库根目录执行：

```bash
D:/anaconda3/python.exe scripts/bench_api.py
```

脚本约 15 秒完成，结果覆盖写入 `data/processed/api_bench.json` 并打印控制台表格。不同机器（CPU、磁盘、Python/依赖版本）以及同一机器的负载状态都会导致结果有差异，引用时请注明测试环境并以实际复现为准。
