"""Mock 模式：无 API Key、断网、额度耗尽时的兜底。

两条硬约束（docs/03 §3.4）：
1. Mock 输出**必须**带 ``degraded`` 标记，前端据此显示「演示模式」角标；
2. Mock 数据不得冒充真实模型输出，以免污染论文实验数据。
"""

from __future__ import annotations

import asyncio
import json
import random
from typing import AsyncIterator, Iterable

# 让 Mock 输出看起来像模型在逐字生成，而不是一次性刷屏
_MAX_PIECES = 40

# 结构化任务必须返回**符合契约的 JSON**，否则阶段二在无 Key 环境下整条链路是断的。
# 这里刻意让数据"看起来像真的但一眼能看出是演示"，避免被误当成真实结果。
_JSON_TASKS: dict[str, dict] = {
    "resume.parse": {
        "name": "演示候选人",
        "contact": "[手机号] / [邮箱]",
        "educations": [
            {
                "school": "演示大学",
                "degree": "本科",
                "major": "计算机科学与技术",
                "period": "2018.09-2022.06",
            }
        ],
        "skills": ["Java", "Python", "MySQL", "Redis", "Spring Boot"],
        "projects": [
            {
                "name": "智能面试系统（演示数据）",
                "role": "后端开发",
                "stack": ["Spring Boot", "FastAPI", "MySQL"],
                "highlights": ["实现会话状态机与 SSE 流式转发", "定义跨语言接口契约"],
            }
        ],
        "works": [],
    },
    "job.profile": {
        "job_name": "后端开发工程师（演示）",
        "duty_summary": "负责服务端接口设计与实现，保障系统稳定性与可扩展性。",
        "competencies": [
            {"name": "Java 并发与 JVM", "raw_weight": 5, "weight": 0.0, "focus": "并发安全、GC 调优", "expected_level": 4},
            {"name": "数据库设计与优化", "raw_weight": 4, "weight": 0.0, "focus": "索引、事务隔离级别", "expected_level": 4},
            {"name": "分布式系统", "raw_weight": 4, "weight": 0.0, "focus": "缓存一致性、幂等", "expected_level": 3},
            {"name": "接口设计能力", "raw_weight": 3, "weight": 0.0, "focus": "REST 语义、错误码", "expected_level": 3},
            {"name": "工程化与测试", "raw_weight": 3, "weight": 0.0, "focus": "单测、CI", "expected_level": 3},
        ],
        "pitfalls": ["只会背概念，说不出项目里的取舍", "把框架当能力，讲不清底层机制"],
    },
    "match": {
        "coverage": [
            {"competency": "Java 并发与 JVM", "level": "partial", "reason": "演示数据：简历提到 Spring Boot，未展开并发细节"},
            {"competency": "数据库设计与优化", "level": "good", "reason": "演示数据：有 MySQL 使用经历"},
            {"competency": "分布式系统", "level": "none", "reason": "演示数据：简历未出现相关证据"},
            {"competency": "接口设计能力", "level": "good", "reason": "演示数据：有接口契约定义经历"},
            {"competency": "工程化与测试", "level": "partial", "reason": "演示数据：缺少测试相关描述"},
        ],
        "gaps": ["缺少分布式与高并发场景的具体实践", "缺少可量化的性能优化结果"],
        "reason": "演示数据：整体与岗位部分契合，分布式能力证据不足。",
    },
}


def reply(task_type: str, messages: Iterable[dict[str, str]]) -> str:
    """按任务类型生成确定性的 Mock 文案或结构化数据。"""
    payload = _JSON_TASKS.get(task_type)
    if payload is not None:
        # 结构化任务必须回合法 JSON，否则 Mock 模式下阶段二链路直接断掉
        return json.dumps(payload, ensure_ascii=False, indent=None)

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
