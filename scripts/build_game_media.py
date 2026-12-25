# -*- coding: utf-8 -*-
"""从原始快照生成游戏图片索引 data/game_media.json（不落库、不改 steam.db）。

用法（仓库根 steam-analytics/ 下）：
    D:/anaconda3/python.exe scripts/build_game_media.py
    D:/anaconda3/python.exe scripts/build_game_media.py --max-shots 5

数据源：data/raw/steam_dataset/games.csv 的 `Header image` / `Screenshots` 两列（Steam CDN URL）。
只收录 data/steam.db 的 games 表中实际存在的 appid；每款最多保留 `--max-shots` 张截图。
输出结构：{"<appid>": {"header_image": "<url>" | null, "screenshots": ["<url>", ...]}}
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RAW = ROOT / "data" / "raw" / "steam_dataset" / "games.csv"
DEFAULT_DB = ROOT / "data" / "steam.db"
DEFAULT_OUT = ROOT / "data" / "game_media.json"


def _clean_url(value) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    if not s or s.lower() == "nan":
        return None
    if not s.startswith(("http://", "https://")):
        return None
    return s


def _parse_screenshots(value, max_shots: int) -> list[str]:
    if max_shots <= 0:
        return []
    if value is None:
        return []
    s = str(value).strip()
    if not s or s.lower() == "nan":
        return []
    out: list[str] = []
    for part in s.split(","):
        url = _clean_url(part)
        if url and url not in out:
            out.append(url)
        if len(out) >= max_shots:
            break
    return out


def build_game_media(raw_path: Path, db_path: Path, out_path: Path, max_shots: int = 3) -> dict:
    if not raw_path.exists():
        raise FileNotFoundError(f"原始数据不存在：{raw_path}")
    if not db_path.exists():
        raise FileNotFoundError(f"数据库不存在：{db_path}")

    con = sqlite3.connect(str(db_path))
    try:
        appids = [r[0] for r in con.execute("SELECT appid FROM games ORDER BY appid")]
    finally:
        con.close()

    df = pd.read_csv(raw_path, usecols=["AppID", "Header image", "Screenshots"], low_memory=False)
    df = df.drop_duplicates(subset=["AppID"], keep="first").set_index("AppID")

    media: dict[str, dict] = {}
    missing_header: list[int] = []
    for appid in appids:
        if appid in df.index:
            row = df.loc[appid]
            header = _clean_url(row["Header image"])
            shots = _parse_screenshots(row["Screenshots"], max_shots)
        else:
            header, shots = None, []
        if header is None:
            missing_header.append(int(appid))
        media[str(appid)] = {"header_image": header, "screenshots": shots}

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    tmp.write_text(json.dumps(media, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(out_path)

    with_header = sum(1 for v in media.values() if v["header_image"])
    with_shots = sum(1 for v in media.values() if v["screenshots"])
    shot_total = sum(len(v["screenshots"]) for v in media.values())
    print(f"games={len(media)} with_header={with_header} with_screenshots={with_shots} "
          f"shot_urls={shot_total} (max_shots={max_shots})")
    if missing_header:
        print("missing_header_appid=" + ",".join(map(str, missing_header)))
    print(f"size={out_path.stat().st_size} bytes -> {out_path}")
    return media


def main() -> None:
    ap = argparse.ArgumentParser(description="生成 data/game_media.json（游戏封面/截图索引）")
    ap.add_argument("--raw", default=str(DEFAULT_RAW), help="原始 games.csv 路径")
    ap.add_argument("--db", default=str(DEFAULT_DB), help="steam.db 路径（决定收录哪些 appid）")
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="输出 json 路径")
    ap.add_argument("--max-shots", type=int, default=3, help="每款最多保留的截图张数（默认 3）")
    args = ap.parse_args()
    try:
        build_game_media(Path(args.raw), Path(args.db), Path(args.out), max_shots=max(0, args.max_shots))
    except (FileNotFoundError, OSError) as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    main()
