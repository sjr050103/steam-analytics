"""推荐评估脚本：标签相似推荐（similar_games）的类型一致性 hit@10。

评估方法：
1. 主类型 = games.genres 按逗号切分后的第一个非空片段（去空白）；genres 为空的游戏跳过。
2. 对每款被评估游戏，取 similar_games(appid, top=10) 的前 10 个推荐；
   若其中任意一个推荐的 genres 包含查询游戏的主类型，记为 hit。
3. 随机基线：对每个查询游戏，用 random.Random(42) 从其余全部游戏中随机抽 10 款
   （不放回），若任意一款的 genres 包含查询游戏的主类型则记为 hit；总体与分类型
   基线均为逐查询 0/1 命中的平均值。
4. 输出 data/processed/recommend_eval.json，比例保留 4 位小数。

用法：
    D:/anaconda3/python.exe scripts/eval_recommend.py [--out PATH]
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.recommend.similar import _get_model, _resolve_db_path, similar_games  # noqa: E402

DEFAULT_OUT = ROOT / "data" / "processed" / "recommend_eval.json"
TOP_K = 10
RANDOM_SEED = 42
MIN_GENRE_SAMPLE = 30

METHOD = (
    "hit@10：查询游戏主类型=genres 逗号切分后的第一个非空片段；"
    "取 similar_games(appid, top=10) 前 10 个推荐，任一推荐 genres 包含查询主类型记为 hit。"
    "随机基线：每款查询游戏用 random.Random(42) 从其余全部游戏中不放回随机抽 10 款，"
    "任一候选 genres 包含查询主类型记为 hit；比例保留 4 位。"
    "genre_jaccard：查询游戏 genres 集合与推荐游戏 genres 集合的 Jaccard 重合度，"
    "取 top10 均值；随机基线为同一次随机抽取 10 款的 Jaccard 均值。"
    "rare_genre_hit：仅统计主类型在全样本占比 <10% 的游戏，"
    "hit@10 与随机基线定义同上；lift=指标/基线。"
)

RARE_GENRE_MAX_SHARE = 0.10


def _jaccard(a: set[str], b: set[str]) -> float:
    union = a | b
    if not union:
        return 0.0
    return len(a & b) / len(union)


def _genre_parts(genres: str | None) -> list[str]:
    if not genres:
        return []
    return [part.strip() for part in genres.split(",") if part.strip()]


def evaluate(db_path=None, out_path=None) -> dict:
    db_file = _resolve_db_path(db_path)
    model = _get_model(db_file)
    appids = model["appids"]
    n_games = len(appids)
    genre_lists = [_genre_parts(g) for g in model["genres"]]
    main_genres = [parts[0] if parts else None for parts in genre_lists]
    genre_sets = [set(parts) for parts in genre_lists]

    # 全样本主类型占比（用于 rare_genre_hit：占比 <10% 的主类型）
    main_genre_counts: dict[str, int] = defaultdict(int)
    n_total_eval = 0
    for main_genre in main_genres:
        if main_genre is not None:
            main_genre_counts[main_genre] += 1
            n_total_eval += 1
    rare_main_genres = {
        g
        for g, c in main_genre_counts.items()
        if n_total_eval and c / n_total_eval < RARE_GENRE_MAX_SHARE
    }

    rng = random.Random(RANDOM_SEED)

    hits = 0
    baseline_hits = 0
    n_evaluated = 0
    jaccard_top_sum = 0.0
    jaccard_base_sum = 0.0
    rare_n = 0
    rare_hits = 0
    rare_base_hits = 0
    # genre -> [n, hits, baseline_hits]
    genre_stats: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])

    for idx in range(n_games):
        main_genre = main_genres[idx]
        if main_genre is None:
            continue

        appid = int(appids[idx])
        result = similar_games(appid, top=TOP_K, db_path=db_file)
        rec_items = result["items"] if result is not None else []
        hit = any(
            main_genre in _genre_parts(item.get("genres")) for item in rec_items
        )

        # 随机基线：从除自身外的 n_games-1 款中不放回抽 TOP_K 款
        picks = rng.sample(range(n_games - 1), TOP_K)
        cand_indices = [p if p < idx else p + 1 for p in picks]
        baseline_hit = any(main_genre in genre_sets[j] for j in cand_indices)

        # genre_jaccard：top10 与随机基线各自与查询游戏 genres 集合的 Jaccard 均值
        q_set = genre_sets[idx]
        rec_jaccards = [
            _jaccard(q_set, set(_genre_parts(item.get("genres"))))
            for item in rec_items
        ]
        top_jaccard = sum(rec_jaccards) / len(rec_jaccards) if rec_jaccards else 0.0
        base_jaccard = sum(_jaccard(q_set, genre_sets[j]) for j in cand_indices) / TOP_K
        jaccard_top_sum += top_jaccard
        jaccard_base_sum += base_jaccard

        n_evaluated += 1
        hits += int(hit)
        baseline_hits += int(baseline_hit)
        if main_genre in rare_main_genres:
            rare_n += 1
            rare_hits += int(hit)
            rare_base_hits += int(baseline_hit)
        stats = genre_stats[main_genre]
        stats[0] += 1
        stats[1] += int(hit)
        stats[2] += int(baseline_hit)

    hit_rate = round(hits / n_evaluated, 4) if n_evaluated else 0.0
    baseline_rate = round(baseline_hits / n_evaluated, 4) if n_evaluated else 0.0
    lift = (
        round((hits / n_evaluated) / (baseline_hits / n_evaluated), 4)
        if n_evaluated and baseline_hits > 0
        else None
    )

    jaccard_top_mean = (
        round(jaccard_top_sum / n_evaluated, 4) if n_evaluated else 0.0
    )
    jaccard_base_mean = (
        round(jaccard_base_sum / n_evaluated, 4) if n_evaluated else 0.0
    )
    jaccard_lift = (
        round(jaccard_top_mean / jaccard_base_mean, 4)
        if jaccard_base_mean > 0
        else None
    )
    genre_jaccard = {
        "top10_mean": jaccard_top_mean,
        "random_baseline": jaccard_base_mean,
        "lift": jaccard_lift,
    }

    rare_hit_rate = round(rare_hits / rare_n, 4) if rare_n else 0.0
    rare_base_rate = round(rare_base_hits / rare_n, 4) if rare_n else 0.0
    rare_lift = (
        round(rare_hit_rate / rare_base_rate, 4) if rare_base_rate > 0 else None
    )
    rare_genre_hit = {
        "n_games": int(rare_n),
        "hit_rate_at_10": rare_hit_rate,
        "random_baseline": rare_base_rate,
        "lift": rare_lift,
    }

    by_genre = []
    for genre, (n, g_hits, g_base) in genre_stats.items():
        if n < MIN_GENRE_SAMPLE:
            continue
        by_genre.append(
            {
                "genre": genre,
                "n": int(n),
                "hit_rate": round(g_hits / n, 4),
                "baseline": round(g_base / n, 4),
            }
        )
    by_genre.sort(key=lambda x: (-x["n"], x["genre"]))

    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "method": METHOD,
        "n_games_evaluated": int(n_evaluated),
        "hit_rate_at_10": hit_rate,
        "random_baseline": baseline_rate,
        "lift": lift,
        "by_genre": by_genre,
        "genre_jaccard": genre_jaccard,
        "rare_genre_hit": rare_genre_hit,
    }

    out_file = Path(out_path) if out_path else DEFAULT_OUT
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="评估标签相似推荐的类型一致性 hit@10")
    parser.add_argument("--db", default=None, help="数据库路径（默认 data/steam.db）")
    parser.add_argument("--out", default=None, help="输出 JSON 路径")
    args = parser.parse_args()

    t0 = time.perf_counter()
    result = evaluate(db_path=args.db, out_path=args.out)
    elapsed = time.perf_counter() - t0

    print(f"n_games_evaluated = {result['n_games_evaluated']}")
    print(f"hit_rate@10      = {result['hit_rate_at_10']:.4f}")
    print(f"random_baseline  = {result['random_baseline']:.4f}")
    print(f"lift             = {result['lift']}")
    gj = result["genre_jaccard"]
    print(
        f"genre_jaccard    = top10_mean={gj['top10_mean']:.4f} "
        f"random_baseline={gj['random_baseline']:.4f} lift={gj['lift']}"
    )
    rg = result["rare_genre_hit"]
    print(
        f"rare_genre_hit   = n={rg['n_games']} hit_rate@10={rg['hit_rate_at_10']:.4f} "
        f"random_baseline={rg['random_baseline']:.4f} lift={rg['lift']}"
    )
    print(f"by_genre (n>={MIN_GENRE_SAMPLE}, 前 5):")
    for row in result["by_genre"][:5]:
        print(
            f"  {row['genre']}: n={row['n']} hit_rate={row['hit_rate']:.4f} "
            f"baseline={row['baseline']:.4f}"
        )
    print(f"elapsed = {elapsed:.2f}s")


if __name__ == "__main__":
    main()
