"""多次采样与统计工具（FR-14 第 5 条）。"""

from __future__ import annotations

from statistics import median
from typing import Sequence

from app.scoring.rubric import DIMENSIONS


def median_score(values: Sequence[float]) -> float:
    """取中位数。偶数个样本时取中间两数均值——比取某一次更能抗离群。"""
    items = [float(v) for v in values if v is not None]
    if not items:
        return 0.0
    return float(median(items))


def spread(values: Sequence[float]) -> float:
    """极差（max - min）。用于验证"同一作答重复 3 次维度分极差 ≤ 0.5"。"""
    items = [float(v) for v in values if v is not None]
    if len(items) < 2:
        return 0.0
    return round(max(items) - min(items), 4)


def aggregate_samples(samples: list[dict[str, float]]) -> tuple[dict[str, float], float]:
    """把 N 次采样的分维结果聚合成中位数，并给出最大极差。"""
    aggregated: dict[str, float] = {}
    max_spread = 0.0
    for key in DIMENSIONS:
        values = [sample[key] for sample in samples if key in sample]
        if not values:
            continue
        aggregated[key] = median_score(values)
        max_spread = max(max_spread, spread(values))
    return aggregated, round(max_spread, 4)


def stddev(values: Sequence[float]) -> float:
    """总体标准差。用于检测评分坍缩（PRD R17：< 0.6 视为无效输出）。"""
    items = [float(v) for v in values if v is not None]
    if len(items) < 2:
        return 0.0
    mean = sum(items) / len(items)
    variance = sum((x - mean) ** 2 for x in items) / len(items)
    return round(variance**0.5, 4)
