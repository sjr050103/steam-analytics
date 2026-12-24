# API 性能实测

本文数字来自 `scripts/bench_api.py` 的真实运行结果（单机、回环网络、单 worker uvicorn），原始数据见 `data/processed/api_bench.json`（生成时间 2026-12-24T11:28:01+08:00）。所有数字均为本机实测，未做任何修饰。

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
| GET | `/api/health` | 24.63 | 3.11 | 2.94 | 3.86 | 4.09 | OK |
| GET | `/api/games?page=1&page_size=20` | 19.00 | 18.43 | 18.36 | 19.01 | 19.29 | OK |
| GET | `/api/games/730` | 4.26 | 2.88 | 2.65 | 3.79 | 3.88 | OK |
| GET | `/api/recommend/similar/730?top=10` | 319.30 | 2.81 | 2.88 | 3.16 | 3.46 | OK |
| POST | `/api/recommend/preference {"tags":["Action","Indie"],"price_max":20,"top":10}` | 176.64 | 14.79 | 13.42 | 16.10 | 37.24 | OK |
| GET | `/api/analytics/overview` | 67.08 | 1.51 | 1.34 | 2.48 | 2.61 | OK |
| GET | `/api/analytics/tags?top=20` | 87.48 | 1.70 | 1.46 | 2.51 | 2.54 | OK |
| GET | `/api/analytics/price` | 21.13 | 1.47 | 1.28 | 2.15 | 2.81 | OK |
| GET | `/api/analytics/year` | 19.00 | 1.75 | 1.59 | 2.44 | 2.63 | OK |
| GET | `/api/analytics/genre?top=10` | 33.71 | 1.54 | 1.38 | 2.47 | 2.59 | OK |
| GET | `/api/analytics/positive-rate` | 3.66 | 1.32 | 1.18 | 2.14 | 2.21 | OK |
| GET | `/api/analytics/top-games?top=10` | 17.33 | 1.59 | 1.41 | 2.23 | 2.35 | OK |
| GET | `/api/analytics/metacritic` | 566.23 | 1.52 | 1.34 | 2.09 | 2.42 | OK |
| GET | `/api/analytics/publishers` | 22.19 | 1.51 | 1.35 | 2.01 | 2.24 | OK |
| GET | `/api/analytics/ai` | 171.36 | 2.46 | 2.31 | 3.24 | 3.36 | OK |
| GET | `/api/analytics/reviews?appid=105600` | 6.15 | 4.06 | 3.92 | 4.77 | 4.97 | OK |
| GET | `/api/analytics/reviews/games?limit=20` | 32.86 | 1.56 | 1.39 | 2.19 | 2.70 | OK |
| GET | `/api/analytics/reviews/samples?appid=105600&n=3` | 3.55 | 3.47 | 3.34 | 4.37 | 4.48 | OK |
| GET | `/api/predict/730` | 1223.48 | 17.18 | 17.26 | 17.78 | 17.92 | OK |

补充：`GET /api/recommend/similar/730?top=10&diversify=true`（同属相似推荐路由的变体，不计入 19 条）：cold 7.28 ms，warm mean 5.75 / p50 6.20 / p95 6.90 / max 6.94 ms，状态 OK。

## 并发测试（8 线程 / 320 请求）

| 指标 | 实测值 |
|---|---:|
| 总请求数 | 320 |
| 总耗时 | 3.076 s |
| QPS | 104.0 |
| 成功数 / 成功率 | 320 / 100.00% |
| 平均延迟 | 23.79 ms |
| p50 | 12.10 ms |
| p95 | 74.97 ms |
| max | 143.65 ms |

## 结论

1. **热命中 < 5 ms 的接口**（共 16 条）：health、games/730、recommend/similar/730、overview、tags、price、year、genre、positive-rate、top-games、metacritic、publishers、ai、reviews、reviews/games、reviews/samples，warm p50 在 1.18–3.92 ms。其中 `reviews/games` 本轮加缓存后 warm p50 从 32.81 ms 降到 1.39 ms / p95 2.19 ms（cold 32.86 ms 为首次全表聚合，进程内只发生一次；优化前 cold≈warm 约 33 ms，是当时热路径最慢接口；缓存最多 100 条结果按 db 文件签名失效、按 limit 切片，返回与逐次 SQL 逐项一致，`tests/test_api.py` 有缓存/SQL 对照与失效用例）。`diversify=true` 需额外做 MMR 重排，warm p50 6.20 ms。
2. **热请求在 5 ms 以上的接口**（共 3 条）：
   - `games` 列表 18.36 ms：每次新建 SQLite 连接做 COUNT + 排序分页；
   - `predict/730` 17.26 ms：每次走模型推理（含全特征与发售前两个模型），模型对象有缓存但推理不缓存；
   - `recommend/preference` 13.42 ms：偏好推荐需对全库候选打分（2000–5000 条）。**优化前后对比**：优化前 warm p50 85.65 ms / p95 110.58 ms、并发 p95 111.39 ms；本轮加入“全库快照缓存（games 行 + 标签倒排，按 db 文件签名失效）”并把返回 dict / 文案构造推迟到排序后的 Top 之后，重测为 warm p50 13.42 ms / p95 16.10 ms（约 6 倍提升，56 组参数输出与优化前逐字节一致）；代价是冷请求首次建快照 cold 从约 87 ms 升到 176.64 ms（进程生命周期内只发生一次）。
3. **cold 首次开销来源**：`predict/730` 1223.48 ms 来自首次加载两个 joblib 模型并推理；`metacritic` 566.23 ms 来自首次 `import pandas` 与统计计算；`similar` 319.30 ms 来自首次构建标签 TF-IDF 矩阵；`preference` 176.64 ms 来自首次构建全库快照；`ai` 171.36 ms、`tags` 87.48 ms、`overview` 67.08 ms 来自首次模块导入/建缓存；其余路由约 4–36 ms 为首次导入分析模块与查询。
4. **并发表现与瓶颈**：8 并发下 100.00% 成功，QPS 104.0，p50 12.10 ms、p95 74.97 ms、max 143.65 ms。当前热路径最慢的是 `games` 列表（18.36 ms）与 `predict`（17.26 ms），其次是 `preference`（13.42 ms）；单机重复运行存在波动（受调度与磁盘/缓存状态影响），引用时以实际复现为准。提示：当前是单 worker 单机测试，不能视为高并发生产级压测；FastAPI 同步端点在线程池中执行，受 Python GIL 限制，SQLite 每请求新建只读连接；若需更高并发，可考虑多 worker 或为 `games` 列表查询加索引/缓存。

## 复现

在仓库根目录执行：

```bash
D:/anaconda3/python.exe scripts/bench_api.py
```

脚本约 15 秒完成，结果覆盖写入 `data/processed/api_bench.json` 并打印控制台表格。不同机器（CPU、磁盘、Python/依赖版本）以及同一机器的负载状态都会导致结果有差异，引用时请注明测试环境并以实际复现为准。
