"""报告聚合（FR-10）。

原则：**汇总一次算完，不逐题重跑模型**（PRD 要求报告 ≤ 20s）。
逐题分数已经是评分阶段的产物，这里只做加权、排序、归纳，
以及可选的一次"总结性文字"生成。
"""

from __future__ import annotations

from loguru import logger

from app.llm.gateway import LLMUnavailable, gateway
from app.scoring.rubric import DIMENSIONS, DIMENSION_LABELS
from app.scoring.sample import stddev
from app.scoring.schemas import ReportResult, ScoreResult

COLLAPSE_THRESHOLD = 0.6
# 坍缩检测需要足够的样本量：标准差是"跨数据集"的指标，
# 拿单题的 4 个维度算必然偏小（会稳定误报）。至少 3 道题 × 4 维 = 12 个值才判。
MIN_SCORES_FOR_COLLAPSE_CHECK = 12
MAX_SUGGESTIONS = 5

_WEAKEST_HINTS: dict[str, str] = {
    "knowledge": "补齐该维度的基础概念与边界条件：把「是什么 / 为什么 / 什么情况下不适用」讲全。",
    "logic": "回答前先列结构：背景 → 方案 → 权衡 → 结论，避免想到哪说到哪。",
    "fit": "把经历往岗位要求上对齐：讲清「这段经历为什么证明我能做这个岗位」。",
    "expression": "压缩冗余、统一术语，先给结论再展开细节。",
}

_SUMMARY_SYSTEM = (
    "你是面试报告撰写助手。基于给定的四维分数与要点命中情况，"
    "写一段不超过 150 字的总结：先讲整体水平，再讲最突出的一个优势与最需要改进的一点。"
    "不要给录用/淘汰结论，不要评价人格，不要出现分数以外的推测。"
)


def normalize_weights(weights: dict[str, float]) -> dict[str, float]:
    """权重归一化到和为 1；缺失维度按 0 处理，全为 0 时退化为均分。"""
    cleaned = {key: max(0.0, float(weights.get(key, 0.0))) for key in DIMENSIONS}
    total = sum(cleaned.values())
    if total <= 0:
        return {key: round(1 / len(DIMENSIONS), 4) for key in DIMENSIONS}
    return {key: round(value / total, 4) for key, value in cleaned.items()}


def average_dimensions(scores: list[ScoreResult]) -> dict[str, float]:
    """逐维求均值。没有任何题目覆盖的维度返回 0（不臆造）。"""
    result: dict[str, float] = {}
    for key in DIMENSIONS:
        values = [
            float(score.dimensions[key].score)
            for score in scores
            if key in score.dimensions and score.dimensions[key] is not None
        ]
        result[key] = round(sum(values) / len(values), 2) if values else 0.0
    return result


def weighted_total(averages: dict[str, float], weights: dict[str, float]) -> float:
    total = 0.0
    for key in DIMENSIONS:
        total += averages.get(key, 0.0) * weights.get(key, 0.0)
    return round(total, 2)


def collect_all_scores(scores: list[ScoreResult]) -> list[float]:
    values: list[float] = []
    for score in scores:
        for key in DIMENSIONS:
            dim = score.dimensions.get(key)
            if dim is not None:
                values.append(float(dim.score))
    return values


async def build_report(
    *,
    session_id: str,
    scores: list[ScoreResult],
    weights: dict[str, float] | None = None,
) -> ReportResult:
    """聚合报告。"""
    if not scores:
        raise ValueError("没有可汇总的评分结果")

    effective_weights = normalize_weights(weights or {})
    averages = average_dimensions(scores)
    total = weighted_total(averages, effective_weights)

    all_scores = collect_all_scores(scores)
    deviation = stddev(all_scores)
    # 样本不足时不做坍缩判定：此时标准差偏小是"题目太少"造成的，不是评分坍缩
    enough_samples = len(all_scores) >= MIN_SCORES_FOR_COLLAPSE_CHECK
    collapsed = enough_samples and deviation < COLLAPSE_THRESHOLD
    if not enough_samples:
        logger.info(
            "样本量 {} 不足 {}，跳过坍缩判定 session={}",
            len(all_scores), MIN_SCORES_FOR_COLLAPSE_CHECK, session_id,
        )
    if collapsed:
        logger.warning(
            "评分分布标准差 {:.2f} < {:.1f}，疑似评分坍缩 report session={}",
            deviation, COLLAPSE_THRESHOLD, session_id,
        )

    ranked = sorted(
        ((key, averages.get(key, 0.0)) for key in DIMENSIONS if averages.get(key, 0.0) > 0),
        key=lambda item: item[1],
        reverse=True,
    )
    strengths = [f"{DIMENSION_LABELS[key]} 表现相对突出（{value:.1f}/5）" for key, value in ranked[:2]]
    weaknesses = [
        f"{DIMENSION_LABELS[key]} 是最需要改进的维度（{value:.1f}/5）" for key, value in ranked[-2:][::-1]
    ]
    if not strengths:
        strengths = ["本次作答样本不足，暂无法判定优势维度"]

    suggestions: list[str] = []
    for score in scores:
        for item in score.suggestions:
            text = (item or "").strip()
            if text and text not in suggestions:
                suggestions.append(text)

    if ranked:
        weakest = ranked[-1][0]
        hint = _WEAKEST_HINTS.get(weakest)
        if hint and hint not in suggestions:
            suggestions.append(hint)
    suggestions = suggestions[:MAX_SUGGESTIONS]
    if not suggestions:
        suggestions = ["补充可量化的结果与边界条件的讨论，能让回答更有说服力。"]

    summary = await _summarize(
        session_id=session_id,
        total=total,
        averages=averages,
        strengths=strengths,
        weaknesses=weaknesses,
    )

    return ReportResult(
        total_score=total,
        dimensions=averages,
        strengths=strengths,
        weaknesses=weaknesses,
        suggestions=suggestions,
        summary=summary,
        weights=effective_weights,
        score_stddev=deviation,
        collapsed=collapsed,
    )


async def _summarize(
    *,
    session_id: str,
    total: float,
    averages: dict[str, float],
    strengths: list[str],
    weaknesses: list[str],
) -> str:
    """生成总结文字。模型不可用时用模板兜底——报告不能因为一次调用失败就产不出来。"""
    dims = "、".join(f"{DIMENSION_LABELS[key]} {averages.get(key, 0):.1f}" for key in DIMENSIONS)
    user = (
        f"加权总分：{total:.2f}（5 分制）\n"
        f"四维均分：{dims}\n"
        f"相对优势：{'；'.join(strengths) if strengths else '无'}\n"
        f"相对短板：{'；'.join(weaknesses) if weaknesses else '无'}"
    )
    try:
        text = await gateway.complete(
            [
                {"role": "system", "content": _SUMMARY_SYSTEM},
                {"role": "user", "content": user},
            ],
            # 用独立任务类型：report 是结构化 JSON 任务，若与之复用会拿到 JSON 当总结
            task_type="report.summary",
            temperature=0.4,
            max_tokens=400,
            prompt_version="v1",
        )
        cleaned = " ".join((text or "").split())
        if cleaned:
            return cleaned[:300]
    except LLMUnavailable as exc:
        logger.warning("报告总结生成失败，使用模板兜底 session={} reason={}", session_id, exc)

    return (
        f"本次面试加权总分 {total:.2f}/5。"
        f"{strengths[0] if strengths else ''}；{(weaknesses[0] if weaknesses else '')}。"
        "建议按改进清单逐条落实后再练一轮。"
    )
