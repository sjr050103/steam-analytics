# API 性能实测

本文数字来自 `scripts/bench_api.py` 的真实运行结果（单机、回环网络、单 worker uvicorn），原始数据见 `data/processed/api_bench.json`（生成时间 2026-12-24T11:44:42+08:00）。所有数字均为本机实测，未做任何修饰。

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
| GET | `/api/health` | 6.45 | 7.98 | 7.55 | 8.85 | 17.34 | OK |
| GET | `/api/games?page=1&page_size=20` | 40.76 | 3.16 | 2.96 | 3.52 | 5.25 | OK |
| GET | `/api/games/730` | 4.91 | 4.65 | 4.34 | 5.45 | 7.57 | OK |
| GET | `/api/recommend/similar/730?top=10` | 654.55 | 4.76 | 4.15 | 7.65 | 8.57 | OK |
| POST | `/api/recommend/preference {"tags":["Action","Indie"],"price_max":20,"top":10}` | 440.80 | 30.79 | 28.19 | 41.08 | 52.68 | OK |
| GET | `/api/analytics/overview` | 129.32 | 3.75 | 3.75 | 4.99 | 6.40 | OK |
| GET | `/api/analytics/tags?top=20` | 161.93 | 3.89 | 3.91 | 4.54 | 5.05 | OK |
| GET | `/api/analytics/price` | 39.20 | 2.25 | 2.11 | 2.50 | 3.88 | OK |
| GET | `/api/analytics/year` | 31.73 | 2.83 | 2.54 | 3.71 | 4.87 | OK |
| GET | `/api/analytics/genre?top=10` | 74.11 | 2.81 | 2.70 | 3.55 | 3.77 | OK |
| GET | `/api/analytics/positive-rate` | 7.94 | 2.26 | 1.96 | 3.90 | 4.70 | OK |
| GET | `/api/analytics/top-games?top=10` | 38.98 | 2.75 | 2.73 | 3.23 | 3.31 | OK |
| GET | `/api/analytics/metacritic` | 1271.31 | 2.28 | 2.22 | 2.70 | 3.04 | OK |
| GET | `/api/analytics/publishers` | 23.05 | 3.99 | 3.52 | 5.95 | 6.31 | OK |
| GET | `/api/analytics/ai` | 364.47 | 4.90 | 4.46 | 5.70 | 11.29 | OK |
| GET | `/api/analytics/reviews?appid=105600` | 17.02 | 7.61 | 7.17 | 9.20 | 13.12 | OK |
| GET | `/api/analytics/reviews/games?limit=20` | 81.60 | 3.08 | 2.90 | 3.75 | 4.63 | OK |
| GET | `/api/analytics/reviews/samples?appid=105600&n=3` | 10.37 | 7.11 | 6.53 | 10.12 | 13.35 | OK |
| GET | `/api/predict/730` | 2552.07 | 3.97 | 3.91 | 4.27 | 4.70 | OK |

补充：`GET /api/recommend/similar/730?top=10&diversify=true`（同属相似推荐路由的变体，不计入 19 条）：cold 8.53 ms，warm mean 7.14 / p50 6.49 / p95 10.32 / max 12.74 ms，状态 OK。

## 并发测试（8 线程 / 320 请求）

| 指标 | 实测值 |
|---|---:|
| 总请求数 | 320 |
| 总耗时 | 2.544 s |
| QPS | 125.8 |
| 成功数 / 成功率 | 320 / 100.00% |
| 平均延迟 | 11.59 ms |
| p50 | 8.88 ms |
| p95 | 17.65 ms |
| max | 103.69 ms |

## 结论

1. **热命中 < 5 ms 的接口**（共 15 条）：games、games/730、recommend/similar/730、overview、tags、price、year、genre、positive-rate、top-games、metacritic、publishers、ai、reviews/games、predict/730，warm p50 在 1.96–4.46 ms。其中 `games` 列表与 `predict/730` 本轮新增结果缓存（按 db / 模型文件签名失效、返回深拷贝）：`games` 列表 cold 40.76 → warm p50 2.96 ms（p95 3.52），`predict/730` cold 2552.07 → warm p50 3.91 ms（p95 4.27），`reviews/games` 缓存后 warm p50 2.90 ms（p95 3.75，cold 81.60 ms 为首次全表聚合，优化前 cold≈warm 约 33 ms）。`diversify=true` 需额外做 MMR 重排，warm p50 6.49 ms。
2. **热请求在 5 ms 以上的接口**（共 4 条）：
   - `recommend/preference` warm p50 28.19 ms / p95 41.08 ms：偏好推荐对全库候选打分（快照缓存 + 内存过滤 + 两阶段打分）。**优化前后**：优化前 warm p50 85.65 / p95 110.58 ms；加入全库快照缓存后本轮 warm p50 28.19 / p95 41.08 ms（11:28 同代码测得 13.42 / 16.10 ms，绝对值随机器状态波动，见第 5 条）；cold 440.80 ms 为首次建快照（进程生命周期内只发生一次，56 组参数输出与优化前逐字节一致）
   - `health` warm p50 7.55 ms / p95 8.85 ms：每次请求检查 db / 模型文件存在性并 `SELECT COUNT(*) FROM reviews`（50000 行），不做结果缓存（健康检查需反映实时状态）
   - `reviews` warm p50 7.17 ms / p95 9.20 ms：读取单款游戏 500 条评论并聚合（`review_topics.json` / `vader_validation.json` 有 lru_cache，DB 查询无结果缓存）
   - `reviews/samples` warm p50 6.53 ms / p95 10.12 ms：从 500 条评论中筛选好评 / 差评样本（无结果缓存）
3. **cold 首次开销来源**（按 cold 从高到低前 8 条）：`predict/730` 2552.07 ms（首次加载两个 joblib 模型并推理）、`metacritic` 1271.31 ms（首次 `import pandas` 与统计计算）、`recommend/similar/730` 654.55 ms（首次构建标签 TF-IDF 矩阵）、`recommend/preference` 440.80 ms（首次构建全库快照）、`ai` 364.47 ms（首次模块导入 / 建缓存）、`tags` 161.93 ms（首次模块导入 / 建缓存）、`overview` 129.32 ms（首次模块导入 / 建缓存）、`reviews/games` 81.60 ms（首次全表聚合，之后命中缓存）；其余 11 条 cold ≤ 74.11 ms，为首次导入分析模块与查询。cold 只在进程启动后的第一次请求发生，之后命中缓存。
4. **并发表现与瓶颈**：8 并发下 100.00% 成功，QPS 125.8，p50 8.88 ms、p95 17.65 ms、max 103.69 ms（总耗时 2.544 s）。并发路由组合包含 `games` 列表与 `predict`，二者结果缓存命中后不再重复查询 / 推理；提示：当前是单 worker 单机测试，不能视为高并发生产级压测；FastAPI 同步端点在线程池中执行，受 Python GIL 限制，SQLite 每请求新建只读连接；若需更高并发，可考虑多 worker 或连接复用。
5. **波动说明**：同一台机器在同一天多次运行结果会明显波动（受后台进程、磁盘缓存、杀毒扫描等影响）：本轮之前同日 3 次运行 8 并发 QPS 分别为 68.5 / 68.9 / 125.8、p95 45.91 / 37.69 / 17.65 ms；单路由 warm p50 也有约 2 倍波动（如 `preference` 同日测得 13.42 / 25.11 / 28.19 ms，`health` 2.94 / 5.76 / 7.55 ms）。因此本文只把**同一次运行内**的 cold→warm 降幅与缓存命中前后对比作为稳定结论，跨运行的绝对值对比（如“比上次快/慢”）不作依据；正式引用请在同一环境重跑复现。

## 复现

在仓库根目录执行：

```bash
D:/anaconda3/python.exe scripts/bench_api.py
```

脚本约 15 秒完成，结果覆盖写入 `data/processed/api_bench.json` 并打印控制台表格。不同机器（CPU、磁盘、Python/依赖版本）以及同一机器的负载状态都会导致结果有差异，引用时请注明测试环境并以实际复现为准。
