"""端到端测试：真实起 uvicorn 进程，用 HTTP 走完 17 条路由 + 错误包 + 并发。

与 tests/test_api.py（TestClient 进程内）互补：这里验证真实网络层、真实启动入口、
uvicorn 下的异常处理与并发读取。只读 data/steam.db，不写库。

运行（仓库根）：
    D:/anaconda3/python.exe -m pytest tests/e2e -q
"""
from __future__ import annotations

import concurrent.futures
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def base_url():
    port = _free_port()
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "src.api.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=str(ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 30
    ready = False
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        try:
            r = httpx.get(url + "/api/health", timeout=1.0)
            if r.status_code == 200:
                ready = True
                break
        except httpx.HTTPError:
            time.sleep(0.3)
    if not ready:
        proc.terminate()
        proc.wait(timeout=10)
        pytest.fail("uvicorn 未在 30s 内就绪")
    try:
        yield url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def _data(resp: httpx.Response, status: int = 200):
    assert resp.status_code == status, (resp.status_code, resp.text[:300])
    body = resp.json()
    assert body["code"] == (0 if status == 200 else status), body
    assert "message" in body and "data" in body
    return body["data"]


def test_e2e_health(base_url):
    with httpx.Client(base_url=base_url, timeout=15) as c:
        data = _data(c.get("/api/health"))
    assert data["status"] == "up"
    assert data["db_exists"] is True
    assert data["model_exists"] is True
    assert data["reviews"] == 50000


def test_e2e_all_get_routes(base_url):
    paths = [
        "/api/games?page=1&page_size=5",
        "/api/games/730",
        "/api/recommend/similar/730?top=3",
        "/api/analytics/overview",
        "/api/analytics/tags?top=5",
        "/api/analytics/price",
        "/api/analytics/year",
        "/api/analytics/genre?top=5",
        "/api/analytics/positive-rate",
        "/api/analytics/top-games?top=3&by=reviews",
        "/api/analytics/metacritic",
        "/api/analytics/publishers",
        "/api/analytics/reviews?appid=105600",
        "/api/analytics/reviews/samples?appid=105600&n=2",
        "/api/analytics/reviews/games?limit=5",
        "/api/analytics/ai",
        "/api/predict/730",
    ]
    with httpx.Client(base_url=base_url, timeout=30) as c:
        for p in paths:
            _data(c.get(p))
        pref = c.post(
            "/api/recommend/preference",
            json={"tags": ["Action"], "price_max": 20, "top": 3},
        )
        assert _data(pref)["items"]


def test_e2e_error_envelopes(base_url):
    with httpx.Client(base_url=base_url, timeout=15) as c:
        for resp, status in [
            (c.get("/api/nope"), 404),
            (c.put("/api/health"), 405),
            (c.get("/api/games/99999999"), 404),
            (c.get("/api/games/abc"), 422),
            (c.get("/api/games?min_score=2"), 422),
            (c.get("/api/games?sort=bad"), 422),
            (c.get("/api/predict/99999999"), 404),
            (c.get("/api/analytics/reviews?appid=99999999"), 404),
        ]:
            _data(resp, status)
        bad = c.post("/api/recommend/preference", json={"price_min": 10, "price_max": 5})
        _data(bad, 422)


def test_e2e_concurrent_reads(base_url):
    paths = [
        "/api/analytics/overview",
        "/api/analytics/tags",
        "/api/analytics/metacritic",
        "/api/analytics/publishers",
        "/api/analytics/reviews?appid=105600",
        "/api/recommend/similar/730",
        "/api/predict/730",
        "/api/games?page=2&page_size=10",
    ]
    urls = paths * 4

    def _hit(path: str) -> int:
        with httpx.Client(base_url=base_url, timeout=30) as c:
            r = c.get(path)
            assert r.status_code == 200, (path, r.status_code, r.text[:200])
            return r.json()["code"]

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(_hit, urls))
    assert codes == [0] * len(urls)
