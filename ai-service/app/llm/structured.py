"""结构化输出保障（设计书 §6.6）。

四个环节依次尝试，任一成功即返回：
    直接解析 → 携带解析错误重试一次 → 仍失败则抛 :class:`StructuredOutputError`
    由调用方决定是否降级为规则模板。

为什么把错误信息喂回模型：模型看到 "educations.0.degree: Field required"
这类具体报错后，第二次成功率明显更高，比单纯重试有效。
"""

from __future__ import annotations

from typing import Any, Sequence, TypeVar

from loguru import logger
from pydantic import BaseModel, ValidationError

from app.errors import AppError
from app.llm.gateway import LLMUnavailable, gateway
from app.llm.json_utils import JsonParseError, loads_tolerant, summarize_validation_error

T = TypeVar("T", bound=BaseModel)

MAX_ATTEMPTS = 2


class StructuredOutputError(Exception):
    """模型输出无法转成目标结构。"""


async def complete_json(
    messages: Sequence[dict[str, Any]],
    *,
    schema: type[T],
    task_type: str,
    temperature: float = 0.2,
    max_tokens: int | None = 1500,
    prompt_version: str = "v1",
) -> T:
    """调用模型并返回校验通过的 pydantic 对象。"""
    conversation = list(messages)
    last_error = ""

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            raw = await gateway.complete(
                conversation,
                task_type=task_type,
                temperature=temperature,
                max_tokens=max_tokens,
                prompt_version=prompt_version,
            )
        except LLMUnavailable as exc:
            raise AppError(4001, f"模型服务不可用：{exc}") from exc

        try:
            payload = loads_tolerant(raw)
            return schema.model_validate(payload)
        except (JsonParseError, ValidationError) as exc:
            last_error = (
                summarize_validation_error(exc) if isinstance(exc, ValidationError) else str(exc)
            )
            logger.warning(
                "结构化输出失败 task={} attempt={}/{} reason={}",
                task_type,
                attempt,
                MAX_ATTEMPTS,
                last_error,
            )
            if attempt < MAX_ATTEMPTS:
                conversation = list(messages) + [
                    {"role": "assistant", "content": raw},
                    {
                        "role": "user",
                        "content": (
                            "上面的输出不符合要求："
                            f"{last_error}。\n"
                            "请只输出一个合法的 JSON 对象，不要代码围栏、不要解释、不要尾逗号，"
                            "字段名与结构必须严格符合前面给出的 JSON Schema。"
                        ),
                    },
                ]

    raise StructuredOutputError(last_error or "模型输出无法解析")


def schema_hint(schema: type[BaseModel]) -> str:
    """把 pydantic 模型压成可读的 JSON Schema 片段，拼进提示词。"""
    import json

    return json.dumps(schema.model_json_schema(), ensure_ascii=False, indent=2)
