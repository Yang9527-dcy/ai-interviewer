"""阶段三接口：题库生成、多轮对话（SSE）、追问判定。

契约见 ``docs/api/ai-service.yaml`` 中标 ``x-stage: 3`` 的三个端点。
这里只做协议转换；业务规则在 :mod:`app.interview`。
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Request
from loguru import logger
from sse_starlette.sse import EventSourceResponse

from app.api.deps import require_internal_token
from app.config import settings
from app.errors import AppError, make_envelope
from app.interview.context import build_messages, trim, update_summary
from app.interview.followup import MAX_DEPTH, decide_followup
from app.interview.question import MAX_QUESTIONS, MIN_QUESTIONS, generate_questions
from app.llm.gateway import LLMUnavailable, gateway
from app.llm.structured import StructuredOutputError
from app.models_base import ApiModel
from app.resume.schemas import JobProfile, ResumeProfile

router = APIRouter()

_INTERVIEWER_SYSTEM = """你是资深技术面试官，正在进行一场结构化技术面试。

行为准则：
1. 先用一两句话回应候选人的回答（自然、克制，不要刻意夸奖也不要贬低）。
2. 如果需要追问，就直接提出追问；否则过渡到下一题。
3. 中文提问，问题要具体、可回答，一次只问一件事。
4. 不透露评分标准与分数，不做人格评价，不输出"通过/淘汰"结论。
5. 语气专业、中性，不使用夸张的肯定语。
"""


# ------------------------------------------------------------------ 请求模型

class QuestionGenerateRequest(ApiModel):
    job_profile: JobProfile
    resume: ResumeProfile
    scene: str = "screening"
    question_count: int = 8
    # RAG 检索到的知识片段（已编号 [K1]…）。为空时行为与关闭 RAG 完全一致，
    # 这是 E1「RAG 开/关对比实验」能只改一个变量的前提。
    knowledge_context: str = ""


class FollowupRequest(ApiModel):
    question_id: str = ""
    question_stem: str = ""
    competency: str = ""
    answer: str
    key_points: list[str] = []
    followup_depth: int = 0
    asked_followups: list[str] = []
    previous_types: list[str] = []


class _Turn(ApiModel):
    question_id: str = ""
    answer: str = ""
    is_followup: bool = False


class _TurnItem(ApiModel):
    role: str = "candidate"
    content: str = ""


class _Context(ApiModel):
    recent_turns: list[_TurnItem] = []
    summary: str = ""


class ChatStreamRequest(ApiModel):
    session_id: str
    turn: _Turn
    context: _Context | None = None
    question_stem: str = ""
    competency: str = ""


# ---------------------------------------------------------------- 题库生成

@router.post("/ai/v1/question/generate", summary="分层题库生成", tags=["interview"])
async def question_generate(
    request: Request,
    payload: QuestionGenerateRequest,
    _: None = Depends(require_internal_token),
) -> dict[str, Any]:
    trace_id = getattr(request.state, "trace_id", "-")

    if not payload.job_profile.competencies:
        raise AppError(1001, "岗位没有能力项，无法生成题目")
    if not (MIN_QUESTIONS <= payload.question_count <= MAX_QUESTIONS):
        raise AppError(1001, f"questionCount 需在 {MIN_QUESTIONS}~{MAX_QUESTIONS} 之间")

    try:
        outcome = await generate_questions(
            payload.job_profile,
            payload.resume,
            scene=payload.scene,
            question_count=payload.question_count,
            knowledge_context=payload.knowledge_context,
        )
    except StructuredOutputError as exc:
        raise AppError(4002, f"题库生成输出无法解析：{exc}") from exc
    except ValueError as exc:
        raise AppError(1001, str(exc)) from exc

    body = {
        "questions": [q.model_dump(by_alias=True) for q in outcome.questions],
        "warnings": outcome.warnings,
        "duplicateRate": outcome.duplicate_rate,
        "distribution": outcome.distribution,
    }
    return make_envelope(0, "ok", body, trace_id)


# ---------------------------------------------------------------- 追问判定

@router.post("/ai/v1/interview/followup", summary="追问判定", tags=["interview"])
async def followup(
    request: Request,
    payload: FollowupRequest,
    _: None = Depends(require_internal_token),
) -> dict[str, Any]:
    trace_id = getattr(request.state, "trace_id", "-")
    if not payload.answer or not payload.answer.strip():
        raise AppError(1001, "answer 不能为空")
    if payload.followup_depth > MAX_DEPTH:
        raise AppError(1001, f"followupDepth 超出上限 {MAX_DEPTH}")

    try:
        outcome = await decide_followup(
            question_stem=payload.question_stem,
            competency=payload.competency,
            key_points=payload.key_points,
            answer=payload.answer,
            asked=payload.asked_followups,
            previous_types=payload.previous_types,
            depth=payload.followup_depth,
        )
    except StructuredOutputError as exc:
        raise AppError(4002, f"追问判定输出无法解析：{exc}") from exc

    body = {
        **outcome.decision.model_dump(by_alias=True),
        "signals": outcome.signals,
        "forcedStop": outcome.forced_stop or None,
    }
    return make_envelope(0, "ok", body, trace_id)


# ------------------------------------------------------------ 多轮对话（SSE）

@router.post("/ai/v1/interview/chat-stream", summary="多轮对话与追问（SSE）", tags=["interview"])
async def chat_stream(
    request: Request,
    payload: ChatStreamRequest,
    _: None = Depends(require_internal_token),
) -> EventSourceResponse:
    trace_id = getattr(request.state, "trace_id", "-")

    async def event_gen():
        yield {
            "event": "meta",
            "data": json.dumps(
                {
                    "traceId": trace_id,
                    "provider": gateway.kind,
                    "sessionId": payload.session_id,
                    "degraded": settings.is_mock,
                },
                ensure_ascii=False,
            ),
        }

        context = payload.context or _Context()
        trimmed = trim([t.model_dump() for t in context.recent_turns])
        trimmed.summary = context.summary

        # 更早的轮次压缩成提要：失败不阻塞面试（沿用旧提要）
        if context.summary or context.recent_turns:
            try:
                refreshed = await update_summary(trimmed.dropped, context.summary)
                if refreshed:
                    trimmed.summary = refreshed
            except Exception as exc:  # noqa: BLE001 - 提要失败不得中断面试
                logger.warning("前情提要更新异常，忽略：{}", exc)

        user_content = _compose_user_content(payload)
        messages = build_messages(
            system_prompt=_INTERVIEWER_SYSTEM, trimmed=trimmed, user_content=user_content
        )

        started_tokens = 0
        try:
            async for piece in gateway.stream_chat(
                messages, task_type="interview.chat", temperature=0.7, prompt_version="v1"
            ):
                started_tokens += 1
                yield {"event": "token", "data": json.dumps({"t": piece}, ensure_ascii=False)}
        except LLMUnavailable as exc:
            logger.warning("对话流降级 trace={} reason={}", trace_id, exc)
            yield {
                "event": "degraded",
                "data": json.dumps(
                    {"reason": "llm_unavailable", "message": str(exc)}, ensure_ascii=False
                ),
            }
        except AppError as exc:
            yield {
                "event": "error",
                "data": json.dumps({"code": exc.code, "message": exc.message}, ensure_ascii=False),
            }
            return

        yield {
            "event": "done",
            "data": json.dumps({"reason": "turn_end", "chunks": started_tokens}, ensure_ascii=False),
        }

    return EventSourceResponse(event_gen(), ping=15)


def _compose_user_content(payload: ChatStreamRequest) -> str:
    """把"候选人这轮说了什么"整理成给模型的一条用户消息。"""
    answer = (payload.turn.answer or "").strip()
    parts = []
    if payload.question_stem:
        parts.append(f"当前题目：{payload.question_stem}")
    if payload.competency:
        parts.append(f"考察能力项：{payload.competency}")
    kind = "追问回答" if payload.turn.is_followup else "本题回答"
    parts.append(f"候选人{kind}：\n{answer if answer else '（未作答）'}")
    parts.append("请以面试官身份回应，并在必要时继续追问或过渡到下一题。")
    return "\n\n".join(parts)
