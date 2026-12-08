"""阶段二接口：简历解析、岗位画像、人岗匹配。

接口契约见 ``docs/api/ai-service.yaml`` 中标 ``x-stage: 2`` 的三个端点。
本文件只做"协议转换 + 错误码映射"，业务逻辑都在 :mod:`app.resume` 与 :mod:`app.doc`。
"""

from __future__ import annotations

import base64
import binascii
from typing import Any

from fastapi import APIRouter, Depends, Request
from loguru import logger

from app.api.deps import require_internal_token
from app.doc.pipeline import DocParseError, collect_ocr_stats, parse_document
from app.errors import AppError, make_envelope
from app.llm.structured import StructuredOutputError
from app.models_base import ApiModel
from app.resume.extract import extract_profile, rule_based_fallback
from app.resume.job import build_job_profile
from app.resume.match import match_resume
from app.resume.schemas import JobProfile, ResumeProfile

router = APIRouter()


class ResumeParseRequest(ApiModel):
    """``fileName`` + ``contentBase64``（与契约一致，别名由基类自动生成）。"""

    file_name: str
    content_base64: str
    job_family: str | None = None


class JobProfileRequest(ApiModel):
    jdText: str  # noqa: N815 - 契约字段名，保持原样最直观


class MatchRequest(ApiModel):
    resume: ResumeProfile
    job_profile: JobProfile


@router.post("/ai/v1/resume/parse", summary="简历结构化解析", tags=["resume"])
async def resume_parse(
    request: Request,
    payload: ResumeParseRequest,
    _: None = Depends(require_internal_token),
) -> dict[str, Any]:
    trace_id = getattr(request.state, "trace_id", "-")

    data = _decode_base64(payload.content_base64)
    try:
        content = parse_document(payload.file_name, data)
    except DocParseError as exc:
        raise AppError(exc.code, str(exc)) from exc
    except RuntimeError as exc:
        # 依赖缺失（未装 pymupdf 等）或 PDF 完全无法解析
        raise AppError(1002, f"文档解析失败：{exc}") from exc

    warnings = list(content.parsed.warnings)
    try:
        outcome = await extract_profile(content)
        profile = outcome.profile
        warnings.extend(outcome.warnings)
    except StructuredOutputError as exc:
        logger.warning("简历结构化失败，降级为规则模板 trace={} reason={}", trace_id, exc)
        profile = rule_based_fallback(content.parsed.text)
        warnings.append(f"模型结构化失败，已降级为规则抽取：{exc}")

    body: dict[str, Any] = {
        "pipeline": content.parsed.pipeline,
        "pages": content.parsed.pages,
        "charCount": content.parsed.char_count,
        # 清洗后原文：前端要用它做"字段点击高亮原文"，也是 source_span 的坐标基准。
        # 只返回给本人，接口本身有内部令牌保护。
        "text": content.parsed.text,
        "warnings": warnings,
        "mask": content.mask.to_dict(),
        "ocr": collect_ocr_stats(content.parsed),
        **profile.model_dump(by_alias=True),
    }
    return make_envelope(0, "ok", body, trace_id)


@router.post("/ai/v1/job/profile", summary="岗位画像抽取", tags=["resume"])
async def job_profile(
    request: Request,
    payload: JobProfileRequest,
    _: None = Depends(require_internal_token),
) -> dict[str, Any]:
    trace_id = getattr(request.state, "trace_id", "-")
    jd_text = (payload.jdText or "").strip()
    if not jd_text:
        raise AppError(1001, "jdText 不能为空")

    try:
        outcome = await build_job_profile(jd_text)
    except StructuredOutputError as exc:
        raise AppError(4002, f"岗位画像输出无法解析：{exc}") from exc
    except ValueError as exc:
        raise AppError(1001, str(exc)) from exc

    body: dict[str, Any] = {
        **outcome.profile.model_dump(by_alias=True),
        "warnings": outcome.warnings,
    }
    return make_envelope(0, "ok", body, trace_id)


@router.post("/ai/v1/match", summary="人岗匹配打分", tags=["resume"])
async def match(
    request: Request,
    payload: MatchRequest,
    _: None = Depends(require_internal_token),
) -> dict[str, Any]:
    trace_id = getattr(request.state, "trace_id", "-")
    if not payload.job_profile.competencies:
        raise AppError(1001, "岗位没有能力项，无法匹配")

    try:
        result = await match_resume(payload.resume, payload.job_profile)
    except StructuredOutputError as exc:
        raise AppError(4002, f"匹配结果无法解析：{exc}") from exc
    except ValueError as exc:
        raise AppError(1001, str(exc)) from exc

    return make_envelope(0, "ok", result.model_dump(by_alias=True), trace_id)


def _decode_base64(raw: str) -> bytes:
    """解 base64，兼容前端直接粘贴的 data URL 前缀。"""
    if not raw:
        raise AppError(1001, "contentBase64 不能为空")
    text = raw.strip()
    if text.startswith("data:") and "," in text:
        text = text.split(",", 1)[1]
    try:
        return base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AppError(1001, f"contentBase64 不是合法的 base64：{exc}") from exc
