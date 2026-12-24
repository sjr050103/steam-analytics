"""相似推荐 MMR（Maximal Marginal Relevance）多样性重排对照实验。

目的：验证在 `similar_games` 的候选排序上做 MMR 重排，能否在不明显损失相关性的前提下
提升 Top10 列表多样性。

方法口径（与 recommend_eval_v3.json 保持一致）：
1. 候选集：复用 `similar_games` 的 TF-IDF 余弦打分（clip 到 [0,1]、round 4、排除自身、
   同分按 reviews_total 降序 / appid 升序），取前 CANDIDATE_K=50 个候选（与 API top 上限一致）。
2. 相关性 relevance：直接使用原始余弦相似度分数（已在 [0,1]，无需再归一化；
   冗余度 Jaccard 同样在 [0,1]，两者量纲可比）。
3. 冗余度：游戏标签集合（game_tags）的 Jaccard（比 genre 更细粒度，462 个标签 vs 十余个
   genre）；MMR 目标：`lambda * relevance - (1 - lambda) * max_sim_to_selected`，
   lambda ∈ {1.0, 0.9, 0.8, 0.7, 0.5}。lambda=1.0 时退化为纯相关性，且贪心选择的
   同分打破规则（按候选原始顺序取先者）保证与现有 Top10 完全一致。
4. 评估集合：全量 5000 款源游戏（无需抽样；质量指标跳过 13 款无 genres 源，共 4987 款，
   与 v3 相同）。
5. 指标：hit@10、genre_jaccard_mean、rare_genre_hit（主类型全样本占比 <10%）、
   pairwise_genre_jaccard_mean、pairwise_tag_jaccard_mean、distinct_genres_mean、
   distinct_tags_mean、hot_bias_ratio、冷启动（标签数 <=8）指标、平均耗时。

输出 data/processed/exp_recommend_mmr.json（数值 round 4）。

用法：
    D:/anaconda3/python.exe scripts/exp_recommend_mmr.py
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.recommend.diversity import mmr_rerank  # noqa: E402
from src.recommend.similar import _get_model, _resolve_db_path, similar_games  # noqa: E402

DEFAULT_OUT = ROOT / "data" / "processed" / "exp_recommend_mmr.json"
V3_PATH = ROOT / "data" / "processed" / "recommend_eval_v3.json"

TOP_K = 10
CANDIDATE_K = 50
LAMBDAS = [1.0, 0.9, 0.8, 0.7, 0.5]
COLD_START_MAX_TAGS = 8
RARE_GENRE_MAX_SHARE = 0.10

# 结论判定阈值（任务约定）
MIN_PAIRWISE_GENRE_REL_DROP = 0.10
MIN_DISTINCT_GENRES_GAIN = 0.5
MAX_HIT_DROP = 0.01
MAX_GENRE_JACCARD_DROP = 0.03

NOTE = (
    "MMR 口径：候选集=similar_games 同口径 TF-IDF 余弦分数（clip[0,1]、round4、排除自身、"
    "同分按 reviews_total 降序/appid 升序）前 50 个候选；relevance 直接用原始余弦分数"
    "（已在 [0,1]，无需归一化）；冗余度用 game_tags 标签集合 Jaccard（实际调用 "
    "src/recommend/diversity.py 的 mmr_rerank）；"
    "MMR score=lambda*relevance-(1-lambda)*max_sim_to_selected，贪心逐条选 10 条，"
    "同分取候选原始顺序靠前者，故 lambda=1.0 与现有 Top10 完全一致。"
    "全量 5000 款源游戏评估，无抽样、无随机种子；质量指标（hit@10、genre_jaccard、rare_genre_hit）"
    "与 v3 同口径跳过 13 款无 genres 源（n_evaluated=4987）；diversity 基于全部 5000 个列表。"
    "rare_genre_hit：主类型在全量 4987 款有主类型游戏中的占比 <10%。"
    "cold_start_le8：源游戏标签数 <=8（与 v3 的 <=6 不同，按本次任务口径）。"
    "pairwise_tag_jaccard_mean：每个 top10 列表内部 45 对推荐项 game_tags 集合 Jaccard 的均值。"
    "hot_bias_ratio=推荐项 reviews_total 中位数 / 全量 5000 款中位数(5688.5)。"
    "耗时：candidate_ms=生成 top50 候选平均耗时；rerank_ms=仅 MMR 重排平均耗时；"
    "total_ms=candidate_ms+rerank_ms。"
)


def _genre_parts(genres: str | None) -> list[str]:
    if not genres:
        return []
    return [part.strip() for part in genres.split(",") if part.strip()]


def _jaccard_mask(a: int, b: int) -> float:
    union = (a | b).bit_count()
    if union == 0:
        return 0.0
    return (a & b).bit_count() / union


def _mask_pairwise_mean(masks: list[int]) -> float:
    n = len(masks)
    if n < 2:
        return 0.0
    total = 0.0
    pairs = 0
    for a in range(n):
        ma = masks[a]
        for b in range(a + 1, n):
            total += _jaccard_mask(ma, masks[b])
            pairs += 1
    return total / pairs if pairs else 0.0


def _build_candidates(model: dict, src_idx: int, top_n: int) -> list[tuple[int, float]]:
    """复刻 similar.py 的候选排序，返回前 top_n 个 (idx, relevance)。"""
    matrix = model["matrix"]
    scores = matrix @ matrix[src_idx]
    scores = np.clip(scores.astype(np.float64), 0.0, 1.0)
    scores = np.round(scores, 4)
    scores[src_idx] = -1.0
    order = np.lexsort((model["appids"], -model["reviews_total"], -scores))
    cands: list[tuple[int, float]] = []
    for idx in order:
        if len(cands) >= top_n:
            break
        idx = int(idx)
        if idx == src_idx:
            continue
        cands.append((idx, float(scores[idx])))
    return cands


def _new_acc() -> dict:
    return {
        "n_evaluated": 0,
        "hits": 0,
        "jaccard_sum": 0.0,
        "rare_n": 0,
        "rare_hits": 0,
        "n_lists": 0,
        "pairwise_genre_sum": 0.0,
        "pairwise_tag_sum": 0.0,
        "distinct_genres_sum": 0.0,
        "distinct_tags_sum": 0.0,
        "rec_reviews": [],
        "cold_n": 0,
        "cold_hits": 0,
        "cold_jaccard_sum": 0.0,
        "cold_pairwise_genre_sum": 0.0,
        "cold_distinct_genres_sum": 0.0,
        "cold_n_lists": 0,
    }


def _finalize_acc(acc: dict, global_reviews_median: float, rerank_ms: float, cand_ms: float) -> dict:
    n_eval = acc["n_evaluated"]
    n_lists = acc["n_lists"]
    rec_reviews = acc["rec_reviews"]
    rec_median = round(float(statistics.median(rec_reviews)), 4) if rec_reviews else None
    hot_bias = (
        round(rec_median / global_reviews_median, 4)
        if rec_median is not None and global_reviews_median > 0
        else None
    )
    cold_n = acc["cold_n"]
    cold_lists = acc["cold_n_lists"]
    return {
        "n_evaluated": int(n_eval),
        "hit_at_10": round(acc["hits"] / n_eval, 4) if n_eval else None,
        "genre_jaccard_mean": round(acc["jaccard_sum"] / n_eval, 4) if n_eval else None,
        "rare_n": int(acc["rare_n"]),
        "rare_genre_hit": (
            round(acc["rare_hits"] / acc["rare_n"], 4) if acc["rare_n"] else None
        ),
        "diversity": {
            "n_lists": int(n_lists),
            "pairwise_genre_jaccard_mean": (
                round(acc["pairwise_genre_sum"] / n_lists, 4) if n_lists else None
            ),
            "pairwise_tag_jaccard_mean": (
                round(acc["pairwise_tag_sum"] / n_lists, 4) if n_lists else None
            ),
            "distinct_genres_mean": (
                round(acc["distinct_genres_sum"] / n_lists, 4) if n_lists else None
            ),
            "distinct_tags_mean": (
                round(acc["distinct_tags_sum"] / n_lists, 4) if n_lists else None
            ),
            "rec_reviews_median": rec_median,
            "global_reviews_median": round(global_reviews_median, 4),
            "hot_bias_ratio": hot_bias,
        },
        "cold_start_le8": {
            "n": int(cold_n),
            "hit_at_10": round(acc["cold_hits"] / cold_n, 4) if cold_n else None,
            "genre_jaccard": (
                round(acc["cold_jaccard_sum"] / cold_n, 4) if cold_n else None
            ),
            "n_lists": int(cold_lists),
            "pairwise_genre_jaccard_mean": (
                round(acc["cold_pairwise_genre_sum"] / cold_lists, 4) if cold_lists else None
            ),
            "distinct_genres_mean": (
                round(acc["cold_distinct_genres_sum"] / cold_lists, 4) if cold_lists else None
            ),
        },
        "timing_ms": {
            "candidate_ms": round(cand_ms, 4),
            "rerank_ms": round(rerank_ms, 4),
            "total_ms": round(cand_ms + rerank_ms, 4),
        },
    }


def run_experiment(db_path=None, out_path=None, verify_against_api: bool = True) -> dict:
    db_file = _resolve_db_path(db_path)
    model = _get_model(db_file)

    appids = model["appids"]
    n_games = len(appids)
    appid_to_idx = model["appid_to_idx"]
    reviews_total = [int(x) for x in model["reviews_total"]]
    global_reviews_median = float(statistics.median(reviews_total))

    genre_sets = [set(_genre_parts(g)) for g in model["genres"]]
    main_genres = [
        (parts[0] if parts else None)
        for parts in (_genre_parts(g) for g in model["genres"])
    ]
    tag_counts = [len(tags) for tags in model["tags_per_game"]]

    # 标签 / genre bitmask，便于快速精确计算 Jaccard
    tag_vocab = sorted({t for tags in model["tags_per_game"] for t in tags})
    tag_to_bit = {t: 1 << i for i, t in enumerate(tag_vocab)}
    tag_masks = [
        sum(tag_to_bit[t] for t in tags) for tags in model["tags_per_game"]
    ]
    genre_vocab = sorted({g for gs in genre_sets for g in gs})
    genre_to_bit = {g: 1 << i for i, g in enumerate(genre_vocab)}
    genre_masks = [sum(genre_to_bit[g] for g in gs) for gs in genre_sets]
    tag_map = {i: set(tags) for i, tags in enumerate(model["tags_per_game"])}

    # rare main genres（基于全量 4987 款有主类型样本，口径同 eval_recommend.py）
    main_genre_counts: dict[str, int] = defaultdict(int)
    n_with_main = 0
    for mg in main_genres:
        if mg is not None:
            main_genre_counts[mg] += 1
            n_with_main += 1
    rare_main_genres = {
        g
        for g, c in main_genre_counts.items()
        if n_with_main and c / n_with_main < RARE_GENRE_MAX_SHARE
    }

    accs = {lam: _new_acc() for lam in LAMBDAS}
    rerank_ms = {lam: 0.0 for lam in LAMBDAS}
    cand_ms_sum = 0.0

    for src_idx in range(n_games):
        t0 = time.perf_counter()
        cands = _build_candidates(model, src_idx, CANDIDATE_K)
        cand_ms_sum += time.perf_counter() - t0

        src_main = main_genres[src_idx]
        q_genre_mask = genre_masks[src_idx]
        q_set = genre_sets[src_idx]
        src_tag_count = tag_counts[src_idx]
        is_cold = src_tag_count <= COLD_START_MAX_TAGS

        for lam in LAMBDAS:
            t1 = time.perf_counter()
            chosen = mmr_rerank(cands, tag_map, TOP_K, lam)
            rerank_ms[lam] += time.perf_counter() - t1

            rec_indices = [idx for idx, _ in chosen]
            rec_genre_masks = [genre_masks[j] for j in rec_indices]
            rec_tag_masks = [tag_masks[j] for j in rec_indices]
            rec_reviews = [reviews_total[j] for j in rec_indices]
            acc = accs[lam]

            # --- diversity（全部 5000 个源，含无 genres 源，口径同 v3） ---
            if rec_genre_masks:
                acc["n_lists"] += 1
                acc["pairwise_genre_sum"] += _mask_pairwise_mean(rec_genre_masks)
                acc["pairwise_tag_sum"] += _mask_pairwise_mean(rec_tag_masks)
                union_genres = 0
                union_tags = 0
                for m in rec_genre_masks:
                    union_genres |= m
                for m in rec_tag_masks:
                    union_tags |= m
                acc["distinct_genres_sum"] += union_genres.bit_count()
                acc["distinct_tags_sum"] += union_tags.bit_count()
                acc["rec_reviews"].extend(rec_reviews)

            if is_cold and rec_genre_masks:
                acc["cold_n_lists"] += 1
                acc["cold_pairwise_genre_sum"] += _mask_pairwise_mean(rec_genre_masks)
                union_genres = 0
                for m in rec_genre_masks:
                    union_genres |= m
                acc["cold_distinct_genres_sum"] += union_genres.bit_count()

            # --- 质量指标（跳过无主类型源，口径同 v3 / eval_recommend.py） ---
            if src_main is None:
                continue
            hit = any(src_main in genre_sets[j] for j in rec_indices)
            if rec_genre_masks:
                jaccard = sum(
                    _jaccard_mask(q_genre_mask, gm) for gm in rec_genre_masks
                ) / len(rec_genre_masks)
            else:
                jaccard = 0.0

            acc["n_evaluated"] += 1
            acc["hits"] += int(hit)
            acc["jaccard_sum"] += jaccard
            if src_main in rare_main_genres:
                acc["rare_n"] += 1
                acc["rare_hits"] += int(hit)
            if is_cold:
                acc["cold_n"] += 1
                acc["cold_hits"] += int(hit)
                acc["cold_jaccard_sum"] += jaccard

    cand_ms = cand_ms_sum / n_games * 1000.0
    results: dict[str, dict] = {}
    for lam in LAMBDAS:
        results[f"{lam:.1f}"] = _finalize_acc(
            accs[lam],
            global_reviews_median,
            rerank_ms[lam] / n_games * 1000.0,
            cand_ms,
        )

    # 一致性校验：lambda=1.0 的 Top10 必须与现有 similar_games 完全一致
    mismatches = 0
    checked = 0
    if verify_against_api:
        for src_idx in range(n_games):
            appid = int(appids[src_idx])
            cands = _build_candidates(model, src_idx, CANDIDATE_K)
            chosen = mmr_rerank(cands, tag_map, TOP_K, 1.0)
            ours = [int(appids[idx]) for idx, _ in chosen]
            api_items = similar_games(appid, top=TOP_K, db_path=db_file)["items"]
            theirs = [int(it["appid"]) for it in api_items]
            checked += 1
            if ours != theirs:
                mismatches += 1

    # 与 v3 全量值对照（基线复核）
    baseline = results["1.0"]
    comparison_to_v3: dict = {}
    if V3_PATH.exists():
        v3 = json.loads(V3_PATH.read_text(encoding="utf-8"))
        comparison_to_v3 = {
            "v3_hit_at_10": v3["similar"]["hit_at_10"],
            "exp_baseline_hit_at_10": baseline["hit_at_10"],
            "v3_genre_jaccard_mean": v3["similar"]["genre_jaccard_mean"],
            "exp_baseline_genre_jaccard_mean": baseline["genre_jaccard_mean"],
            "v3_pairwise_genre_jaccard_mean": v3["diversity"]["pairwise_genre_jaccard_mean"],
            "exp_baseline_pairwise_genre_jaccard_mean": baseline["diversity"][
                "pairwise_genre_jaccard_mean"
            ],
            "v3_distinct_genres_mean": v3["diversity"]["distinct_genres_mean"],
            "exp_baseline_distinct_genres_mean": baseline["diversity"][
                "distinct_genres_mean"
            ],
            "v3_hot_bias_ratio": v3["diversity"]["hot_bias_ratio"],
            "exp_baseline_hot_bias_ratio": baseline["diversity"]["hot_bias_ratio"],
        }

    # 结论：是否存在达标的 lambda
    base_pair = baseline["diversity"]["pairwise_genre_jaccard_mean"]
    base_dg = baseline["diversity"]["distinct_genres_mean"]
    base_hit = baseline["hit_at_10"]
    base_gj = baseline["genre_jaccard_mean"]
    qualifying: list[float] = []
    lambda_checks: dict[str, dict] = {}
    for lam in LAMBDAS:
        if lam == 1.0:
            continue
        cur = results[f"{lam:.1f}"]
        pair = cur["diversity"]["pairwise_genre_jaccard_mean"]
        dg = cur["diversity"]["distinct_genres_mean"]
        hit = cur["hit_at_10"]
        gj = cur["genre_jaccard_mean"]
        pair_rel_drop = (base_pair - pair) / base_pair if base_pair else 0.0
        dg_gain = dg - base_dg
        hit_drop = base_hit - hit
        gj_drop = base_gj - gj
        ok_div = (
            pair_rel_drop >= MIN_PAIRWISE_GENRE_REL_DROP
            or dg_gain >= MIN_DISTINCT_GENRES_GAIN
        )
        ok_rel = hit_drop <= MAX_HIT_DROP and gj_drop <= MAX_GENRE_JACCARD_DROP
        ok = ok_div and ok_rel
        if ok:
            qualifying.append(lam)
        lambda_checks[f"{lam:.1f}"] = {
            "pairwise_genre_rel_drop": round(pair_rel_drop, 4),
            "distinct_genres_gain": round(dg_gain, 4),
            "hit_drop": round(hit_drop, 4),
            "genre_jaccard_drop": round(gj_drop, 4),
            "diversity_ok": bool(ok_div),
            "relevance_ok": bool(ok_rel),
            "qualifies": bool(ok),
        }

    recommended_lambda = max(qualifying) if qualifying else None
    if recommended_lambda is not None:
        summary = (
            f"存在达标 lambda={recommended_lambda}：pairwise_genre_jaccard 相对降 "
            f"{lambda_checks[f'{recommended_lambda:.1f}']['pairwise_genre_rel_drop'] * 100:.2f}%、"
            f"distinct_genres +{lambda_checks[f'{recommended_lambda:.1f}']['distinct_genres_gain']:.4f}，"
            f"hit@10 降 {lambda_checks[f'{recommended_lambda:.1f}']['hit_drop']:.4f}、"
            f"genre_jaccard 降 {lambda_checks[f'{recommended_lambda:.1f}']['genre_jaccard_drop']:.4f}，"
            "均在阈值内，建议以可选参数方式集成。"
        )
    else:
        summary = (
            "没有 lambda 同时满足多样性提升阈值（pairwise_genre_jaccard 相对降 >=10% 或 "
            "distinct_genres +>=0.5）与相关性损失阈值（hit@10 降 <=0.01 且 genre_jaccard 降 <=0.03），"
            "不建议引入 MMR。"
        )

    conclusion = {
        "thresholds": {
            "min_pairwise_genre_rel_drop": MIN_PAIRWISE_GENRE_REL_DROP,
            "min_distinct_genres_gain": MIN_DISTINCT_GENRES_GAIN,
            "max_hit_drop": MAX_HIT_DROP,
            "max_genre_jaccard_drop": MAX_GENRE_JACCARD_DROP,
        },
        "per_lambda_checks": lambda_checks,
        "qualifying_lambdas": qualifying,
        "recommended_lambda": recommended_lambda,
        "recommend_integration": recommended_lambda is not None,
        "summary": summary,
    }

    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "note": NOTE,
        "sample": {
            "type": "full",
            "n_games_total": int(n_games),
            "n_evaluated_with_genre": int(n_with_main),
            "seed": None,
        },
        "candidate_pool_size": CANDIDATE_K,
        "top_k": TOP_K,
        "lambdas": LAMBDAS,
        "redundancy_metric": "game_tags set Jaccard",
        "relevance_normalization": (
            "relevance 直接使用 TF-IDF 余弦相似度（已 clip 到 [0,1] 并 round 4），"
            "与 Jaccard 冗余度同量纲，无需额外归一化；lambda=1.0 时 score=relevance，"
            "按候选原始顺序打破同分，与现有 similar_games Top10 完全一致。"
        ),
        "consistency": {
            "lambda1_vs_similar_games_checked": int(checked),
            "lambda1_vs_similar_games_mismatches": int(mismatches),
        },
        "comparison_to_v3": comparison_to_v3,
        "results": results,
        "conclusion": conclusion,
    }

    out_file = Path(out_path) if out_path else DEFAULT_OUT
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="MMR 多样性重排对照实验")
    parser.add_argument("--db", default=None, help="数据库路径（默认 data/steam.db）")
    parser.add_argument("--out", default=None, help="输出 JSON 路径")
    parser.add_argument(
        "--no-verify", action="store_true", help="跳过 lambda=1.0 与 similar_games 的全量一致性校验"
    )
    args = parser.parse_args()

    t0 = time.perf_counter()
    result = run_experiment(
        db_path=args.db, out_path=args.out, verify_against_api=not args.no_verify
    )
    elapsed = time.perf_counter() - t0

    out_file = Path(args.out) if args.out else DEFAULT_OUT
    loaded = json.loads(out_file.read_text(encoding="utf-8"))
    assert "results" in loaded and "conclusion" in loaded
    assert loaded["consistency"]["lambda1_vs_similar_games_mismatches"] == 0
    assert loaded["results"]["1.0"]["n_evaluated"] == 4987

    print(f"{'lambda':>6} {'hit@10':>8} {'gen_jac':>8} {'rare_hit':>9} "
          f"{'pair_gen':>9} {'pair_tag':>9} {'dist_gen':>9} {'dist_tag':>9} "
          f"{'hot_bias':>9} {'rerank_ms':>10}")
    for lam in LAMBDAS:
        r = result["results"][f"{lam:.1f}"]
        d = r["diversity"]
        print(
            f"{lam:>6.1f} {r['hit_at_10']:>8.4f} {r['genre_jaccard_mean']:>8.4f} "
            f"{r['rare_genre_hit']:>9.4f} {d['pairwise_genre_jaccard_mean']:>9.4f} "
            f"{d['pairwise_tag_jaccard_mean']:>9.4f} {d['distinct_genres_mean']:>9.4f} "
            f"{d['distinct_tags_mean']:>9.4f} {d['hot_bias_ratio']:>9.4f} "
            f"{r['timing_ms']['rerank_ms']:>10.4f}"
        )
    print("cold_start_le8:")
    for lam in LAMBDAS:
        c = result["results"][f"{lam:.1f}"]["cold_start_le8"]
        print(
            f"  lambda={lam:.1f} n={c['n']} hit@10={c['hit_at_10']} "
            f"genre_jaccard={c['genre_jaccard']} pairwise_genre={c['pairwise_genre_jaccard_mean']} "
            f"distinct_genres={c['distinct_genres_mean']}"
        )
    print(f"consistency: {result['consistency']}")
    print(f"conclusion: {result['conclusion']['summary']}")
    print(f"recommended_lambda = {result['conclusion']['recommended_lambda']}")
    print(f"[json.loads] OK, elapsed = {elapsed:.2f}s")


if __name__ == "__main__":
    main()
