#!/usr/bin/env python3
"""从 FronkonGames 官方公开数据集取 5,000 款游戏（SteamSpy 被 Cloudflare 拦截时的主数据源）。

数据源：FronkonGames/steam-games-dataset（官方维护，MIT，持续更新），经 hf-mirror 下载。
  - 首选 games.csv（约 542 MB，2026-12-20 快照，约 15.6 万款，含 Tags）；
  - 同仓库的 parquet（183 MB）是较早导出且 Tags 为空，仅作备用。
按评论数（positive+negative）取前 N 款，转成与 SteamSpy 兼容的 page_*.json，
后续 etl.py / validate.py 无需改动。

用法：
    python scripts/collect_dataset.py --limit 5000
    python scripts/collect_dataset.py --input data/raw/steam_dataset/games.csv
"""
import argparse
import ast
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE_URL = "https://hf-mirror.com/datasets/FronkonGames/steam-games-dataset/resolve/main/"
URL_CSV = BASE_URL + "games.csv"
URL_PARQUET = BASE_URL + "data/train-00000-of-00001.parquet"
# 数据集最近更新时间（来自 Hugging Face 仓库元数据，写入 manifest 便于溯源）
DATASET_UPDATED = "2026-12-20T06:16:25Z"

# 需要的字段（统一用小写下划线命名，兼容官方新版 "AppID/Release date" 与旧版 "appID/release_date"）
WANT = [
    "appid",
    "name",
    "release_date",
    "estimated_owners",
    "peak_ccu",
    "price",
    "initial_price",
    "discount_percent",
    "positive",
    "negative",
    "average_playtime_forever",
    "median_playtime_forever",
    "developers",
    "publishers",
    "genres",
    "tags",
    # v2 扩展字段：Metacritic 评分（市场分析）、成就/平台/类别/语言/年龄（发售前模型特征）
    "metacritic_score",
    "achievements",
    "windows",
    "mac",
    "linux",
    "categories",
    "supported_languages",
    "required_age",
    # v3 扩展字段：详情页简介/官网/DLC 数 + AI 披露分析
    "about_the_game",
    "website",
    "dlc_count",
    "uses_ai",
    "ai_disclosure",
]


def norm(name: str) -> str:
    """'Release date' / 'release_date' -> 'release_date'"""
    return re.sub(r"[^a-z0-9]+", "_", str(name).strip().lower()).strip("_")


def resolve_columns(columns):
    """把数据集里的列名映射到 WANT 里的统一名字。返回 {统一名: 原始列名}。"""
    lookup = {}
    for col in columns:
        lookup.setdefault(norm(col), col)
    return {key: lookup[key] for key in WANT if key in lookup}


def download(url: str, dest: Path, force: bool = False) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0 and not force:
        print(f"[skip] 已存在 {dest} ({dest.stat().st_size / 1024 / 1024:.1f} MB)")
        return dest

    import requests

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
    """官方 CSV 的 Tags 是逗号分隔字符串；parquet 里可能是列表/字典。"""
    if value is None:
        return {}
    if isinstance(value, dict):
        return {str(k): int(v) if str(v).isdigit() else 1 for k, v in value.items()}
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


def to_bool(value, default=0):
    """CSV 里 Windows/Mac/Linux 是 True/False 或 'True'/'False'，统一成 1/0。"""
    if value is None:
        return default
    if isinstance(value, bool):
        return 1 if value else 0
    text = str(value).strip().lower()
    if text in ("true", "1", "yes", "y"):
        return 1
    if text in ("false", "0", "no", "n", ""):
        return 0
    return default


def count_languages(value) -> int:
    """'Supported languages' 是字符串化的列表，如 \"['English', 'French']\"；空为 '[]'。"""
    if value is None:
        return 0
    if isinstance(value, (list, tuple, set)):
        return len(value)
    text = str(value).strip()
    if not text or text == "[]":
        return 0
    try:
        parsed = ast.literal_eval(text)
        if isinstance(parsed, (list, tuple, set)):
            return len(parsed)
    except (ValueError, SyntaxError):
        pass
    return len([x for x in text.split(",") if x.strip()])


def cell(row, key, default=None):
    if key not in row.index:
        return default
    value = row[key]
    try:
        import pandas as pd

        if pd.isna(value):
            return default
    except Exception:  # noqa: BLE001
        pass
    return value


def load_frame(path: Path, pd):
    """按后缀读取 csv / parquet，只读需要的列并统一列名。"""
    if path.suffix.lower() == ".csv":
        header = list(pd.read_csv(path, nrows=0).columns)
        mapping = resolve_columns(header)
        df = pd.read_csv(path, usecols=list(mapping.values()), low_memory=False)
    else:
        import pyarrow.parquet as pq

        header = pq.ParquetFile(path).schema_arrow.names
        mapping = resolve_columns(header)
        df = pd.read_parquet(path, columns=list(mapping.values()))
    missing = [key for key in WANT if key not in mapping]
    if missing:
        print(f"[warn] 数据集缺少字段（按空值处理）：{missing}", file=sys.stderr)
    if "appid" not in mapping or "name" not in mapping:
        print("[error] 数据集里找不到 AppID/Name 列，列名映射失败", file=sys.stderr)
        raise SystemExit(1)
    return df.rename(columns={src: key for key, src in mapping.items()})


def main() -> None:
    parser = argparse.ArgumentParser(description="从公开 Steam 数据集生成 5k 游戏样本")
    parser.add_argument("--limit", type=int, default=5000)
    parser.add_argument("--input", default=str(ROOT / "data/raw/steam_dataset/games.csv"))
    parser.add_argument("--out", default=str(ROOT / "data/raw/steamspy"))
    parser.add_argument("--force", action="store_true", help="重新下载")
    args = parser.parse_args()

    try:
        import pandas as pd
    except ImportError:
        print("[error] 缺少 pandas/pyarrow，请先执行：pip install -r requirements.txt", file=sys.stderr)
        raise SystemExit(1)

    path = Path(args.input)
    url = URL_CSV if path.suffix.lower() == ".csv" else URL_PARQUET
    path = download(url, path, args.force)

    df = load_frame(path, pd)
    df["reviews_total"] = df["positive"].fillna(0).astype(int) + df["negative"].fillna(0).astype(int)
    total_games = len(df)
    df = df.sort_values("reviews_total", ascending=False).head(args.limit)
    print(f"[info] 数据集共 {total_games} 款游戏，取评论数前 {len(df)} 款")

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    page_size = 1000
    for page, start in enumerate(range(0, len(df), page_size)):
        batch = {}
        for _, row in df.iloc[start : start + page_size].iterrows():
            appid = to_int(cell(row, "appid"), 0)
            if not appid:
                continue
            price_usd = to_float(cell(row, "price"))
            initial_usd = cell(row, "initial_price")
            initial_usd = to_float(initial_usd) if initial_usd is not None else price_usd
            batch[str(appid)] = {
                "appid": appid,
                "name": str(cell(row, "name") or ""),
                "developer": join_list(cell(row, "developers")),
                "publisher": join_list(cell(row, "publishers")),
                "positive": to_int(cell(row, "positive")),
                "negative": to_int(cell(row, "negative")),
                "owners": str(cell(row, "estimated_owners") or ""),
                "price": int(round(price_usd * 100)),
                "initialprice": int(round(initial_usd * 100)),
                "discount": to_int(cell(row, "discount_percent")),
                "average_forever": to_int(cell(row, "average_playtime_forever")),
                "median_forever": to_int(cell(row, "median_playtime_forever")),
                "ccu": to_int(cell(row, "peak_ccu")),
                "genre": join_list(cell(row, "genres")),
                "tags": to_tags(cell(row, "tags")),
                "release_year": parse_year(cell(row, "release_date")),
                # v2 扩展字段
                "metacritic": to_int(cell(row, "metacritic_score")),
                "achievements": to_int(cell(row, "achievements")),
                "windows": to_bool(cell(row, "windows")),
                "mac": to_bool(cell(row, "mac")),
                "linux": to_bool(cell(row, "linux")),
                "categories": join_list(cell(row, "categories")),
                "languages_count": count_languages(cell(row, "supported_languages")),
                "required_age": to_int(cell(row, "required_age")),
                # v3 扩展字段
                "about_the_game": str(cell(row, "about_the_game") or "").strip(),
                "website": str(cell(row, "website") or "").strip(),
                "dlc_count": to_int(cell(row, "dlc_count")),
                "uses_ai": to_bool(cell(row, "uses_ai")),
                "ai_disclosure": str(cell(row, "ai_disclosure") or "").strip(),
            }
        path_out = out_dir / f"page_{page:03d}.json"
        path_out.write_text(json.dumps(batch, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[ok] page {page}: {len(batch)} games -> {path_out}")

    manifest = {
        "source": "FronkonGames/steam-games-dataset（官方维护，MIT）",
        "url": url,
        "dataset_updated_at": DATASET_UPDATED,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "total_games_in_dataset": total_games,
        "total_games_sampled": len(df),
        "sampling": f"按 positive+negative 降序取前 {len(df)} 款",
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"done: {len(df)} games")


if __name__ == "__main__":
    main()
