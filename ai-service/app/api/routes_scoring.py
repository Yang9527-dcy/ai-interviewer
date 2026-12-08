"""阶段四接口：四维评分与报告（FR-09 / FR-10）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from app.api.deps import require_internal_token
from app.errors import AppError, make_envelope
from app.llm.structured import StructuredOutputError
from app.scoring.report import build_report
from app.scoring.schemas import ReportRequest, ScoreRequest
from app.scoring.score import score_answer

router = APIRouter()


@router.post("/ai/v1/score", summary="四维评分", tags=["scoring"])
async def score(
    request: Request,
    payload: ScoreRequest,
    _: None = Depends(require_internal_token),
) -> dict[str, Any]:
    trace_id = getattr(request.state, "trace_id", "-")
    if not (payload.answer or "").strip() and not (payload.question or "").strip():
        raise AppError(1001, "question 与 answer 不能同时为空")

    try:
        result = await score_answer(
            question=payload.question,
            answer=payload.answer,
            key_points=payload.key_points,
            question_id=payload.question_id,
            sample_times=payload.sample_times,
            tier=payload.tier,
        )
    except StructuredOutputError as exc:
        raise AppError(4002, f"评分输出无法解析：{exc}") from exc
    except ValueError as exc:
        raise AppError(1001, str(exc)) from exc

    return make_envelope(0, "ok", result.model_dump(by_alias=True), trace_id)


@router.post("/ai/v1/report", summary="面试报告", tags=["scoring"])
async def report(
    request: Request,
    payload: ReportRequest,
    _: None = Depends(require_internal_token),
) -> dict[str, Any]:
    trace_id = getattr(request.state, "trace_id", "-")
    if not payload.scores:
        raise AppError(1001, "scores 不能为空")

    try:
        result = await build_report(
            session_id=payload.session_id,
            scores=payload.scores,
            weights=payload.weights,
        )
    except ValueError as exc:
        raise AppError(1001, str(exc)) from exc

    return make_envelope(0, "ok", result.model_dump(by_alias=True), trace_id)
