"""分数校准（FR-14 第 6 条）。

模型给分普遍偏宽容，分布集中在 3.5~4.2；专家分布更散。等渗回归（isotonic regression）
拟合一个**单调不减**的映射，把系统分搬进专家分空间，修正系统性偏移。

为什么自己实现 PAV 而不是依赖 sklearn：这里只需要一维等渗回归，PAV
（Pool Adjacent Violators）三十行就能写对，且**零额外依赖**——
本项目已经因为 OCR 依赖在 Python 版本上吃过一次亏，能不加的依赖就不加。
算法语义与 ``sklearn.isotonic.IsotonicRegression(y_min, y_max)`` 一致。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from loguru import logger

from app.scoring.rubric import MAX_SCORE, MIN_SCORE


@dataclass
class IsotonicCalibrator:
    """一维等渗回归。

    ``knots_x`` 是排序后的系统分，``knots_y`` 是对应的拟合值（单调不减）。
    预测时在相邻节点间线性插值，两端做夹取。
    """

    knots_x: list[float] = field(default_factory=list)
    knots_y: list[float] = field(default_factory=list)
    sample_count: int = 0

    def fit(self, system_scores: list[float], expert_scores: list[float]) -> "IsotonicCalibrator":
        if len(system_scores) != len(expert_scores):
            raise ValueError("系统分与专家分数量不一致")
        if not system_scores:
            raise ValueError("校准集为空")

        pairs = sorted(zip(system_scores, expert_scores), key=lambda item: item[0])

        # 同一系统分聚合为均值，避免节点重复
        merged: list[tuple[float, float, float]] = []  # (x, sum_wy, count)
        for x, y in pairs:
            if merged and abs(merged[-1][0] - x) < 1e-9:
                px, swy, cnt = merged[-1]
                merged[-1] = (px, swy + y, cnt + 1)
            else:
                merged.append((x, y, 1))

        # PAV：维护一个块栈，出现递减就把相邻块合并
        blocks: list[list[tuple[float, float, float]]] = [[item] for item in merged]
        index = 0
        while index < len(blocks) - 1:
            left = blocks[index]
            right = blocks[index + 1]
            left_mean = sum(wy for _, wy, _ in left) / sum(c for _, _, c in left)
            right_mean = sum(wy for _, wy, _ in right) / sum(c for _, _, c in right)
            if left_mean <= right_mean:
                index += 1
                continue
            blocks[index] = left + right
            blocks.pop(index + 1)
            if index > 0:
                index -= 1

        self.knots_x = []
        self.knots_y = []
        for block in blocks:
            total_count = sum(c for _, _, c in block)
            mean = sum(wy for _, wy, _ in block) / total_count
            for x, _, _ in block:
                self.knots_x.append(round(x, 3))
                self.knots_y.append(round(max(MIN_SCORE, min(MAX_SCORE, mean)), 3))

        self.sample_count = len(system_scores)
        logger.info("分数校准已拟合，样本 {} 个，节点 {} 个", self.sample_count, len(self.knots_x))
        return self

    def predict(self, system_score: float) -> float:
        """把系统分映射到专家分空间。未拟合时原样返回（不做隐式校准）。"""
        if not self.knots_x:
            return max(MIN_SCORE, min(MAX_SCORE, float(system_score)))

        value = float(system_score)
        if value <= self.knots_x[0]:
            return self.knots_y[0]
        if value >= self.knots_x[-1]:
            return self.knots_y[-1]

        for index in range(len(self.knots_x) - 1):
            x0, x1 = self.knots_x[index], self.knots_x[index + 1]
            if x0 <= value <= x1:
                if x1 - x0 < 1e-9:
                    return self.knots_y[index]
                ratio = (value - x0) / (x1 - x0)
                return round(self.knots_y[index] + ratio * (self.knots_y[index + 1] - self.knots_y[index]), 3)
        return self.knots_y[-1]


def mean_absolute_error(predictions: list[float], targets: list[float]) -> float:
    if not predictions or len(predictions) != len(targets):
        return 0.0
    return round(sum(abs(p - t) for p, t in zip(predictions, targets)) / len(predictions), 4)


def evaluate_calibration(system_scores: list[float], expert_scores: list[float]) -> dict:
    """用同一批数据做"校准前/后"对比。

    **注意**：这只用于自检与实验脚本内部；论文里报告的结果必须用
    **校准集/测试集分离**的方式产出（PRD 明确要求，否则 ICC 会被虚高）。
    """
    calibrator = IsotonicCalibrator().fit(system_scores, expert_scores)
    before = mean_absolute_error(system_scores, expert_scores)
    after = mean_absolute_error([calibrator.predict(x) for x in system_scores], expert_scores)
    return {
        "samples": len(system_scores),
        "maeBefore": before,
        "maeAfter": after,
        "delta": round(before - after, 4),
        "knots": len(calibrator.knots_x),
    }
