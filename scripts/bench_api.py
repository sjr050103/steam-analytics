#!/usr/bin/env python3
"""接口级性能基准：真实启动单 worker uvicorn，测 19 条路由的 cold/warm 延迟与并发表现。

用法（仓库根目录）：
    D:/anaconda3/python.exe scripts/bench_api.py

说明：
- 自动选空闲端口起真实 uvicorn 子进程，轮询 /api/health 就绪（30s 超时）；
- 每条路由：第 1 次请求记为 cold（含首次模块加载/缓存填充），预热 2 次后测 20 次记 warm；
- 并发：8 线程各自持 httpx.Client，对 8 条代表路由轮转，每条 5 轮，共 320 请求；
- 结果写入 data/processed/api_bench.json，并在控制台打印表格。
- 只读 data/steam.db，不写库、不改任何业务代码。
"""
from __future__ import annotations

import concurrent.futures
import json
import math
import platform
import socket
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "data" / "processed" / "api_bench.json"

WARMUP = 2
WARM_N = 20
CONC_WORKERS = 8
CONC_ROUNDS = 5  # 每个 worker 对 8 条路由各发 CONC_ROUNDS 次 -> 8*8*5 = 320 请求

# (method, path, query, json_body) —— 19 条路由各一条代表请求
ROUTES: list[tuple[str, str, dict | None, dict | None]] = [
    ("GET", "/api/health", None, None),
    ("GET", "/api/games", {"page": 1, "page_size": 20}, None),
    ("GET", "/api/games/730", None, None),
    ("GET", "/api/recommend/similar/730", {"top": 10}, None),
    (
        "POST",
        "/api/recommend/preference",
        None,
        {"tags": ["Action", "Indie"], "price_max": 20, "top": 10},
    ),
    ("GET", "/api/analytics/overview", None, None),
    ("GET", "/api/analytics/tags", {"top": 20}, None),
    ("GET", "/api/analytics/price", None, None),
    ("GET", "/api/analytics/year", None, None),
    ("GET", "/api/analytics/genre", {"top": 10}, None),
    ("GET", "/api/analytics/positive-rate", None, None),
    ("GET", "/api/analytics/top-games", {"top": 10}, None),
    ("GET", "/api/analytics/metacritic", None, None),
    ("GET", "/api/analytics/publishers", None, None),
    ("GET", "/api/analytics/ai", None, None),
    ("GET", "/api/analytics/reviews", {"appid": 105600}, None),
    ("GET", "/api/analytics/reviews/games", {"limit": 20}, None),
    ("GET", "/api/analytics/reviews/samples", {"appid": 105600, "n": 3}, None),
    ("GET", "/api/predict/730", None, None),
]

# 补充测量：diversify=true 变体（属于同一路由，不计入 19 条）
EXTRA_ROUTES: list[tuple[str, str, dict | None, dict | None]] = [
    ("GET", "/api/recommend/similar/730", {"top": 10, "diversify": True}, None),
]

CONC_ROUTES: list[tuple[str, str, dict | None, dict | None]] = [
    ("GET", "/api/analytics/overview", None, None),
    ("GET", "/api/analytics/tags", {"top": 20}, None),
    ("GET", "/api/analytics/metacritic", None, None),
    ("GET", "/api/analytics/publishers", None, None),
    ("GET", "/api/analytics/reviews", {"appid": 105600}, None),
    ("GET", "/api/recommend/similar/730", {"top": 10}, None),
    ("GET", "/api/predict/730", None, None),
    ("GET", "/api/games", {"page": 2, "page_size": 20}, None),
]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _percentile(values: list[float], p: float) -> float:
    """最近秩百分位（nearest-rank）：第 ceil(p/100*n) 个最小值。"""
    s = sorted(values)
    k = max(0, math.ceil(p / 100.0 * len(s)) - 1)
    return s[k]


def _stats_ms(values_ms: list[float]) -> dict:
    return {
        "n": len(values_ms),
        "mean_ms": round(statistics.fmean(values_ms), 2),
        "p50_ms": round(_percentile(values_ms, 50), 2),
        "p95_ms": round(_percentile(values_ms, 95), 2),
        "max_ms": round(max(values_ms), 2),
    }


def _request(
    client: httpx.Client,
    method: str,
    path: str,
    query: dict | None,
    body: dict | None,
) -> tuple[float, int, dict]:
    """发一次请求，返回 (耗时ms, http状态码, json体)。"""
    t0 = time.perf_counter()
    if method == "POST":
        resp = client.post(path, params=query, json=body)
    else:
        resp = client.request(method, path, params=query)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    try:
        payload = resp.json()
    except Exception:  # noqa: BLE001
        payload = {}
    return elapsed_ms, resp.status_code, payload


def _bench_one(
    client: httpx.Client,
    method: str,
    path: str,
    query: dict | None,
    body: dict | None,
) -> dict:
    cold_ms, status, payload = _request(client, method, path, query, body)
    ok = status == 200 and isinstance(payload, dict) and payload.get("code") == 0
    for _ in range(WARMUP):
        _, st, pl = _request(client, method, path, query, body)
        ok = ok and st == 200 and isinstance(pl, dict) and pl.get("code") == 0
    warm_ms: list[float] = []
    for _ in range(WARM_N):
        ms, st, pl = _request(client, method, path, query, body)
        ok = ok and st == 200 and isinstance(pl, dict) and pl.get("code") == 0
        warm_ms.append(ms)
    return {
        "method": method,
        "path": path,
        "query": query,
        "body": body,
        "status": status,
        "ok": ok,
        "cold_ms": round(cold_ms, 2),
        "warm": _stats_ms(warm_ms),
    }


def _concurrency(client_factory, base_url: str) -> dict:
    """8 线程各自独立 Client，同步起跑，对 8 条路由轮转各 5 次。"""
    barrier = threading.Barrier(CONC_WORKERS)
    latencies: list[float] = []
    ok_count = 0
    total = CONC_WORKERS * len(CONC_ROUTES) * CONC_ROUNDS

    def worker() -> tuple[list[float], int]:
        local_lat: list[float] = []
        local_ok = 0
        with httpx.Client(
            base_url=base_url,
            timeout=30,
            limits=httpx.Limits(max_connections=4, max_keepalive_connections=2),
        ) as c:
            barrier.wait()
            for _ in range(CONC_ROUNDS):
                for method, path, query, body in CONC_ROUTES:
                    ms, st, pl = _request(c, method, path, query, body)
                    local_lat.append(ms)
                    if st == 200 and isinstance(pl, dict) and pl.get("code") == 0:
                        local_ok += 1
        return local_lat, local_ok

    t0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=CONC_WORKERS) as pool:
        futs = [pool.submit(worker) for _ in range(CONC_WORKERS)]
        for fut in concurrent.futures.as_completed(futs):
            lat, ok_n = fut.result()
            latencies.extend(lat)
            ok_count += ok_n
    elapsed_s = time.perf_counter() - t0
    stats = _stats_ms(latencies)
    return {
        "workers": CONC_WORKERS,
        "routes": len(CONC_ROUTES),
        "rounds_per_worker": CONC_ROUNDS,
        "total_requests": len(latencies),
        "elapsed_s": round(elapsed_s, 3),
        "qps": round(len(latencies) / elapsed_s, 1) if elapsed_s > 0 else None,
        "success": ok_count,
        "success_rate": round(ok_count / len(latencies), 4) if latencies else 0.0,
        "latency": stats,
        "client": "httpx sync, 每线程独立 Client",
    }


def main() -> int:
    import uvicorn

    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "src.api.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--workers",
        "1",
        "--log-level",
        "warning",
    ]
    proc = subprocess.Popen(
        cmd,
        cwd=str(ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.time() + 30
        ready = False
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            try:
                r = httpx.get(base_url + "/api/health", timeout=1.0)
                if r.status_code == 200:
                    ready = True
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.3)
        if not ready:
            print("错误：uvicorn 未在 30s 内就绪", file=sys.stderr)
            return 1

        print(f"uvicorn 就绪: {base_url} (workers=1, pid={proc.pid})")
        print(f"测速中：19 条路由 x (1 cold + {WARMUP} warmup + {WARM_N} warm) ...")

        route_results: list[dict] = []
        with httpx.Client(base_url=base_url, timeout=30) as client:
            for method, path, query, body in ROUTES:
                res = _bench_one(client, method, path, query, body)
                route_results.append(res)
            extra_results = [
                _bench_one(client, m, p, q, b) for m, p, q, b in EXTRA_ROUTES
            ]

        print("并发测试中：8 线程 x 8 路由 x 5 轮 = 320 请求 ...")
        conc = _concurrency(None, base_url)

        all_ok = all(r["ok"] for r in route_results)
        generated_at = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        result = {
            "meta": {
                "python": sys.version.split()[0],
                "platform": platform.platform(),
                "uvicorn_version": uvicorn.__version__,
                "workers": 1,
                "host": "127.0.0.1",
                "client": f"httpx {httpx.__version__} sync",
                "warmup_per_route": WARMUP,
                "warm_repeats": WARM_N,
                "generated_at": generated_at,
            },
            "routes": route_results,
            "extra_routes": extra_results,
            "concurrency": conc,
            "summary": {
                "routes_count": len(route_results),
                "all_ok": all_ok,
                "extra_all_ok": all(r["ok"] for r in extra_results),
            },
        }
        OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        OUT_PATH.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        # 控制台表格
        print()
        header = f"{'method':6s} {'path':58s} {'cold_ms':>9s} {'p50_ms':>8s} {'p95_ms':>8s} {'status':>7s}"
        print(header)
        print("-" * len(header))
        for r in route_results + extra_results:
            label = r["path"]
            if r["query"]:
                qs = "&".join(
                    f"{k}={str(v).lower() if isinstance(v, bool) else v}"
                    for k, v in r["query"].items()
                )
                label += "?" + qs
            tag = "" if r in route_results else " [extra]"
            print(
                f"{r['method']:6s} {(label + tag):58s} {r['cold_ms']:9.2f} "
                f"{r['warm']['p50_ms']:8.2f} {r['warm']['p95_ms']:8.2f} "
                f"{'OK' if r['ok'] else 'FAIL':>7s}"
            )
        c = conc
        print()
        print(
            f"并发: {c['workers']} 线程, {c['total_requests']} 请求, "
            f"{c['elapsed_s']:.3f}s, QPS={c['qps']}, 成功率={c['success_rate']*100:.2f}%, "
            f"p50={c['latency']['p50_ms']}ms, p95={c['latency']['p95_ms']}ms"
        )
        print(f"结果已写入: {OUT_PATH}")
        print(f"summary: routes_count={len(route_results)}, all_ok={all_ok}")
        return 0 if (all_ok and c["success_rate"] == 1.0) else 2
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
