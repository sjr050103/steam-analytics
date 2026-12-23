#!/usr/bin/env python3
"""采集指定 Steam 游戏的英文评论，按游戏分页保存原始 JSON。

用法：
    python scripts/collect_reviews.py --appids 730,570 --max-pages 3
    python scripts/collect_reviews.py --max-pages 5
"""
import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

API = "https://store.steampowered.com/appreviews/{appid}"

# 20–30 款评论量较大的游戏，可被 --appids 覆盖
DEFAULT_APPIDS = [
    730, 570, 440, 578080, 271590, 1091500, 1245620, 292030, 413150,
    105600, 294100, 427520, 252490, 236390, 238960, 218620, 359550,
    1174180, 1086940, 1145360, 367520, 588650, 322330, 739630, 945360,
    1203220, 1966720, 814380, 374320, 2358720,
]


def fetch_page(appid: int, cursor: str, retries: int = 3, timeout: int = 30) -> dict:
    params = {
        "json": 1,
        "filter": "recent",
        "language": "english",
        "num_per_page": 100,
        "purchase_type": "all",
        "cursor": cursor,
    }
    url = API.format(appid=appid)
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(url, params=params, timeout=timeout)
            if resp.status_code == 429:
                raise RuntimeError("HTTP 429 rate limited")
            resp.raise_for_status()
            data = resp.json()
            if data.get("success") != 1:
                raise ValueError(f"success={data.get('success')}")
            return data
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            print(f"[warn] app {appid} attempt {attempt}/{retries}: {exc}", file=sys.stderr)
            time.sleep(3 * attempt)
    raise RuntimeError(f"app {appid} failed: {last_err}")


def collect_app(appid: int, out_dir: Path, max_pages: int, sleep: float, force: bool) -> int:
    app_dir = out_dir / str(appid)
    app_dir.mkdir(parents=True, exist_ok=True)

    cursor = "*"
    total = 0
    for page in range(max_pages):
        path = app_dir / f"page_{page:03d}.json"
        if path.exists() and path.stat().st_size > 0 and not force:
            data = json.loads(path.read_text(encoding="utf-8"))
            print(f"[skip] app {appid} page {page}")
        else:
            data = fetch_page(appid, cursor)
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"[ok] app {appid} page {page}: {len(data.get('reviews') or [])} reviews")

        reviews = data.get("reviews") or []
        total += len(reviews)
        next_cursor = data.get("cursor")
        if not reviews or not next_cursor or next_cursor == cursor or next_cursor == "*":
            break
        cursor = next_cursor
        if page < max_pages - 1:
            time.sleep(sleep)

    manifest = {"appid": appid, "pages": max_pages, "reviews": total}
    (app_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return total


def main() -> None:
    parser = argparse.ArgumentParser(description="采集 Steam 英文评论")
    parser.add_argument("--appids", default=",".join(str(x) for x in DEFAULT_APPIDS))
    parser.add_argument("--max-pages", type=int, default=5, help="每款游戏最多页数，每页 100 条")
    parser.add_argument("--sleep", type=float, default=1.0, help="请求间隔秒数")
    parser.add_argument("--out", default="data/raw/reviews", help="原始 JSON 输出目录")
    parser.add_argument("--force", action="store_true", help="忽略缓存重新采集")
    args = parser.parse_args()

    appids = [int(x.strip()) for x in args.appids.split(",") if x.strip()]
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    grand_total = 0
    for appid in appids:
        try:
            count = collect_app(appid, out_dir, args.max_pages, args.sleep, args.force)
            grand_total += count
            print(f"[done] app {appid}: {count} reviews")
        except Exception as exc:  # noqa: BLE001
            print(f"[error] app {appid}: {exc}", file=sys.stderr)

    manifest = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "apps": len(appids),
        "reviews": grand_total,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"done: {len(appids)} apps, {grand_total} reviews")


if __name__ == "__main__":
    main()
