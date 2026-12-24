# API 性能实测

本文数字来自 `scripts/bench_api.py` 的真实运行结果（单机、回环网络、单 worker uvicorn），原始数据见 `data/processed/api_bench.json`（生成时间 2026-12-24T12:01:12+08:00）。所有数字均为本机实测，未做任何修饰。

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
| GET | `/api/health` | 27.09 | 3.44 | 3.24 | 4.28 | 4.65 | OK |
| GET | `/api/games?page=1&page_size=20` | 21.95 | 2.40 | 2.42 | 3.20 | 3.30 | OK |
| GET | `/api/games/730` | 3.86 | 3.09 | 2.91 | 3.93 | 4.44 | OK |
| GET | `/api/recommend/similar/730?top=10` | 326.18 | 2.98 | 2.83 | 3.74 | 4.30 | OK |
| POST | `/api/recommend/preference {"tags":["Action","Indie"],"price_max":20,"top":10}` | 184.96 | 16.00 | 15.06 | 16.00 | 39.60 | OK |
| GET | `/api/analytics/overview` | 64.61 | 1.52 | 1.46 | 2.15 | 2.47 | OK |
| GET | `/api/analytics/tags?top=20` | 89.59 | 1.72 | 1.53 | 2.37 | 2.82 | OK |
| GET | `/api/analytics/price` | 19.96 | 1.54 | 1.39 | 2.14 | 3.05 | OK |
| GET | `/api/analytics/year` | 20.16 | 1.91 | 1.83 | 2.54 | 2.79 | OK |
| GET | `/api/analytics/genre?top=10` | 35.60 | 1.93 | 1.71 | 2.72 | 3.24 | OK |
| GET | `/api/analytics/positive-rate` | 4.02 | 1.47 | 1.35 | 1.96 | 2.50 | OK |
| GET | `/api/analytics/top-games?top=10` | 17.79 | 1.73 | 1.54 | 2.59 | 2.95 | OK |
| GET | `/api/analytics/metacritic` | 585.75 | 1.65 | 1.54 | 2.36 | 2.54 | OK |
| GET | `/api/analytics/publishers` | 23.55 | 1.77 | 1.71 | 2.33 | 2.51 | OK |
| GET | `/api/analytics/ai` | 173.02 | 2.71 | 2.59 | 3.72 | 3.79 | OK |
| GET | `/api/analytics/reviews?appid=105600` | 7.57 | 2.07 | 2.00 | 2.67 | 2.70 | OK |
| GET | `/api/analytics/reviews/games?limit=20` | 33.05 | 1.71 | 1.57 | 2.15 | 2.33 | OK |
| GET | `/api/analytics/reviews/samples?appid=105600&n=3` | 4.48 | 1.60 | 1.43 | 2.63 | 2.87 | OK |
| GET | `/api/predict/730` | 1287.45 | 3.50 | 3.37 | 4.16 | 4.32 | OK |

补充：`GET /api/recommend/similar/730?top=10&diversify=true`（同属相似推荐路由的变体，不计入 19 条）：cold 6.66 ms，warm mean 4.96 / p50 4.86 / p95 5.35 / max 5.90 ms，状态 OK。

## 并发测试（8 线程 / 320 请求）

| 指标 | 实测值 |
|---|---:|
| 总请求数 | 320 |
| 总耗时 | 2.578 s |
| QPS | 124.1 |
| 成功数 / 成功率 | 320 / 100.00% |
| 平均延迟 | 10.99 ms |
| p50 | 8.67 ms |
| p95 | 16.52 ms |
| max | 97.81 ms |

## 结论

1. **热命中 < 5 ms 的接口**（共 18 条）：health、games、games/730、recommend/similar/730、overview、tags、price、year、genre、positive-rate、top-games、metacritic、publishers、ai、reviews、reviews/games、reviews/samples、predict/730，warm p50 在 1.35–3.37 ms。其中 `games` 列表与 `predict/730` 本轮新增结果缓存（按 db / 模型文件签名失效、返回深拷贝）：`games` 列表 cold 21.95 → warm p50 2.42 ms（p95 3.20），`predict/730` cold 1287.45 → warm p50 3.37 ms（p95 4.16），`reviews` 单款详情与 `reviews/samples` 本轮也新增结果缓存（按 db 签名 + appid（+n），命中深拷贝、404 不缓存）：本轮 warm p50 2.00 / 1.43 ms（cold 7.57 / 4.48 ms；加缓存前另一次运行测得 7.17 / 6.53 ms）。`reviews/games` 缓存后 warm p50 1.57 ms（p95 2.15，cold 33.05 ms 为首次全表聚合，优化前 cold≈warm 约 33 ms）。`diversify=true` 需额外做 MMR 重排，warm p50 4.86 ms。
2. **热请求在 5 ms 以上的接口**（共 1 条）：
   - `recommend/preference` warm p50 15.06 ms / p95 16.00 ms：偏好推荐对全库候选打分（快照缓存 + 内存过滤 + 两阶段打分）。**优化前后**：优化前 warm p50 85.65 / p95 110.58 ms；加入全库快照缓存后本轮 warm p50 15.06 / p95 16.00 ms（11:28 同代码测得 13.42 / 16.10 ms，绝对值随机器状态波动，见第 5 条）；cold 184.96 ms 为首次建快照（进程生命周期内只发生一次，56 组参数输出与优化前逐字节一致）
3. **cold 首次开销来源**（按 cold 从高到低前 8 条）：`predict/730` 1287.45 ms（首次加载两个 joblib 模型并推理）、`metacritic` 585.75 ms（首次 `import pandas` 与统计计算）、`recommend/similar/730` 326.18 ms（首次构建标签 TF-IDF 矩阵）、`recommend/preference` 184.96 ms（首次构建全库快照）、`ai` 173.02 ms（首次模块导入 / 建缓存）、`tags` 89.59 ms（首次模块导入 / 建缓存）、`overview` 64.61 ms（首次模块导入 / 建缓存）、`genre` 35.60 ms（首次模块导入 / 建缓存）；其余 11 条 cold ≤ 33.05 ms，为首次导入分析模块与查询。cold 只在进程启动后的第一次请求发生，之后命中缓存。
4. **并发表现与瓶颈**：8 并发下 100.00% 成功，QPS 124.1，p50 8.67 ms、p95 16.52 ms、max 97.81 ms（总耗时 2.578 s）。并发路由组合包含 `games` 列表与 `predict`，二者结果缓存命中后不再重复查询 / 推理；提示：当前是单 worker 单机测试，不能视为高并发生产级压测；FastAPI 同步端点在线程池中执行，受 Python GIL 限制，SQLite 每请求新建只读连接；若需更高并发，可考虑多 worker 或连接复用。
5. **波动说明**：同一台机器在同一天多次运行结果会明显波动（受后台进程、磁盘缓存、杀毒扫描、并行子任务等影响）：8 并发 QPS 同日测得 49.4 / 52.5 / 68.5 / 68.9 / 104.0 / 124.1 / 125.8（p95 16.52–56.01 ms）；单路由 warm p50 也有约 2 倍波动（如 `preference` 同日 13.42–28.19 ms、`health` 2.94–7.55 ms、`reviews` 3.82–7.17 ms）。本文表格与并发表为其中一次运行（机器相对空闲时）的原始值，未做挑选平均或修饰；稳定结论以**同一次运行内**的 cold→warm 降幅与缓存命中前后对比为准，跨运行的绝对值对比（如“比上次快/慢”）不作依据；正式引用请在同一环境重跑复现。

## 复现

在仓库根目录执行：

```bash
D:/anaconda3/python.exe scripts/bench_api.py
```

脚本约 15 秒完成，结果覆盖写入 `data/processed/api_bench.json` 并打印控制台表格。不同机器（CPU、磁盘、Python/依赖版本）以及同一机器的负载状态都会导致结果有差异，引用时请注明测试环境并以实际复现为准。
