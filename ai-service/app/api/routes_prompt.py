"""提示词管理接口（FR-13）。

这些端点只对内网开放（同样要内部令牌）：
- ``POST /ai/v1/prompt/reload``  后端激活版本后推送全量生效提示词；
- ``GET  /ai/v1/prompts``        查看当前内存里的提示词快照，便于排错。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from app.api.deps import require_internal_token
from app.errors import AppError, make_envelope
from app.llm.prompt_store import store
from app.models_base import ApiModel

router = APIRouter()


class ReloadRequest(ApiModel):
    prompts: list[dict] = []


@router.post("/ai/v1/prompt/reload", summary="热更新提示词", tags=["prompt"])
async def reload_prompts(
    request: Request,
    payload: ReloadRequest,
    _: None = Depends(require_internal_token),
) -> dict[str, Any]:
    trace_id = getattr(request.state, "trace_id", "-")
    count = store.reload(payload.prompts or [])
    if count == 0 and payload.prompts:
        raise AppError(1001, "没有任何有效的提示词条目（code 与 content 都不能为空）")
    return make_envelope(0, "ok", {"applied": count, "entries": store.snapshot()}, trace_id)


@router.get("/ai/v1/prompts", summary="查看生效提示词快照", tags=["prompt"])
async def list_prompts(
    request: Request,
    _: None = Depends(require_internal_token),
) -> dict[str, Any]:
    trace_id = getattr(request.state, "trace_id", "-")
    return make_envelope(0, "ok", {"entries": store.snapshot()}, trace_id)
