"""MMR（Maximal Marginal Relevance）多样性重排（可选模块）。

纯函数实现，不依赖数据库、不修改入参；相同输入（含顺序）结果确定一致。
用于对相似推荐候选列表做多样性重排，降低 Top10 列表内部的标签/题材冗余。

设计说明：
- 相关性 relevance 直接沿用相似推荐原始分数（余弦相似度，已在 [0,1]），
  冗余度为标签集合 Jaccard（同样在 [0,1]），两者量纲可比，无需额外归一化。
- 贪心选择：每轮选 `lambda * relevance - (1 - lambda) * max_sim_to_selected`
  最大的候选；同分时取输入顺序靠前者。
- `lambda = 1.0` 时退化为按 relevance 降序的稳定排序，对已按 relevance 降序
  排列的输入（similar_games 的候选即如此，同分由上游按评论数/appid 排好）保持原序。
- 返回值为按 MMR 顺序排列的 `(item_id, 原始 relevance)`，保留原始分数便于展示；
  不返回 MMR 目标值。
"""

from __future__ import annotations


def _jaccard(a: set[str], b: set[str]) -> float:
    inter = len(a & b)
    union = len(a) + len(b) - inter
    if union == 0:
        return 0.0
    return inter / union


def mmr_rerank(
    relevance_scores: list[tuple[int, float]],
    tag_map: dict[int, set[str]],
    top_k: int,
    lambda_: float,
) -> list[tuple[int, float]]:
    """对候选按 MMR 贪心重排，返回至多 top_k 个 (item_id, 原始 relevance)。

    参数：
        relevance_scores: 候选列表 [(item_id, relevance), ...]，通常已按 relevance 降序；
            列表顺序同时作为同分时的确定性打破规则。
        tag_map: item_id -> 标签集合；缺失的 item_id 视为空集合。
        top_k: 返回条数；<=0 返回空列表，大于候选数时返回全部候选。
        lambda_: 相关性权重，1.0 为纯相关性（保持原序），越小越偏向多样性。

    返回：
        按 MMR 选择顺序排列的 [(item_id, relevance), ...]。
    """
    if top_k <= 0 or not relevance_scores:
        return []
    k = min(int(top_k), len(relevance_scores))
    lam = float(lambda_)

    remaining = list(range(len(relevance_scores)))
    selected_pos: list[int] = []
    selected_tags: list[set[str]] = []

    while len(selected_pos) < k and remaining:
        if not selected_tags:
            # 第一个位置：max lambda*rel（lambda>0 时等价于 max rel），同分取靠前者
            best_i = 0
            best_val = relevance_scores[remaining[0]][1]
            for i in range(1, len(remaining)):
                rel = relevance_scores[remaining[i]][1]
                if rel > best_val:
                    best_val = rel
                    best_i = i
        else:
            best_i = 0
            best_val = None
            for i, pos in enumerate(remaining):
                item_id, rel = relevance_scores[pos]
                tags = tag_map.get(item_id, set())
                max_sim = 0.0
                for st in selected_tags:
                    sim = _jaccard(tags, st)
                    if sim > max_sim:
                        max_sim = sim
                val = lam * rel - (1.0 - lam) * max_sim
                if best_val is None or val > best_val:
                    best_val = val
                    best_i = i

        pos = remaining.pop(best_i)
        selected_pos.append(pos)
        item_id = relevance_scores[pos][0]
        selected_tags.append(tag_map.get(item_id, set()))

    return [(relevance_scores[p][0], relevance_scores[p][1]) for p in selected_pos]
