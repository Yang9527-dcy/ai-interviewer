"""两阶段评分 · 阶段一：要点抽取（FR-09 / 设计书 §6.8）。

为什么不在阶段一直接给分：**先让模型做"可验证的抽取"，再基于要素给分**，
能显著降低"凭印象打分"。阶段一的输出是阶段二的输入，也是报告里
"扣在哪里"那部分的事实依据。
"""

from __future__ import annotations

from loguru import logger

from app.llm.structured import complete_json, schema_hint
from app.scoring.schemas import PointExtraction

PROMPT_VERSION = "v1"

_SYSTEM = """你是面试作答分析器。你的任务**只是抽取事实**，不要打分。

要求：
1. 对照「参考要点」，判断候选人是否覆盖了每一项：
   - 覆盖 → 放进 hit_points（写要点原文，不要改写）
   - 未覆盖 → 放进 missed_points
2. evidence 必须从候选人回答中**逐字摘录**（原样复制，不要润色、不要合并），
   最多 3 条，用于支撑你的判断。
3. 如果回答与题目问的方向无关（问了 A 答了 B），把 off_topic 置为 true。
4. 只输出一个 JSON 对象，不要代码围栏与解释文字。
"""

_USER_TEMPLATE = """题目：{question}

参考要点：
{key_points}

候选人回答：
<<<
{answer}
>>>

输出 JSON 结构（字段名必须完全一致）：
{schema}"""


def build_messages(question: str, key_points: list[str], answer: str) -> list[dict[str, str]]:
    points = "\n".join(f"- {p}" for p in key_points) if key_points else "（本题没有给出参考要点）"
    user = _USER_TEMPLATE.format(
        question=question or "（未知题目）",
        key_points=points,
        answer=answer or "（空回答）",
        schema=schema_hint(PointExtraction),
    )
    return [{"role": "system", "content": _SYSTEM}, {"role": "user", "content": user}]


async def extract_points(question: str, key_points: list[str], answer: str) -> PointExtraction:
    """抽取命中/缺失要点与证据。"""
    result = await complete_json(
        build_messages(question, key_points, answer),
        schema=PointExtraction,
        task_type="score.points",
        temperature=0.2,
        max_tokens=800,
        prompt_version=PROMPT_VERSION,
    )
    logger.debug(
        "要点抽取 hit={} missed={} off_topic={}",
        len(result.hit_points),
        len(result.missed_points),
        result.off_topic,
    )
    return result
