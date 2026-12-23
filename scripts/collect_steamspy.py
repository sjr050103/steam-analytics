#!/usr/bin/env python3
"""采集 SteamSpy 全量游戏列表，按页保存原始 JSON。

用法：
    python scripts/collect_steamspy.py --pages 1
    python scripts/collect_steamspy.py --pages 5 --sleep 1.5
"""
import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

API = "https://steamspy.com/api.php"


def fetch_page(page: int, retries: int = 3, timeout: int = 30) -> dict:
    params = {"request": "all", "page": page}
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(API, params=params, timeout=timeout)
            if resp.status_code == 403:
                print(
                    "[error] SteamSpy 返回 403（Cloudflare 拦截），"
                    "请改用：python scripts/collect_dataset.py",
                    file=sys.stderr,
                )
                raise SystemExit(2)
            resp.raise_for_status()
            data = resp.json()
            if not isinstance(data, dict):
                raise ValueError(f"unexpected response type: {type(data)}")
            return data
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            print(f"[warn] page {page} attempt {attempt}/{retries}: {exc}", file=sys.stderr)
            time.sleep(2 * attempt)
    raise RuntimeError(f"page {page} failed: {last_err}")


def main() -> None:
    parser = argparse.ArgumentParser(description="采集 SteamSpy 游戏列表")
    parser.add_argument("--pages", type=int, default=5, help="采集页数，每页约 1000 条")
    parser.add_argument("--start", type=int, default=0, help="起始页")
    parser.add_argument("--sleep", type=float, default=1.5, help="每页间隔秒数")
    parser.add_argument("--out", default="data/raw/steamspy", help="原始 JSON 输出目录")
    parser.add_argument("--force", action="store_true", help="忽略缓存重新采集")
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    total = 0
    pages_done = 0
    for page in range(args.start, args.start + args.pages):
        path = out_dir / f"page_{page:03d}.json"
        if path.exists() and path.stat().st_size > 0 and not args.force:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                count = len(data)
                print(f"[skip] page {page}: {count} games (cached)")
                total += count
                pages_done += 1
                continue
            except Exception:  # noqa: BLE001
                print(f"[warn] page {page} cache unreadable, refetch")

        data = fetch_page(page)
        if not data:
            print(f"[stop] page {page} is empty")
            break
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        count = len(data)
        total += count
        pages_done += 1
        print(f"[ok] page {page}: {count} games -> {path}")

        if page < args.start + args.pages - 1:
            time.sleep(args.sleep)

    manifest = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "pages": pages_done,
        "total_games": total,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"done: {pages_done} pages, {total} games")


if __name__ == "__main__":
    main()
