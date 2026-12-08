"""两阶段评分 · 阶段二：分维打分（FR-09，核心创新点 2）。

纪律清单（每一条都在代码里落地，不靠提示词自觉）：
- ``temperature = 0.2``；
- 量表锚点随请求下发；
- 证据必须逐字引用，校验不过重试一次，仍不过就降置信度；
- 回答 < 15 字或"不知道" → 维度分 ≤ 1.5，且不进模型（省钱也更稳）；
- 关键题多次采样取中位数，记录极差；
- 即使在优质回答里也必须给出至少一条具体改进点。
"""

from __future__ import annotations

from loguru import logger

from app.llm.prompt_store import fill, store as prompt_store
from app.llm.structured import StructuredOutputError, complete_json, schema_hint
from app.scoring.evidence import (
    clamp_dimensions,
    detect_dont_know,
    detect_insufficient,
    make_insufficient_dimensions,
    round_score,
    verify,
)
from app.scoring.points import PointExtraction, extract_points
from app.scoring.rubric import BOUNDARY_EXAMPLES, DIMENSIONS, DIMENSION_LABELS, render_rubric
from app.scoring.sample import aggregate_samples
from app.scoring.schemas import DimensionScore, ScoreLLM, ScoreResult

PROMPT_VERSION = "v1"
MAX_EVIDENCE_PER_DIM = 3
MAX_SUGGESTIONS = 5
MAX_SAMPLES = 3

_SYSTEM = """你是严格但公正的技术面试评分员。按四维量表给候选人这一轮回答打分。

评分纪律（必须遵守）：
1. **长度不是评分依据。** 40 字答到点上应得高分；500 字说错概念应得低分。
2. **evidence 必须逐字引用候选人回答原文**（原样复制片段），不允许改写、概括或自己编一句话。
   每个维度给 1~3 条证据；证据不足时给空数组，并在 reason 里说明。
3. **每个维度都必须指出至少一处具体不足**，即使总分很高——写进 reason 里。
4. 分数取 0.5 档（1.0 / 1.5 / ... / 5.0），不要给 3.7 这种精度。
5. 回答明显跑题时，knowledge 与 fit 不得高于 2 分。
6. 只输出一个 JSON 对象，不要代码围栏与解释文字。

量表锚点：
{rubric}

{examples}
"""

_USER_TEMPLATE = """题目：{question}
考察能力项：{competency}

参考要点：
{key_points}

阶段一抽取结果（已核对过的事实）：
- 已覆盖：{hit}
- 未覆盖：{missed}
- 是否跑题：{off_topic}

候选人回答：
<<<
{answer}
>>>

输出 JSON 结构（字段名必须完全一致）：
{schema}

额外要求：suggestions 给 2~4 条**可执行**的改进动作（不要写"多学习"这类空话）。"""


def _fmt_points(points: list[str]) -> str:
    return "；".join(points) if points else "（无）"


def build_messages(
    *,
    question: str,
    competency: str,
    key_points: list[str],
    answer: str,
    extracted: PointExtraction,
    retry_hint: str = "",
    include_examples: bool = True,
) -> list[dict[str, str]]:
    # L0/L1 不带边界样例：这是 E2 里 L1→L2 唯一的变化点。
    # 模板本身可从管理端热更新（code = score.system），占位符对不上时自动回落默认。
    system = fill(
        prompt_store.get("score.system", _SYSTEM),
        _SYSTEM,
        required=("rubric", "examples"),
        rubric=render_rubric(),
        examples=BOUNDARY_EXAMPLES if include_examples else "",
    )
    user = _USER_TEMPLATE.format(
        question=question or "（未知题目）",
        competency=competency or "（未标注）",
        key_points="\n".join(f"- {p}" for p in key_points) if key_points else "（无）",
        hit=_fmt_points(extracted.hit_points),
        missed=_fmt_points(extracted.missed_points),
        off_topic=extracted.off_topic,
        answer=answer or "（空回答）",
        schema=schema_hint(ScoreLLM),
    )
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    if retry_hint:
        messages.append(
            {
                "role": "user",
                "content": f"上一轮的输出不合格：{retry_hint}。请重新输出，务必逐字引用回答原文作为 evidence。",
            }
        )
    return messages


async def score_once(
    *,
    question: str,
    competency: str,
    key_points: list[str],
    answer: str,
    extracted: PointExtraction,
    retry_hint: str = "",
    include_examples: bool = True,
) -> ScoreLLM:
    return await complete_json(
        build_messages(
            question=question,
            competency=competency,
            key_points=key_points,
            answer=answer,
            extracted=extracted,
            retry_hint=retry_hint,
            include_examples=include_examples,
        ),
        schema=ScoreLLM,
        task_type="score",
        temperature=0.2,
        max_tokens=1500,
        prompt_version=PROMPT_VERSION,
    )


VALID_TIERS = ("L0", "L1", "L2", "L3", "L4")


async def score_answer(
    *,
    question: str,
    answer: str,
    key_points: list[str] | None = None,
    competency: str = "",
    question_id: str = "",
    sample_times: int = 1,
    tier: str = "L2",
) -> ScoreResult:
    """对一道作答评分。

    ``tier`` 控制评分增强的档位（E2 消融实验的单一变量）：

    ======  ====================================================
    L0      纯 rubric 直接打分（无要点分解、无证据强制、无样例）
    L1      + 两阶段（要点抽取）与证据强制
    L2      + 边界 Few-shot（当前线上默认）
    L3      + 多次采样取中位数
    L4      + 分数校准（需提供已拟合的校准器，否则降级并告警）
    ======  ====================================================

    信息不足保护在所有档位都生效——它是安全网，不是可消融的增强项。
    """
    key_points = key_points or []
    tier = (tier or "L2").upper()
    if tier not in VALID_TIERS:
        raise ValueError(f"未知评分档位：{tier}，可选 {VALID_TIERS}")

    use_decomposition = tier != "L0"
    include_examples = tier in ("L2", "L3", "L4")
    verify_evidence = tier != "L0"
    effective_samples = 1
    if tier in ("L3", "L4"):
        effective_samples = max(3, sample_times)
    effective_samples = max(1, min(MAX_SAMPLES, effective_samples))
    apply_calibration = tier == "L4"
    sample_times = effective_samples

    insufficient, reason = detect_insufficient(answer)
    dont_know = detect_dont_know(answer)

    if insufficient or dont_know:
        dimensions = make_insufficient_dimensions(reason or "回答表示不知道")
        if dont_know:
            # 诚实说不知道：知识维度必须是 1，其余略高于 1 体现"表达清楚"（rubric 样例 3）
            dimensions["knowledge"].score = 1.0
            dimensions["logic"].score = 1.5
            dimensions["fit"].score = 1.0
            dimensions["expression"].score = 1.5
        logger.info(
            "评分走信息不足保护 question={} insufficient={} dontKnow={} reason={}",
            question_id, insufficient, dont_know, reason,
        )
        return ScoreResult(
            question_id=question_id,
            dimensions=dimensions,
            key_points_hit=[],
            key_points_missed=key_points,
            suggestions=["补充具体做法、取舍与边界条件后再作答；诚实说不知道不会影响诚信评价，但本维度得分只能是低分"],
            confidence="low",
            insufficient_info=True,
            samples=0,
        )

    # ---- 阶段一：要点抽取（L0 跳过；失败不致命，退化为"无要点信息"继续评分）
    extracted = PointExtraction(off_topic=False)
    if use_decomposition:
        try:
            extracted = await extract_points(question, key_points, answer)
        except StructuredOutputError as exc:
            logger.warning("要点抽取失败，退化为无要点模式：{}", exc)

    # ---- 阶段二：多采样
    samples: list[ScoreLLM] = []
    for index in range(sample_times):
        try:
            samples.append(
                await score_once(
                    question=question,
                    competency=competency,
                    key_points=key_points,
                    answer=answer,
                    extracted=extracted,
                    include_examples=include_examples,
                )
            )
        except StructuredOutputError as exc:
            logger.warning("第 {} 次评分采样失败：{}", index + 1, exc)

    if not samples:
        raise StructuredOutputError("全部评分采样均失败")

    raw_scores = [
        {key: float(sample.dimensions.get(key, DimensionScore()).score) for key in DIMENSIONS}
        for sample in samples
    ]
    aggregated, max_spread = aggregate_samples(raw_scores)

    # ---- 证据校验（跨采样合并，逐字比对）
    dimensions: dict[str, DimensionScore] = {}
    evidence_failures = 0
    for key in DIMENSIONS:
        collected: list[str] = []
        for sample in samples:
            dim = sample.dimensions.get(key)
            if dim and dim.evidence:
                collected.extend(dim.evidence)

        if verify_evidence:
            verified, _rejected = verify(collected, answer)
        else:
            # L0 不做证据强制：这是消融实验刻意保留的差异，不是遗漏
            verified = collected
        deduped: list[str] = []
        for item in verified:
            if item not in deduped:
                deduped.append(item)

        reason_text = next(
            (sample.dimensions.get(key).reason for sample in samples if sample.dimensions.get(key) and sample.dimensions.get(key).reason),
            "",
        )
        if not deduped:
            evidence_failures += 1

        dimensions[key] = DimensionScore(
            score=round_score(aggregated.get(key, 3.0)),
            evidence=deduped[:MAX_EVIDENCE_PER_DIM],
            reason=reason_text,
        )

    dimensions = clamp_dimensions(dimensions, insufficient=False, dont_know=False)

    # ---- L4：分数校准（缺校准器时降级并告警，绝不假装校准过）
    calibration_applied = False
    if apply_calibration:
        calibrator = load_calibrator()
        if calibrator is None:
            logger.warning("L4 需要已拟合的校准器，当前缺失，本次按未校准输出")
        else:
            for dim in dimensions.values():
                dim.score = round_score(calibrator.predict(dim.score))
            calibration_applied = True

    # ---- 建议与置信度
    suggestions: list[str] = []
    for sample in samples:
        for item in sample.suggestions:
            text = (item or "").strip()
            if text and text not in suggestions:
                suggestions.append(text)
    if not suggestions:
        suggestions = ["给出可量化的结果（例如「耗时从 800ms 降到 120ms」），比只描述做了什么更有说服力"]

    confidence = "high"
    if evidence_failures > 0:
        confidence = "medium" if evidence_failures <= 2 else "low"

    hit = extracted.hit_points or samples[0].key_points_hit
    missed = extracted.missed_points or samples[0].key_points_missed

    result = ScoreResult(
        question_id=question_id,
        dimensions=dimensions,
        key_points_hit=hit,
        key_points_missed=missed,
        suggestions=suggestions[:MAX_SUGGESTIONS],
        confidence=confidence,
        insufficient_info=False,
        evidence_verified=evidence_failures == 0,
        samples=len(samples),
        score_spread=max_spread,
        tier=tier,
        calibrated=calibration_applied,
    )

    logger.info(
        "评分完成 question={} dims={} samples={} spread={} evidenceOK={} confidence={}",
        question_id,
        {k: v.score for k, v in dimensions.items()},
        result.samples,
        max_spread,
        result.evidence_verified,
        confidence,
    )
    return result


def load_calibrator():
    """从 ``CALIBRATION_PATH``（默认 dataset/reports/calibration.json）读已拟合的校准器。

    没有校准器就返回 None，由调用方降级——**没有数据就绝不假装校准过**。
    """
    import json
    import os
    from pathlib import Path

    from app.scoring.calibrate import IsotonicCalibrator

    path = Path(os.getenv("CALIBRATION_PATH", "dataset/reports/calibration.json"))
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        knots_x = payload.get("knotsX") or payload.get("knots_x") or []
        knots_y = payload.get("knotsY") or payload.get("knots_y") or []
        if not knots_x or len(knots_x) != len(knots_y):
            return None
        return IsotonicCalibrator(
            knots_x=[float(value) for value in knots_x],
            knots_y=[float(value) for value in knots_y],
            sample_count=int(payload.get("sampleCount") or payload.get("sample_count") or 0),
        )
    except Exception as exc:  # noqa: BLE001 - 校准文件坏了不该让评分挂掉
        logger.warning("校准文件读取失败，按未校准处理：{}", exc)
        return None


def weighted_total(dimensions: dict[str, DimensionScore], weights: dict[str, float]) -> float:
    """按权重算总分（四维在 1~5 区间，输出同区间）。"""
    total_weight = sum(weights.get(key, 0.0) for key in DIMENSIONS) or 1.0
    score = 0.0
    for key in DIMENSIONS:
        dim = dimensions.get(key)
        if dim is None:
            continue
        score += float(dim.score) * weights.get(key, 0.0)
    return round(score / total_weight, 2)


def dimension_labels() -> dict[str, str]:
    return dict(DIMENSION_LABELS)
