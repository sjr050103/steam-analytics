"""MMR 多样性重排模块单元测试（tests/test_recommend_diversity.py）。"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.recommend.diversity import mmr_rerank  # noqa: E402


def _pairwise_jaccard(items: list[tuple[int, float]], tag_map: dict[int, set[str]]) -> float:
    total = 0.0
    pairs = 0
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a = tag_map[items[i][0]]
            b = tag_map[items[j][0]]
            union = a | b
            total += len(a & b) / len(union) if union else 0.0
            pairs += 1
    return total / pairs if pairs else 0.0


def test_lambda_one_preserves_order():
    rel = [(10, 0.90), (20, 0.85), (30, 0.85), (40, 0.70), (50, 0.50)]
    tag_map = {
        10: {"Action", "RPG"},
        20: {"Action", "RPG"},
        30: {"Indie", "Puzzle"},
        40: {"Horror"},
        50: {"Sports"},
    }
    out = mmr_rerank(rel, tag_map, top_k=3, lambda_=1.0)
    assert out == rel[:3]
    # top_k 大于候选数时返回全部且保序
    assert mmr_rerank(rel, tag_map, top_k=99, lambda_=1.0) == rel


def test_lambda_less_than_one_improves_diversity():
    # 1/2/3 相关性高但标签几乎相同；4 相关性略低但标签完全不同
    rel = [(1, 0.90), (2, 0.88), (3, 0.85), (4, 0.60)]
    tag_map = {
        1: {"Action", "RPG", "Adventure"},
        2: {"Action", "RPG", "Adventure"},
        3: {"Action", "RPG", "Adventure"},
        4: {"Puzzle", "Casual", "Indie"},
    }
    base = mmr_rerank(rel, tag_map, top_k=2, lambda_=1.0)
    assert [i for i, _ in base] == [1, 2]

    diverse = mmr_rerank(rel, tag_map, top_k=2, lambda_=0.5)
    assert [i for i, _ in diverse] == [1, 4]
    assert _pairwise_jaccard(diverse, tag_map) < _pairwise_jaccard(base, tag_map)
    # 返回的分数是原始 relevance，不是 MMR 目标值
    assert diverse[1] == (4, 0.60)


def test_deterministic_and_no_input_mutation():
    rel = [(1, 0.9), (2, 0.8), (3, 0.8), (4, 0.7), (5, 0.6)]
    tag_map = {
        1: {"A", "B"},
        2: {"A", "B"},
        3: {"B", "C"},
        4: {"D"},
        5: {"A", "D"},
    }
    rel_before = copy.deepcopy(rel)
    map_before = copy.deepcopy(tag_map)

    out1 = mmr_rerank(rel, tag_map, top_k=4, lambda_=0.7)
    out2 = mmr_rerank(rel, tag_map, top_k=4, lambda_=0.7)
    assert out1 == out2
    assert rel == rel_before
    assert tag_map == map_before
    assert len(out1) == 4
    assert len({i for i, _ in out1}) == 4


def test_edge_cases_top_k_and_empty_input():
    rel = [(1, 0.9), (2, 0.8), (3, 0.7)]
    tag_map = {1: {"A"}, 2: {"A"}, 3: {"B"}}

    assert mmr_rerank([], {}, top_k=10, lambda_=0.7) == []
    assert mmr_rerank(rel, tag_map, top_k=0, lambda_=0.7) == []
    assert mmr_rerank(rel, tag_map, top_k=-3, lambda_=0.7) == []

    full = mmr_rerank(rel, tag_map, top_k=10, lambda_=0.7)
    assert len(full) == 3
    assert {i for i, _ in full} == {1, 2, 3}

    # 缺失 tag_map 的 item 视为空集合，不报错；空集合之间 Jaccard 记 0
    out_missing = mmr_rerank(rel, {}, top_k=3, lambda_=0.7)
    assert [i for i, _ in out_missing] == [1, 2, 3]


def test_tie_break_uses_input_order():
    rel = [(1, 0.8), (2, 0.8), (3, 0.8)]
    tag_map = {1: {"A"}, 2: {"B"}, 3: {"C"}}
    out = mmr_rerank(rel, tag_map, top_k=2, lambda_=0.7)
    # 三个候选标签互不重叠，max_sim 均为 0，同分按输入顺序取先者
    assert [i for i, _ in out] == [1, 2]
