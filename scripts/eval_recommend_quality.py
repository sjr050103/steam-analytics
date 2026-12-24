"""推荐质量扩展评估脚本（v3）。

在 scripts/eval_recommend.py 的 hit@10 / genre_jaccard 口径基础上，进一步评估：
1. similar_games 全量评估：整体指标 + 按源游戏 tag 数 / 评论数 / 发行年代分桶；
2. 推荐列表多样性（列表内两两 genre Jaccard、distinct genres、低评论占比、热门偏差）；
3. 冷启动（源游戏标签数 <=6）；
4. recommend_by_preference 真实调用 200 组随机用例的过滤正确性与打分一致性。

输出 data/processed/recommend_eval_v3.json，数值 round 4。

用法：
    D:/anaconda3/python.exe scripts/eval_recommend_quality.py [--out PATH]
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import statistics
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.recommend.preference import recommend_by_preference  # noqa: E402
from src.recommend.similar import _get_model, _resolve_db_path, similar_games  # noqa: E402

DEFAULT_OUT = ROOT / "data" / "processed" / "recommend_eval_v3.json"
TOP_K = 10
RANDOM_SEED = 42
PREF_CASES = 200
PREF_TOP_TAGS = 30
LOW_REVIEW_THRESHOLD = 100
COLD_START_MAX_TAGS = 6

TAG_COUNT_BUCKETS = ["<=8", "9-12", ">=13"]
REVIEW_BUCKETS = ["<1000", "1000-10000", ">10000"]

NOTE = (
    "口径说明："
    "similar 评估调用 similar_games(appid, top=10)；hit@10 与 eval_recommend.py 一致："
    "源游戏主类型=genres 逗号切分后的第一个非空片段，任一推荐 genres 包含该主类型记为 hit；"
    "genre_jaccard=源游戏与每条推荐的 genres 集合 Jaccard 的 top10 均值（逐查询再平均）。"
    "13 款 genres 为空的源游戏无法定义主类型，与 eval_recommend.py 一样从 hit/jaccard 中跳过，"
    "故 n_evaluated=4987（n_games_total=5000）；其推荐列表仍参与 diversity 统计。"
    "分桶按源游戏统计：tag 数=game_tags 行数；reviews_total=positive+negative；"
    "发行年代按 release_year 的十年区间（如 2010s）。"
    "rec_reviews_median 为桶内所有推荐项（池化）reviews_total 的中位数。"
    "diversity：两两 genre_jaccard=每个 top10 列表内部 45 对推荐项 genres 集合 Jaccard 的均值"
    "（再对源游戏平均，越低越多样）；low_review_ratio=推荐项 reviews_total<100 的比例；"
    "热门偏差=推荐项 reviews_total 中位数 vs 全量 5000 款中位数（本数据集最小 reviews_total=1908，"
    "故 <1000 桶与 <100 比例为结构性 0）。"
    "cold_start：源游戏标签数 <=6。"
    "preference：random.Random(42) 生成 200 组用例，从真实 top30 标签中选 1-3 个标签，"
    "60% 概率附加 0-60 闭区间随机价格区间（min<=max），min_positive_rate 从 "
    "[None,0,0.7,0.8,0.9] 随机取，20% 概率 free_only=True，top=10；"
    "所有指标均为真实调用 recommend_by_preference 的结果项聚合（分母为返回结果项总数）。"
)


def _jaccard(a: set[str], b: set[str]) -> float:
    union = a | b
    if not union:
        return 0.0
    return len(a & b) / len(union)


def _genre_parts(genres: str | None) -> list[str]:
    if not genres:
        return []
    return [part.strip() for part in genres.split(",") if part.strip()]


def _median_or_none(values: list[int]) -> float | None:
    if not values:
        return None
    return round(float(statistics.median(values)), 4)


def _round_or_none(value: float | None) -> float | None:
    if value is None:
        return None
    return round(float(value), 4)


def _new_bucket() -> dict:
    return {"n": 0, "hits": 0, "jaccard_sum": 0.0, "rec_reviews": []}


def _add_to_bucket(bucket: dict, hit: bool, jaccard: float, rec_reviews: list[int]) -> None:
    bucket["n"] += 1
    bucket["hits"] += int(hit)
    bucket["jaccard_sum"] += jaccard
    bucket["rec_reviews"].extend(rec_reviews)


def _finalize_bucket(bucket: dict) -> dict:
    n = bucket["n"]
    if n == 0:
        return {
            "n": 0,
            "genre_jaccard": None,
            "hit_at_10": None,
            "rec_reviews_median": None,
        }
    return {
        "n": int(n),
        "genre_jaccard": round(bucket["jaccard_sum"] / n, 4),
        "hit_at_10": round(bucket["hits"] / n, 4),
        "rec_reviews_median": _median_or_none(bucket["rec_reviews"]),
    }


def _tag_count_key(tag_count: int) -> str:
    if tag_count <= 8:
        return "<=8"
    if tag_count <= 12:
        return "9-12"
    return ">=13"


def _review_key(reviews_total: int) -> str:
    if reviews_total < 1000:
        return "<1000"
    if reviews_total <= 10000:
        return "1000-10000"
    return ">10000"


def _decade_key(year: int | None) -> str:
    if year is None:
        return "unknown"
    return f"{(int(year) // 10) * 10}s"


def evaluate_similar(model: dict, db_file: Path) -> dict:
    appids = model["appids"]
    n_games = len(appids)
    appid_to_idx = model["appid_to_idx"]
    reviews_total = [int(x) for x in model["reviews_total"]]
    genre_sets = [set(_genre_parts(g)) for g in model["genres"]]
    main_genres = [
        (parts[0] if parts else None)
        for parts in (_genre_parts(g) for g in model["genres"])
    ]
    tag_counts = [len(tags) for tags in model["tags_per_game"]]
    release_years = model["release_year"]

    global_reviews_median = float(statistics.median(reviews_total))

    tag_buckets = {k: _new_bucket() for k in TAG_COUNT_BUCKETS}
    review_buckets = {k: _new_bucket() for k in REVIEW_BUCKETS}
    decade_buckets: dict[str, dict] = defaultdict(_new_bucket)
    cold_bucket = _new_bucket()

    n_evaluated = 0
    hits = 0
    jaccard_sum = 0.0

    n_diversity_lists = 0
    pairwise_jaccard_sum = 0.0
    distinct_genres_sum = 0.0
    all_rec_reviews: list[int] = []
    low_review_count = 0

    for idx in range(n_games):
        appid = int(appids[idx])
        result = similar_games(appid, top=TOP_K, db_path=db_file)
        rec_items = result["items"] if result is not None else []
        rec_indices = [appid_to_idx[int(it["appid"])] for it in rec_items]
        rec_reviews = [reviews_total[j] for j in rec_indices]
        rec_genre_sets = [genre_sets[j] for j in rec_indices]

        # --- diversity（所有源游戏，含 genres 为空的源） ---
        if rec_genre_sets:
            n_diversity_lists += 1
            pair_sum = 0.0
            n_pairs = 0
            for a in range(len(rec_genre_sets)):
                for b in range(a + 1, len(rec_genre_sets)):
                    pair_sum += _jaccard(rec_genre_sets[a], rec_genre_sets[b])
                    n_pairs += 1
            pairwise_jaccard_sum += (pair_sum / n_pairs) if n_pairs else 0.0
            union_genres: set[str] = set()
            for gs in rec_genre_sets:
                union_genres |= gs
            distinct_genres_sum += len(union_genres)
            all_rec_reviews.extend(rec_reviews)
            low_review_count += sum(1 for r in rec_reviews if r < LOW_REVIEW_THRESHOLD)

        # --- 质量指标（与 eval_recommend.py 一致：跳过无主类型源） ---
        main_genre = main_genres[idx]
        if main_genre is None:
            continue

        hit = any(main_genre in gs for gs in rec_genre_sets)
        q_set = genre_sets[idx]
        if rec_genre_sets:
            jaccard = sum(_jaccard(q_set, gs) for gs in rec_genre_sets) / len(rec_genre_sets)
        else:
            jaccard = 0.0

        n_evaluated += 1
        hits += int(hit)
        jaccard_sum += jaccard

        src_reviews = reviews_total[idx]
        src_tag_count = tag_counts[idx]

        _add_to_bucket(tag_buckets[_tag_count_key(src_tag_count)], hit, jaccard, rec_reviews)
        _add_to_bucket(review_buckets[_review_key(src_reviews)], hit, jaccard, rec_reviews)
        _add_to_bucket(
            decade_buckets[_decade_key(release_years[idx])], hit, jaccard, rec_reviews
        )
        if src_tag_count <= COLD_START_MAX_TAGS:
            _add_to_bucket(cold_bucket, hit, jaccard, rec_reviews)

    rec_reviews_median = _median_or_none(all_rec_reviews)
    hot_bias_ratio = (
        round(rec_reviews_median / global_reviews_median, 4)
        if rec_reviews_median is not None and global_reviews_median > 0
        else None
    )

    similar = {
        "n_evaluated": int(n_evaluated),
        "n_games_total": int(n_games),
        "n_skipped_no_genre": int(n_games - n_evaluated),
        "genre_jaccard_mean": round(jaccard_sum / n_evaluated, 4) if n_evaluated else None,
        "hit_at_10": round(hits / n_evaluated, 4) if n_evaluated else None,
        "by_tag_count": {k: _finalize_bucket(tag_buckets[k]) for k in TAG_COUNT_BUCKETS},
        "by_reviews": {k: _finalize_bucket(review_buckets[k]) for k in REVIEW_BUCKETS},
        "by_release_decade": {
            k: _finalize_bucket(decade_buckets[k]) for k in sorted(decade_buckets)
        },
    }

    diversity = {
        "n_lists": int(n_diversity_lists),
        "pairwise_genre_jaccard_mean": (
            round(pairwise_jaccard_sum / n_diversity_lists, 4)
            if n_diversity_lists
            else None
        ),
        "distinct_genres_mean": (
            round(distinct_genres_sum / n_diversity_lists, 4)
            if n_diversity_lists
            else None
        ),
        "low_review_ratio": (
            round(low_review_count / len(all_rec_reviews), 4)
            if all_rec_reviews
            else None
        ),
        "rec_reviews_median": rec_reviews_median,
        "global_reviews_median": round(global_reviews_median, 4),
        "hot_bias_ratio": hot_bias_ratio,
        "n_rec_items": int(len(all_rec_reviews)),
    }

    cold_start = _finalize_bucket(cold_bucket)
    return {
        "similar": similar,
        "diversity": diversity,
        "cold_start": cold_start,
    }


def _top_tags(db_file: Path, limit: int) -> list[str]:
    conn = sqlite3.connect(str(db_file))
    try:
        rows = conn.execute(
            "SELECT tag, COUNT(*) AS c FROM game_tags "
            "GROUP BY tag ORDER BY c DESC, tag ASC LIMIT ?",
            (int(limit),),
        ).fetchall()
    finally:
        conn.close()
    return [str(tag) for tag, _ in rows]


def evaluate_preference(db_file: Path) -> dict:
    top_tags = _top_tags(db_file, PREF_TOP_TAGS)
    rng = random.Random(RANDOM_SEED)

    n_cases = 0
    n_cases_with_results = 0
    total_items = 0
    violations = 0
    empty_reasons = 0
    breakdown_max_err = 0.0
    score_sum = 0.0
    tag_checked = 0
    tag_nonempty = 0

    for _ in range(PREF_CASES):
        k = rng.randint(1, 3)
        tags = rng.sample(top_tags, k)

        price_min = None
        price_max = None
        if rng.random() < 0.6:
            a = round(rng.uniform(0, 60), 2)
            b = round(rng.uniform(0, 60), 2)
            price_min, price_max = (a, b) if a <= b else (b, a)

        min_positive_rate = rng.choice([None, 0, 0.7, 0.8, 0.9])
        free_only = rng.random() < 0.2

        result = recommend_by_preference(
            tags=tags,
            price_min=price_min,
            price_max=price_max,
            min_positive_rate=min_positive_rate,
            free_only=free_only,
            top=10,
            db_path=db_file,
        )
        items = result["items"]
        n_cases += 1
        if items:
            n_cases_with_results += 1
        total_items += len(items)

        for item in items:
            price = item.get("price")
            pr = item.get("positive_rate")

            violated = False
            if free_only and (price is None or abs(float(price)) > 1e-9):
                violated = True
            if price_min is not None and (price is None or float(price) < price_min - 1e-9):
                violated = True
            if price_max is not None and (price is None or float(price) > price_max + 1e-9):
                violated = True
            if min_positive_rate is not None and (
                pr is None or float(pr) < min_positive_rate - 1e-9
            ):
                violated = True
            if violated:
                violations += 1

            reason = item.get("reason")
            if not isinstance(reason, str) or not reason.strip():
                empty_reasons += 1

            breakdown = item.get("score_breakdown") or {}
            err = abs(sum(float(v) for v in breakdown.values()) - float(item["score"]))
            if err > breakdown_max_err:
                breakdown_max_err = err

            score_sum += float(item["score"])

            tag_checked += 1
            if item.get("matched_tags"):
                tag_nonempty += 1

    return {
        "n_cases": int(n_cases),
        "n_cases_with_results": int(n_cases_with_results),
        "n_items": int(total_items),
        "mean_items": round(total_items / n_cases, 4) if n_cases else None,
        "filter_violation_count": int(violations),
        "filter_violation_rate": round(violations / total_items, 4) if total_items else None,
        "reason_empty_count": int(empty_reasons),
        "reason_empty_rate": round(empty_reasons / total_items, 4) if total_items else None,
        "breakdown_max_err": round(breakdown_max_err, 4),
        "score_mean": round(score_sum / total_items, 4) if total_items else None,
        "tag_hit_rate": round(tag_nonempty / tag_checked, 4) if tag_checked else None,
        "top_tags_used": top_tags,
        "seed": RANDOM_SEED,
    }


def evaluate(db_path=None, out_path=None) -> dict:
    db_file = _resolve_db_path(db_path)
    model = _get_model(db_file)

    similar_part = evaluate_similar(model, db_file)
    pref_part = evaluate_preference(db_file)

    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "note": NOTE,
        "n_evaluated": similar_part["similar"]["n_evaluated"],
        "similar": similar_part["similar"],
        "diversity": similar_part["diversity"],
        "cold_start": similar_part["cold_start"],
        "preference": pref_part,
    }

    out_file = Path(out_path) if out_path else DEFAULT_OUT
    out_file.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    out_file.write_text(text, encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="推荐质量扩展评估（v3）")
    parser.add_argument("--db", default=None, help="数据库路径（默认 data/steam.db）")
    parser.add_argument("--out", default=None, help="输出 JSON 路径")
    args = parser.parse_args()

    t0 = time.perf_counter()
    result = evaluate(db_path=args.db, out_path=args.out)
    elapsed = time.perf_counter() - t0

    out_file = Path(args.out) if args.out else DEFAULT_OUT
    # 自测：输出文件可被 json.loads 正常解析且关键字段齐全
    loaded = json.loads(out_file.read_text(encoding="utf-8"))
    for key in ("note", "similar", "diversity", "cold_start", "preference"):
        assert key in loaded, f"缺少顶层字段 {key}"
    assert loaded["similar"]["n_evaluated"] > 0
    assert loaded["preference"]["n_cases"] == PREF_CASES
    assert loaded["preference"]["filter_violation_rate"] == 0.0
    assert loaded["preference"]["reason_empty_rate"] == 0.0

    sim = result["similar"]
    div = result["diversity"]
    cold = result["cold_start"]
    pref = result["preference"]

    print(f"similar: n_evaluated={sim['n_evaluated']}/{sim['n_games_total']} "
          f"genre_jaccard_mean={sim['genre_jaccard_mean']} hit_at_10={sim['hit_at_10']}")
    for name in ("by_tag_count", "by_reviews", "by_release_decade"):
        print(f"  {name}:")
        for bucket, row in sim[name].items():
            print(
                f"    {bucket}: n={row['n']} jaccard={row['genre_jaccard']} "
                f"hit@10={row['hit_at_10']} rec_reviews_median={row['rec_reviews_median']}"
            )
    print(
        f"diversity: pairwise_jaccard={div['pairwise_genre_jaccard_mean']} "
        f"distinct_genres={div['distinct_genres_mean']} "
        f"low_review_ratio={div['low_review_ratio']} "
        f"rec_median={div['rec_reviews_median']} vs global={div['global_reviews_median']} "
        f"ratio={div['hot_bias_ratio']}"
    )
    print(
        f"cold_start(tag<=6): n={cold['n']} jaccard={cold['genre_jaccard']} "
        f"hit@10={cold['hit_at_10']}"
    )
    print(
        f"preference: cases={pref['n_cases']} items={pref['n_items']} "
        f"mean_items={pref['mean_items']} violation_rate={pref['filter_violation_rate']} "
        f"reason_empty_rate={pref['reason_empty_rate']} "
        f"breakdown_max_err={pref['breakdown_max_err']} score_mean={pref['score_mean']} "
        f"tag_hit_rate={pref['tag_hit_rate']}"
    )
    print(f"[json.loads] OK, elapsed = {elapsed:.2f}s")


if __name__ == "__main__":
    main()
