"""上下文裁剪（设计书 §6.7）。

完整对话随轮次线性增长，直接送模型会迅速吃光预算。策略是
**最近 N 轮原文 + 前情提要（≤200 字，每 N 轮更新一次）**。

为什么要由模型写提要而不是拼关键词：提要要表达的是"已考察过哪些能力项、
得分大致如何、还有哪些点没深入"，这是摘要任务而不是检索任务。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence

from loguru import logger

from app.llm.gateway import LLMUnavailable, gateway

KEEP_RECENT_TURNS = 6
SUMMARY_MAX_CHARS = 200

_SUMMARY_SYSTEM = (
    "你是一个面试记录压缩器。把较早的对话压缩成不超过 200 字的中文提要，"
    "只保留三类信息：1) 已考察过哪些能力项；2) 候选人表现的大致水平；3) 还可以深入追问的点。"
    "不要逐句复述，不要评价人品，不要输出任何解释性前后缀。"
)


@dataclass(slots=True)
class TrimmedContext:
    """裁剪结果。``recent`` 是原样送模型的最近轮次，``summary`` 是可拼进提示词的前情提要。"""

    recent: list[dict[str, Any]] = field(default_factory=list)
    summary: str = ""
    dropped: list[dict[str, Any]] = field(default_factory=list)

    @property
    def needs_summary_update(self) -> bool:
        return bool(self.dropped)


def trim(turns: Sequence[dict[str, Any]], *, keep_recent: int = KEEP_RECENT_TURNS) -> TrimmedContext:
    """保留最近 ``keep_recent`` 轮，更早的交给 :func:`update_summary` 压缩。"""
    items = list(turns)
    if len(items) <= keep_recent:
        return TrimmedContext(recent=items, summary="", dropped=[])
    return TrimmedContext(
        recent=items[-keep_recent:],
        summary="",
        dropped=items[:-keep_recent],
    )


async def update_summary(dropped: Sequence[dict[str, Any]], existing_summary: str = "") -> str:
    """把被裁掉的轮次压成提要；模型不可用时返回上一版提要（不阻塞面试）。"""
    if not dropped:
        return existing_summary

    transcript = _render_transcript(dropped)
    messages = [
        {"role": "system", "content": _SUMMARY_SYSTEM},
        {
            "role": "user",
            "content": (
                (f"已有提要（可在此基础上更新）：{existing_summary}\n\n" if existing_summary else "")
                + "需要压缩的对话：\n" + transcript
            ),
        },
    ]

    try:
        summary = await gateway.complete(
            messages, task_type="interview.summary", temperature=0.3, max_tokens=300
        )
    except LLMUnavailable as exc:
        logger.warning("前情提要更新失败，沿用旧提要：{}", exc)
        return existing_summary

    summary = " ".join((summary or "").split())
    return summary[:SUMMARY_MAX_CHARS]


def build_messages(
    *,
    system_prompt: str,
    trimmed: TrimmedContext,
    user_content: str,
) -> list[dict[str, str]]:
    """把系统提示、前情提要与当前输入拼成消息序列。"""
    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    if trimmed.summary:
        messages.append(
            {"role": "system", "content": f"【前情提要，仅供理解上下文】{trimmed.summary}"}
        )
    for turn in trimmed.recent:
        role = "assistant" if turn.get("role") == "interviewer" else "user"
        content = str(turn.get("content") or "").strip()
        if content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": user_content})
    return messages


def _render_transcript(turns: Sequence[dict[str, Any]]) -> str:
    lines: list[str] = []
    for turn in turns:
        speaker = "面试官" if turn.get("role") == "interviewer" else "候选人"
        content = str(turn.get("content") or "").strip()
        if content:
            lines.append(f"{speaker}：{content}")
    return "\n".join(lines)[:3000]
