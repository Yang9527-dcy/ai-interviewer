"""路由汇总。

阶段一实现：``/health``、``/ai/v1/ping``、``/ai/v1/echo-stream``。
其余契约接口先挂占位，统一返回 ``5002 尚未实现``——这样契约是真实存在的，
联调方不会因为“404 还是 501”而猜。
"""

from __future__ import annotations

import json
import time
from typing import Any, Callable, Coroutine

import httpx
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from loguru import logger
from sse_starlette.sse import EventSourceResponse

from app.api.deps import require_internal_token
from app.api.schemas import EchoStreamRequest, PingRequest
from app.config import settings
from app.errors import AppError, make_envelope
from app.llm.gateway import LLMUnavailable, gateway

router = APIRouter()


# --------------------------------------------------------------------- 探活
@router.get("/health", summary="就绪判据", tags=["probe"])
async def health() -> JSONResponse:
    """扁平结构（不使用统一响应体），供 compose healthcheck 与 smoke_test 直接判定。"""
    deps: dict[str, str] = {
        "llm": "mock" if settings.is_mock else "ok",
        "qdrant": await _probe_qdrant(),
        "embedding": "ok" if settings.embedding_api_key.strip() else "disabled",
    }
    # 阶段一只有 llm 是必需依赖；qdrant / embedding 缺失只降级，不判失败
    required_ok = deps["llm"] in {"ok", "mock"}
    optional_ok = deps["qdrant"] != "unreachable"
    status = "ok" if required_ok and optional_ok else ("degraded" if required_ok else "down")
    body: dict[str, Any] = {
        "status": status,
        "service": "ai-service",
        "version": settings.app_version,
        "llm": settings.provider,
        "deps": deps,
    }
    return JSONResponse(status_code=200 if required_ok else 503, content=body)


async def _probe_qdrant() -> str:
    """Qdrant 未配置时返回 disabled；配了则做一次 0.8s 超时的轻量探测。"""
    url = settings.qdrant_url.strip()
    if not url:
        return "disabled"
    try:
        async with httpx.AsyncClient(timeout=0.8) as client:
            resp = await client.get(f"{url.rstrip('/')}/collections")
        return "ok" if resp.status_code == 200 else "unreachable"
    except Exception:  # noqa: BLE001 - 探测失败不影响主链路
        return "unreachable"


# ------------------------------------------------------------------ 链路自检
@router.post("/ai/v1/ping", summary="内部令牌与模型连通性自检", tags=["probe"])
async def ping(
    request: Request,
    payload: PingRequest | None = None,
    _: None = Depends(require_internal_token),
) -> dict[str, Any]:
    trace_id = getattr(request.state, "trace_id", "-")
    echo = (payload.echo if payload else None) or "ping"
    started = time.perf_counter()
    try:
        reply = await gateway.complete(
            [
                {"role": "system", "content": "你是连通性自检助手，只回一个词。"},
                {"role": "user", "content": echo},
            ],
            task_type="ping",
            temperature=0.0,
            max_tokens=16,
        )
    except LLMUnavailable as exc:
        raise AppError(4001, f"模型供应商不可用：{exc}") from exc

    return make_envelope(
        0,
        "ok",
        {
            "pong": True,
            "provider": gateway.kind,
            "model": gateway.primary_model,
            "latencyMs": int((time.perf_counter() - started) * 1000),
            "reply": reply[:200],
        },
        trace_id,
    )


@router.post("/ai/v1/echo-stream", summary="流式链路自检（SSE）", tags=["probe"])
async def echo_stream(
    request: Request,
    payload: EchoStreamRequest,
    _: None = Depends(require_internal_token),
) -> EventSourceResponse:
    trace_id = getattr(request.state, "trace_id", "-")
    text = payload.text.strip()
    if not text:
        raise AppError(1001, "text 不能为空")

    async def event_gen():
        yield {
            "event": "meta",
            "data": json.dumps(
                {"traceId": trace_id, "provider": gateway.kind, "taskType": payload.task_type},
                ensure_ascii=False,
            ),
        }
        messages = [
            {"role": "system", "content": "你是链路自检用的回显助手，请用中文简短回应，不要超过 120 字。"},
            {"role": "user", "content": text},
        ]
        started = time.perf_counter()
        first_token_ms: int | None = None
        try:
            async for piece in gateway.stream_chat(messages, task_type="echo", temperature=0.2):
                if first_token_ms is None:
                    first_token_ms = int((time.perf_counter() - started) * 1000)
                yield {"event": "token", "data": json.dumps({"t": piece}, ensure_ascii=False)}
        except LLMUnavailable as exc:
            logger.warning("流式链路降级 trace={} reason={}", trace_id, exc)
            yield {
                "event": "degraded",
                "data": json.dumps(
                    {"reason": "llm_unavailable", "message": str(exc), "step": "during_stream"},
                    ensure_ascii=False,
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
            "data": json.dumps(
                {"reason": "turn_end", "firstTokenMs": first_token_ms},
                ensure_ascii=False,
            ),
        }

    return EventSourceResponse(event_gen(), ping=15)


# ------------------------------------------------------------- 未实现占位
_STUBS: list[tuple[str, str, int]] = [
    ("/ai/v1/resume/parse", "简历结构化解析", 2),
    ("/ai/v1/job/profile", "岗位画像抽取", 2),
    ("/ai/v1/match", "人岗匹配打分", 2),
    ("/ai/v1/question/generate", "分层题库生成", 3),
    ("/ai/v1/interview/chat-stream", "多轮对话与追问", 3),
    ("/ai/v1/interview/followup", "追问判定", 3),
    ("/ai/v1/score", "四维评分", 4),
    ("/ai/v1/report", "报告生成", 4),
    ("/ai/v1/kb/index", "知识库索引", 5),
    ("/ai/v1/kb/search", "知识库检索", 5),
]


def _make_stub(name: str, stage: int) -> Callable[[Request], Coroutine[Any, Any, None]]:
    async def _stub(request: Request) -> None:
        raise AppError(5002, f"「{name}」计划在阶段{stage}实现，当前版本尚未提供")

    _stub.__name__ = f"stub_{name}"
    return _stub


for _path, _name, _stage in _STUBS:
    router.add_api_route(
        _path,
        _make_stub(_name, _stage),
        methods=["POST"],
        dependencies=[Depends(require_internal_token)],
        include_in_schema=False,
    )
