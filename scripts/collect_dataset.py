#!/usr/bin/env python3
"""SteamSpy 被 Cloudflare 拦截时的兜底采集：从公开 Steam 数据集取 5,000 款游戏。

数据源：FronkonGames / biga666 steam-games-dataset（CC-BY-4.0），经 hf-mirror 下载。
下载 192MB parquet 后，按评论数取前 N 款，转成与 SteamSpy 兼容的 page_*.json。

用法：
    python scripts/collect_dataset.py --limit 5000
    python scripts/collect_dataset.py --parquet data/raw/steam_dataset/train.parquet
"""
import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
URL = (
    "https://hf-mirror.com/datasets/biga666/steam-games-dataset/"
    "resolve/main/data/train-00000-of-00001.parquet"
)
COLUMNS = [
    "appID",
    "name",
    "release_date",
    "estimated_owners",
    "peak_ccu",
    "price",
    "positive",
    "negative",
    "average_playtime_forever",
    "median_playtime_forever",
    "developers",
    "publishers",
    "genres",
    "tags",
]


def download(url: str, dest: Path, force: bool = False) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0 and not force:
        print(f"[skip] 已存在 {dest} ({dest.stat().st_size / 1024 / 1024:.1f} MB)")
        return dest

    print(f"[download] {url}")
    start = time.time()
    with requests.get(url, stream=True, timeout=60) as resp:
        resp.raise_for_status()
        total = int(resp.headers.get("content-length") or 0)
        done = 0
        with dest.open("wb") as f:
            for chunk in resp.iter_content(chunk_size=1024 * 256):
                if not chunk:
                    continue
                f.write(chunk)
                done += len(chunk)
                if done % (10 * 1024 * 1024) < len(chunk):
                    speed = done / 1024 / 1024 / max(time.time() - start, 0.1)
                    print(
                        f"[progress] {done / 1024 / 1024:.1f}"
                        f"/{total / 1024 / 1024:.1f} MB ({speed:.2f} MB/s)"
                    )
    print(f"[ok] 下载完成 {dest} ({dest.stat().st_size / 1024 / 1024:.1f} MB)")
    return dest


def join_list(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return ", ".join(str(x) for x in value if x is not None and str(x).strip())
    except TypeError:
        return str(value)


def to_tags(value) -> dict:
    if value is None:
        return {}
    if isinstance(value, str):
        items = [x.strip() for x in value.split(",") if x.strip()]
    else:
        try:
            items = [str(x) for x in value if x is not None and str(x).strip()]
        except TypeError:
            return {}
    return {tag: 1 for tag in items}


def parse_year(value):
    years = re.findall(r"(?:19|20)\d{2}", str(value or ""))
    return int(years[-1]) if years else None


def to_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def to_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def main() -> None:
    parser = argparse.ArgumentParser(description="从公开 Steam 数据集生成 5k 游戏样本")
    parser.add_argument("--limit", type=int, default=5000)
    parser.add_argument("--parquet", default=str(ROOT / "data/raw/steam_dataset/train.parquet"))
    parser.add_argument("--out", default=str(ROOT / "data/raw/steamspy"))
    parser.add_argument("--force", action="store_true", help="重新下载")
    args = parser.parse_args()

    try:
        import pandas as pd
    except ImportError:
        print("[error] 缺少 pandas/pyarrow，请先执行：pip install -r requirements.txt", file=sys.stderr)
        raise SystemExit(1)

    parquet = download(URL, Path(args.parquet), args.force)
    df = pd.read_parquet(parquet, columns=COLUMNS)
    df["reviews_total"] = df["positive"].fillna(0).astype(int) + df["negative"].fillna(0).astype(int)
    df = df.sort_values("reviews_total", ascending=False).head(args.limit)
    print(f"[info] 取评论数前 {len(df)} 款游戏")

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    page_size = 1000
    for page, start in enumerate(range(0, len(df), page_size)):
        batch = {}
        for _, row in df.iloc[start : start + page_size].iterrows():
            appid = to_int(row["appID"], 0)
            if not appid:
                continue
            price_usd = to_float(row["price"])
            batch[str(appid)] = {
                "appid": appid,
                "name": str(row["name"] or ""),
                "developer": join_list(row["developers"]),
                "publisher": join_list(row["publishers"]),
                "positive": to_int(row["positive"]),
                "negative": to_int(row["negative"]),
                "owners": str(row["estimated_owners"] or ""),
                "price": int(round(price_usd * 100)),
                "initialprice": int(round(price_usd * 100)),
                "discount": 0,
                "average_forever": to_int(row["average_playtime_forever"]),
                "median_forever": to_int(row["median_playtime_forever"]),
                "ccu": to_int(row["peak_ccu"]),
                "genre": join_list(row["genres"]),
                "tags": to_tags(row["tags"]),
                "release_year": parse_year(row["release_date"]),
            }
        path = out_dir / f"page_{page:03d}.json"
        path.write_text(json.dumps(batch, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[ok] page {page}: {len(batch)} games -> {path}")

    manifest = {
        "source": "biga666/steam-games-dataset (FronkonGames, CC-BY-4.0)",
        "url": URL,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "total_games": len(df),
        "sampling": f"按 positive+negative 降序取前 {len(df)} 款",
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"done: {len(df)} games")


if __name__ == "__main__":
    main()
