#!/usr/bin/env python3
"""市场模块性能基准：每个函数打印冷缓存（cold）与缓存命中（warm）耗时。

用法（仓库根目录）：
    python scripts/bench_market.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.analysis import market  # noqa: E402

CASES = [
    ("overview", lambda: market.overview()),
    ("by_year", lambda: market.by_year()),
    ("by_genre(top=10)", lambda: market.by_genre(top=10)),
    ("price_bands", lambda: market.price_bands()),
    ("positive_rate_distribution", lambda: market.positive_rate_distribution()),
    ("top_tags(top=20)", lambda: market.top_tags(top=20)),
    ("top_tags(top=100)", lambda: market.top_tags(top=100)),
    ("top_games(top=10, by=reviews)", lambda: market.top_games(top=10, by="reviews")),
    ("top_games(top=10, by=positive_rate)", lambda: market.top_games(top=10, by="positive_rate")),
    ("top_games(top=10, by=ccu)", lambda: market.top_games(top=10, by="ccu")),
    ("metacritic_vs_positive_rate", lambda: market.metacritic_vs_positive_rate()),
    ("publisher_concentration", lambda: market.publisher_concentration()),
    ("ai_disclosure", lambda: market.ai_disclosure()),
    ("dlc_structure", lambda: market.dlc_structure()),
    ("detail_coverage", lambda: market.detail_coverage()),
]


def main() -> None:
    # 预热 pandas / numpy 等一次性导入（metacritic 内部才 import）
    market.metacritic_vs_positive_rate()
    print(f"{'function':40s} {'cold(ms)':>10s} {'warm(ms)':>10s}")
    for name, fn in CASES:
        market._clear_cache()
        t0 = time.perf_counter()
        fn()
        cold = (time.perf_counter() - t0) * 1000
        t0 = time.perf_counter()
        fn()
        warm = (time.perf_counter() - t0) * 1000
        print(f"{name:40s} {cold:10.1f} {warm:10.2f}")
    print("\ntop_tags(top=5):")
    for row in market.top_tags(top=5):
        print(" ", row)


if __name__ == "__main__":
    main()
