#!/usr/bin/env python3
"""按 appid 调 SteamSpy appdetails 获取 tags/genre，保存到 details/{appid}.json。

用法：
    python scripts/collect_tags.py --limit 10 --sleep 1
    python scripts/collect_tags.py --appids 730,570
"""
import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
API = "https://steamspy.com/api.php"


def fetch_details(appid: int, retries: int = 3, timeout: int = 30) -> dict:
    params = {"request": "appdetails", "appid": appid}
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(API, params=params, timeout=timeout)
            if resp.status_code == 403:
                print(
                    "[error] SteamSpy 返回 403（Cloudflare 拦截）；"
                    "请确认本机能访问 SteamSpy，或改用 B 方案",
                    file=sys.stderr,
                )
                raise SystemExit(2)
            if resp.status_code == 429:
                raise RuntimeError("HTTP 429 rate limited")
            resp.raise_for_status()
            data = resp.json()
            if not isinstance(data, dict) or "appid" not in data:
                raise ValueError("unexpected response")
            return data
        except SystemExit:
            raise
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            print(f"[warn] app {appid} attempt {attempt}/{retries}: {exc}", file=sys.stderr)
            time.sleep(3 * attempt)
    raise RuntimeError(f"app {appid} failed: {last_err}")


def load_appids(raw_dir: Path):
    appids = []
    seen = set()
    for path in sorted(raw_dir.glob("page_*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for key, item in data.items():
            if not isinstance(item, dict):
                continue
            appid = int(item.get("appid", key))
            if appid not in seen:
                seen.add(appid)
                appids.append(appid)
    return appids


def main() -> None:
    parser = argparse.ArgumentParser(description="采集 SteamSpy appdetails 标签")
    parser.add_argument("--raw", default=str(ROOT / "data/raw/steamspy"))
    parser.add_argument("--out", default=str(ROOT / "data/raw/steamspy/details"))
    parser.add_argument("--limit", type=int, default=0, help="只取前 N 款，0 表示全部")
    parser.add_argument("--appids", default="", help="逗号分隔，指定则忽略 page 文件")
    parser.add_argument("--sleep", type=float, default=1.0, help="请求间隔秒数")
    parser.add_argument("--force", action="store_true", help="忽略缓存重新采集")
    args = parser.parse_args()

    if args.appids:
        appids = [int(x.strip()) for x in args.appids.split(",") if x.strip()]
    else:
        appids = load_appids(Path(args.raw))
    if args.limit:
        appids = appids[: args.limit]
    if not appids:
        print("[error] 没有 appid，请先运行 collect_steamspy.py 或传 --appids", file=sys.stderr)
        raise SystemExit(1)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    done = skipped = failed = 0
    for index, appid in enumerate(appids, 1):
        path = out_dir / f"{appid}.json"
        if path.exists() and path.stat().st_size > 0 and not args.force:
            skipped += 1
            continue
        try:
            data = fetch_details(appid)
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            done += 1
            if index % 50 == 0 or index == len(appids):
                print(f"[{index}/{len(appids)}] app {appid}: tags={len(data.get('tags') or {})}")
        except SystemExit:
            raise
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"[error] app {appid}: {exc}", file=sys.stderr)
        if index < len(appids):
            time.sleep(args.sleep)

    manifest = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "requested": len(appids),
        "done": done,
        "skipped": skipped,
        "failed": failed,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"done: requested={len(appids)}, new={done}, skipped={skipped}, failed={failed}")


if __name__ == "__main__":
    main()
