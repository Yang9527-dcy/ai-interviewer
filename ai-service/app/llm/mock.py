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
    "question.generate": {
        "questions": [
            {
                "stem": "演示数据：解释一下 JVM 的分代回收，为什么需要新生代与老年代分开？",
                "level": "L1",
                "competency": "Java 并发与 JVM",
                "key_points": ["能说出对象朝生夕死的基本假设", "能说明复制算法在新生代的取舍", "能提到晋升与 Full GC 触发条件"],
                "scoring_focus": "概念准确性与边界条件",
                "suggested_seconds": 120,
            },
            {
                "stem": "演示数据：MySQL 索引为什么用 B+ 树而不是红黑树？",
                "level": "L1",
                "competency": "数据库设计与优化",
                "key_points": ["磁盘 IO 次数与树高的关系", "B+ 树叶子链表对范围查询的意义", "页大小与扇出的关系"],
                "scoring_focus": "能否从磁盘 IO 角度解释",
                "suggested_seconds": 120,
            },
            {
                "stem": "演示数据：说一下你理解的幂等性，接口重复提交时你会怎么处理？",
                "level": "L1",
                "competency": "接口设计能力",
                "key_points": ["幂等的定义与场景", "唯一键/令牌方案的取舍", "重试与去重的边界"],
                "scoring_focus": "概念与落地方案",
                "suggested_seconds": 150,
            },
            {
                "stem": "演示数据：在你做的智能面试系统里，会话状态机是怎么设计的？为什么不直接放内存？",
                "level": "L2",
                "competency": "分布式系统",
                "key_points": ["状态与迁移条件", "为什么用 Redis 持久化", "刷新/断线恢复如何处理"],
                "scoring_focus": "是否真的做过，讲得清取舍",
                "suggested_seconds": 180,
            },
            {
                "stem": "演示数据：SSE 流式转发时，如果中间层做了缓冲会发生什么？你怎么发现并解决的？",
                "level": "L2",
                "competency": "接口设计能力",
                "key_points": ["缓冲导致首 token 时延变大", "如何定位（看事件时间戳）", "关闭缓冲的具体手段"],
                "scoring_focus": "排错过程是否真实",
                "suggested_seconds": 180,
            },
            {
                "stem": "演示数据：你的接口契约是怎么和前端对齐的？如果对方改了字段没通知你怎么办？",
                "level": "L2",
                "competency": "工程化与测试",
                "key_points": ["契约先行与版本管理", "生成客户端/校验", "如何发现漂移"],
                "scoring_focus": "工程习惯",
                "suggested_seconds": 150,
            },
            {
                "stem": "演示数据：如果面试并发从 5 涨到 500，你的系统最先撑不住的是哪一层？怎么改？",
                "level": "L3",
                "competency": "分布式系统",
                "key_points": ["定位瓶颈（DB 连接/模型配额）", "限流与排队策略", "降级方案"],
                "scoring_focus": "是否有定量与取舍",
                "suggested_seconds": 240,
            },
            {
                "stem": "演示数据：让你重新设计评分模块，你会怎么保证同一份作答两次评分不漂移？",
                "level": "L3",
                "competency": "工程化与测试",
                "key_points": ["温度与多次采样", "结构化输出与证据强制", "分数校准与回归测试"],
                "scoring_focus": "对不确定性的处理思路",
                "suggested_seconds": 240,
            },
            {
                "stem": "演示数据：解释一下 TCP 三次握手为什么不是两次？",
                "level": "L1",
                "competency": "分布式系统",
                "key_points": ["确认双方收发能力", "防止历史连接请求造成误判", "序列号同步"],
                "scoring_focus": "对连接建立语义的理解",
                "suggested_seconds": 120,
            },
            {
                "stem": "演示数据：你在项目里怎么做接口鉴权与越权防护？",
                "level": "L2",
                "competency": "接口设计能力",
                "key_points": ["令牌与身份校验", "资源归属校验", "统一错误码不泄露信息"],
                "scoring_focus": "安全边界是否讲清楚",
                "suggested_seconds": 180,
            },
            {
                "stem": "演示数据：数据库慢查询你是怎么定位和优化的？",
                "level": "L2",
                "competency": "数据库设计与优化",
                "key_points": ["慢日志与执行计划", "索引与回表代价", "改写 SQL 或调整模型"],
                "scoring_focus": "是否有真实排查路径",
                "suggested_seconds": 180,
            },
            {
                "stem": "演示数据：如果面试流量突增十倍，缓存与数据库如何配合？",
                "level": "L3",
                "competency": "分布式系统",
                "key_points": ["缓存穿透/击穿/雪崩", "读写分离与限流", "降级与容量评估"],
                "scoring_focus": "是否有分层与取舍",
                "suggested_seconds": 240,
            },
        ]
    },
    "followup": {
        "should_followup": True,
        "type": "deepen",
        "question": "演示数据：你刚说用了 Redis 存会话状态，为什么不用数据库？两者在刷新恢复场景下的差别是什么？",
        "reason": "演示数据：提到 Redis 但没展开选型理由",
        "answer_quality": 2.5,
    },
    "score.points": {
        "hit_points": ["演示数据：提到状态持久化"],
        "missed_points": ["演示数据：未展开取舍", "演示数据：未提边界条件"],
        "evidence": ["演示数据：用了 Redis"],
        "off_topic": False,
    },
    "score": {
        "dimensions": {
            "knowledge": {"score": 3.5, "evidence": [], "reason": "演示数据：概念基本正确，但未指出边界条件"},
            "logic": {"score": 3.0, "evidence": [], "reason": "演示数据：有分点但因果链不完整"},
            "fit": {"score": 3.5, "evidence": [], "reason": "演示数据：部分契合岗位要求"},
            "expression": {"score": 4.0, "evidence": [], "reason": "演示数据：表达清楚，个别术语可更规范"},
        },
        "key_points_hit": ["演示数据：提到状态持久化"],
        "key_points_missed": ["演示数据：未展开取舍"],
        "suggestions": ["演示数据：补充具体取舍与量化结果", "演示数据：说明方案的失效场景"],
        "confidence": "medium",
    },
    "report": {
        "total_score": 3.4,
        "dimensions": {"knowledge": 3.5, "logic": 3.0, "fit": 3.5, "expression": 4.0},
        "strengths": ["演示数据：表达规范性相对突出（4.0/5）"],
        "weaknesses": ["演示数据：逻辑结构是最需要改进的维度（3.0/5）"],
        "suggestions": ["演示数据：回答前先列结构", "演示数据：补充边界条件讨论"],
        "summary": "演示数据：整体处于中等偏上水平，表达清晰但逻辑链条与取舍分析还有提升空间。",
        "weights": {"knowledge": 0.3, "logic": 0.25, "fit": 0.35, "expression": 0.1},
        "score_stddev": 0.42,
        "collapsed": False,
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
