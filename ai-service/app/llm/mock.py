"""Mock 模式：无 API Key、断网、额度耗尽时的兜底。

两条硬约束（docs/03 §3.4）：
1. Mock 输出**必须**带 ``degraded`` 标记，前端据此显示「演示模式」角标；
2. Mock 数据不得冒充真实模型输出，以免污染论文实验数据。
"""

from __future__ import annotations

import asyncio
import random
from typing import AsyncIterator, Iterable

# 让 Mock 输出看起来像模型在逐字生成，而不是一次性刷屏
_MAX_PIECES = 40


def reply(task_type: str, messages: Iterable[dict[str, str]]) -> str:
    """按任务类型生成确定性的 Mock 文案。"""
    last_user = ""
    for msg in messages:
        if msg.get("role") == "user":
            last_user = str(msg.get("content", ""))
    last_user = last_user.strip()

    if task_type == "ping":
        return "pong"

    if task_type == "echo":
        head = f"收到：{last_user[:60]}" if last_user else "收到空消息"
        return (
            f"{head}。\n\n"
            "当前为 Mock 演示模式：未配置云端 API Key，"
            "这段文字由本地生成，仅用于验证「浏览器 → Spring Boot → FastAPI → 流式返回」这条链路是否打通。\n"
            "配置 LLM_PRIMARY_API_KEY 后即切换为真实模型。"
        )

    return f"[Mock:{task_type}] 已收到请求，共 {len(last_user)} 字。未配置 API Key 时仅做链路验证。"


def _split(text: str) -> list[str]:
    """把文本切成 1~3 字的小片，模拟 token 流。片数过多时按比例合并。"""
    if not text:
        return []
    step = max(1, len(text) // _MAX_PIECES)
    return [text[i : i + step] for i in range(0, len(text), step)]


async def stream(text: str, latency_ms: int) -> AsyncIterator[str]:
    """逐片吐出文本，总时长控制在 0.6~1.6 秒，避免把自检拖太久。"""
    pieces = _split(text)
    if not pieces:
        return
    delay_ms = max(8, min(latency_ms, 1600 // len(pieces)))
    for piece in pieces:
        await asyncio.sleep(delay_ms / 1000)
        yield piece


def jitter(ms: int, ratio: float = 0.2) -> int:
    """给模拟时延加抖动，避免自检脚本量出“过于完美”的数字。"""
    if ratio <= 0:
        return ms
    low = int(ms * (1 - ratio))
    high = int(ms * (1 + ratio))
    return random.randint(max(1, low), max(1, high))
