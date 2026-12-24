#!/usr/bin/env python3
"""v3 市场洞察：AI 使用披露、DLC 数量结构、详情字段覆盖度。

数据来源：data/steam.db 的 games 表 v3 新增列（uses_ai / ai_disclosure / dlc_count /
about_the_game / website），由 scripts/collect_dataset.py 从 games.csv 采集、scripts/etl.py 入库。

用法（仓库根目录）：
    python scripts/analyze_market_v3.py
产出：
    data/processed/market_v3.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.analysis import market  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="生成 v3 市场洞察 JSON")
    parser.add_argument("--db", default=str(ROOT / "data" / "steam.db"))
    parser.add_argument(
        "--out", default=str(ROOT / "data" / "processed" / "market_v3.json")
    )
    args = parser.parse_args()

    payload = {
        "ai_disclosure": market.ai_disclosure(args.db),
        "dlc": market.dlc_structure(args.db),
        "detail_coverage": market.detail_coverage(args.db),
        "note": (
            "uses_ai=1 表示开发商在 Steam 商店页披露使用 AI（games.csv 的 Uses AI 列）；"
            "share=disclosed/games；by_year 按 release_year 分组，近年样本量见 games 字段；"
            "DLC 档位固定 5 档（0 / 1-2 / 3-5 / 6-20 / 21+），0 款也保留；"
            "detail_coverage 统计简介/官网非空占比。"
        ),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    ai = payload["ai_disclosure"]
    print(f"[ok] {out}")
    print(
        f"AI 披露：{ai['disclosed']}/{ai['total_games']} = {ai['share']:.2%}；"
        f"披露组平均好评率 {ai['review_rate']['disclosed']['avg_positive_rate']} vs "
        f"未披露组 {ai['review_rate']['not_disclosed']['avg_positive_rate']}"
    )
    print("AI 披露按年份（近 6 年）：")
    for row in ai["by_year"][-6:]:
        print(
            f"  {row['year']}: {row['disclosed']}/{row['games']} = {row['share']:.2%}"
        )
    print("DLC 档位：")
    for b in payload["dlc"]["buckets"]:
        print(
            f"  {b['bucket']}: games={b['games']}, avg_pr={b['avg_positive_rate']}, "
            f"avg_price={b['avg_price']}"
        )
    print("详情覆盖：", payload["detail_coverage"])


if __name__ == "__main__":
    main()
