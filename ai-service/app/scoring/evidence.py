"""证据强制与信息不足保护（PRD §6.3 / §6.4）。

两条都是"反幻觉"的硬约束，必须由代码执行，不能寄希望于模型自觉：

1. **证据强制**：``evidence`` 必须是候选人回答中的**逐字片段**。
   比对时先做归一化（去空白与标点、小写），避免因全半角或标点差异误杀；
   但**不做语义匹配**——一旦允许"大概意思"，证据就失去可追溯性。
2. **信息不足保护**：回答 < 15 字或明确说"不知道"时，维度分不得高于 1.5。
   模型天生倾向于给"不知道"打 2~3 分（因为语气礼貌），必须由代码压下来。
"""

from __future__ import annotations

import re
from typing import Iterable

from app.scoring.rubric import (
    DONT_KNOW_MARKERS,
    INSUFFICIENT_ANSWER_CHARS,
    INSUFFICIENT_MAX_SCORE,
    MAX_SCORE,
    MIN_SCORE,
    SCORE_STEP,
)
from app.scoring.schemas import DimensionScore

_NON_WORD = re.compile(r"[\s，。！？、；：""''（）()\[\]【】<>《》,.!?;:\-—~`\"'/\\|*]+")


def normalize(text: str) -> str:
    """归一化：去空白与标点、转小写。只用于证据比对，不改原意。"""
    return _NON_WORD.sub("", (text or "").lower())


def is_verbatim(evidence: str, answer: str) -> bool:
    """证据是否逐字出现在回答里。"""
    needle = normalize(evidence)
    if not needle:
        return False
    return needle in normalize(answer)


def verify(evidence: Iterable[str], answer: str) -> tuple[list[str], list[str]]:
    """把证据分成（有效, 无效）两组。"""
    verified: list[str] = []
    rejected: list[str] = []
    for item in evidence or []:
        text = (item or "").strip()
        if not text:
            continue
        (verified if is_verbatim(text, answer) else rejected).append(text)
    return verified, rejected


def detect_insufficient(answer: str) -> tuple[bool, str]:
    """信息不足判定，返回（是否不足, 原因）。"""
    text = (answer or "").strip()
    if not text:
        return True, "未作答"
    if len(text) < INSUFFICIENT_ANSWER_CHARS:
        return True, f"回答仅 {len(text)} 字（< {INSUFFICIENT_ANSWER_CHARS}）"
    return False, ""


def detect_dont_know(answer: str) -> bool:
    """是否明确表示"不知道"。命中即按 1 分处理。"""
    text = (answer or "").strip()
    return any(marker in text for marker in DONT_KNOW_MARKERS)


def round_score(value: float) -> float:
    """取到 0.5 档并夹在 [1, 5]。"""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return MIN_SCORE
    number = max(MIN_SCORE, min(MAX_SCORE, number))
    steps = round((number - MIN_SCORE) / SCORE_STEP)
    return round(MIN_SCORE + steps * SCORE_STEP, 1)


def clamp_dimensions(
    dimensions: dict[str, DimensionScore],
    *,
    insufficient: bool,
    dont_know: bool,
) -> dict[str, DimensionScore]:
    """统一做分数夹取与信息不足保护。"""
    for key, dim in dimensions.items():
        score = round_score(dim.score)
        if dont_know:
            # 诚实说不知道：知识维度必须是 1；表达分允许略高但不能超 1.5（见 rubric 样例 3）
            score = MIN_SCORE if key == "knowledge" else min(score, INSUFFICIENT_MAX_SCORE)
        elif insufficient:
            score = min(score, INSUFFICIENT_MAX_SCORE)
        dim.score = round_score(score)
    return dimensions


def make_insufficient_dimensions(reason: str) -> dict[str, DimensionScore]:
    """信息不足时的兜底打分：不调用模型，直接给最低档。"""
    return {
        key: DimensionScore(score=MIN_SCORE, evidence=[], reason=f"信息不足：{reason}")
        for key in ("knowledge", "logic", "fit", "expression")
    }
