#!/usr/bin/env python
"""评分一致性统计（论文第 6 章用）。

只依赖标准库：论文里的统计口径必须能被任何人复算，
引入 numpy/scipy 会让"换台机器跑不出同样数字"变成常态。

实现：
- **ICC(2,k)** 组内相关系数（双向随机效应、绝对一致性、平均测量）
- **QWK** 二次加权 Kappa（有序评分）
- **MAE**、**±1 分命中率**
- **Pearson** 与 **Spearman** 相关

口径说明（写进论文时要一并给出）：
- ICC(2,k) 用平均测量，因为系统分是多次采样的中位数，本质上是"k 次测量的均值"；
- QWK 的评分先按 0.5 档映射到 1..5 的整数格，否则无法构成混淆矩阵；
- 置信区间用 bootstrap（1000 次，固定随机种子）——**种子固定**是为了可复现。
"""

from __future__ import annotations

import math
import random
from statistics import mean
from typing import Sequence


# --------------------------------------------------------------------- 基础

def mae(predictions: Sequence[float], targets: Sequence[float]) -> float:
    if not predictions or len(predictions) != len(targets):
        return 0.0
    return sum(abs(p - t) for p, t in zip(predictions, targets)) / len(predictions)


def within_one_rate(predictions: Sequence[float], targets: Sequence[float]) -> float:
    if not predictions:
        return 0.0
    hits = sum(1 for p, t in zip(predictions, targets) if abs(p - t) <= 1.0)
    return hits / len(predictions)


def pearson(xs: Sequence[float], ys: Sequence[float]) -> float:
    if len(xs) != len(ys) or len(xs) < 2:
        return 0.0
    mx, my = mean(xs), mean(ys)
    numerator = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    denominator = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
    return 0.0 if denominator == 0 else numerator / denominator


def _rank(values: Sequence[float]) -> list[float]:
    """平均秩（处理并列）。"""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    index = 0
    while index < len(order):
        end = index
        while end + 1 < len(order) and values[order[end + 1]] == values[order[index]]:
            end += 1
        average = (index + end) / 2 + 1
        for position in range(index, end + 1):
            ranks[order[position]] = average
        index = end + 1
    return ranks


def spearman(xs: Sequence[float], ys: Sequence[float]) -> float:
    if len(xs) != len(ys) or len(xs) < 2:
        return 0.0
    return pearson(_rank(xs), _rank(ys))


# ---------------------------------------------------------------------- ICC

def icc_2k(raters: Sequence[Sequence[float]]) -> float:
    """ICC(2,k)：双向随机效应、绝对一致性、平均测量。

    :param raters: 形如 ``[[rater1 对每个被试的评分], [rater2 ...], ...]``

    公式（Shrout & Fleiss, 1979）：
        ICC(2,k) = (MSR - MSE) / (MSR + (MSC - MSE) / n)
    其中 MSR 为被试间均方、MSC 为评分者间均方、MSE 为残差均方、n 为被试数。
    """
    if not raters or len(raters) < 2:
        return 0.0
    n = len(raters[0])
    k = len(raters)
    if n < 2:
        return 0.0
    for row in raters:
        if len(row) != n:
            raise ValueError("每个评分者的被试数量必须一致")

    grand = sum(sum(row) for row in raters) / (n * k)

    # 被试间均方
    subject_means = [sum(raters[r][s] for r in range(k)) / k for s in range(n)]
    ss_rows = k * sum((value - grand) ** 2 for value in subject_means)

    # 评分者间均方
    rater_means = [sum(row) / n for row in raters]
    ss_cols = n * sum((value - grand) ** 2 for value in rater_means)

    # 总平方和与残差
    ss_total = sum((raters[r][s] - grand) ** 2 for r in range(k) for s in range(n))
    ss_error = ss_total - ss_rows - ss_cols

    df_rows = n - 1
    df_cols = k - 1
    df_error = (n - 1) * (k - 1)
    if df_rows <= 0 or df_cols <= 0 or df_error <= 0:
        return 0.0

    ms_rows = ss_rows / df_rows
    ms_cols = ss_cols / df_cols
    ms_error = max(ss_error / df_error, 1e-12)

    denominator = ms_rows + (ms_cols - ms_error) / n
    if denominator <= 0:
        return 0.0
    return round((ms_rows - ms_error) / denominator, 4)


# ---------------------------------------------------------------------- QWK

def _to_grid(value: float) -> int:
    """把 0.5 档的分数映射到 1..5 的整数格，用于构造混淆矩阵。"""
    grid = int(round(max(1.0, min(5.0, float(value)))))
    return grid - 1


def quadratic_weighted_kappa(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != len(b) or len(a) < 2:
        return 0.0
    labels = 5
    observed = [[0.0] * labels for _ in range(labels)]
    for left, right in zip(a, b):
        i, j = _to_grid(left), _to_grid(right)
        observed[i][j] += 1

    total = len(a)
    row_sums = [sum(observed[i]) for i in range(labels)]
    col_sums = [sum(observed[i][j] for i in range(labels)) for j in range(labels)]

    numerator = 0.0
    denominator = 0.0
    for i in range(labels):
        for j in range(labels):
            weight = ((i - j) ** 2) / ((labels - 1) ** 2)
            expected = row_sums[i] * col_sums[j] / total
            numerator += weight * observed[i][j]
            denominator += weight * expected
    if denominator == 0:
        return 0.0
    return round(1 - numerator / denominator, 4)


# --------------------------------------------------------------- bootstrap

def bootstrap_ci(
    predictions: Sequence[float],
    targets: Sequence[float],
    metric,
    *,
    rounds: int = 1000,
    alpha: float = 0.05,
    seed: int = 42,
) -> tuple[float, float]:
    """百分位 bootstrap 置信区间。固定种子保证可复现。"""
    if len(predictions) < 3:
        return (0.0, 0.0)
    rng = random.Random(seed)
    values: list[float] = []
    size = len(predictions)
    for _ in range(rounds):
        indices = [rng.randrange(size) for _ in range(size)]
        sampled_p = [predictions[i] for i in indices]
        sampled_t = [targets[i] for i in indices]
        try:
            values.append(metric(sampled_p, sampled_t))
        except Exception:  # noqa: BLE001 - 单个重采样失败不影响整体
            continue
    if not values:
        return (0.0, 0.0)
    values.sort()
    low = values[int((alpha / 2) * len(values))]
    high = values[int((1 - alpha / 2) * len(values)) - 1]
    return (round(low, 4), round(high, 4))


def summarize(predictions: Sequence[float], targets: Sequence[float]) -> dict:
    """把一组预测与专家分压成一张指标表。"""
    return {
        "n": len(predictions),
        "mae": round(mae(predictions, targets), 4),
        "maeCI": bootstrap_ci(predictions, targets, mae),
        "withinOne": round(within_one_rate(predictions, targets), 4),
        "pearson": round(pearson(predictions, targets), 4),
        "spearman": round(spearman(predictions, targets), 4),
        "qwk": quadratic_weighted_kappa(predictions, targets),
        "icc2k": icc_2k([predictions, targets]),
    }


if __name__ == "__main__":
    # 自检：完全一致的评分应得到 ICC=1、QWK=1、MAE=0
    demo_a = [3.0, 4.0, 2.5, 5.0, 3.5, 4.5]
    demo_b = [3.0, 4.0, 2.5, 5.0, 3.5, 4.5]
    print("完全一致 ->", summarize(demo_a, demo_b))

    shifted = [x + 0.5 for x in demo_a]
    print("整体偏移 0.5 ->", summarize(shifted, demo_a))
