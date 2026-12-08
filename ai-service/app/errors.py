"""统一响应体与错误码。

约定（设计书 §8.1）：
    {"code": 0, "message": "ok", "data": {...}, "traceId": "..."}
错误码段：1xxx 参数 / 2xxx 鉴权 / 3xxx 业务规则 / 4xxx 模型服务 / 5xxx 系统。
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from loguru import logger

from app.config import settings

# 错误码 -> (HTTP 状态码, 默认文案)
ERROR_TABLE: dict[int, tuple[int, str]] = {
    1001: (400, "参数校验失败"),
    1002: (400, "不支持的文件格式"),
    2001: (401, "内部令牌缺失或无效"),
    3001: (409, "当前状态不允许该操作"),
    3002: (429, "日用量上限已触达"),
    4001: (502, "模型供应商不可用"),
    4002: (502, "模型输出无法解析"),
    4003: (504, "模型调用超时"),
    5001: (500, "系统内部错误"),
    5002: (501, "该能力尚未实现"),
}


class AppError(Exception):
    """业务异常。抛出后由统一处理器转成响应体。"""

    def __init__(self, code: int, message: str | None = None, *, data: Any = None) -> None:
        default_status, default_message = ERROR_TABLE.get(code, (500, "未知错误"))
        self.code = code
        self.status_code = default_status
        self.message = message or default_message
        self.data = data
        super().__init__(self.message)


def make_envelope(code: int = 0, message: str = "ok", data: Any = None, trace_id: str | None = None) -> dict[str, Any]:
    """统一响应体。

    ``degraded`` 是全局降级标记：Mock 模式下为 true，前端据此显示「演示模式」角标。
    它不替代 SSE 的 ``degraded`` 事件——后者表示单次调用主备切换/模型不可用。
    """
    return {
        "code": code,
        "message": message,
        "data": data if data is not None else {},
        "traceId": trace_id or "-",
        "degraded": settings.is_mock,
    }


def _trace_id(request: Request) -> str:
    return getattr(request.state, "trace_id", "-")


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:  # noqa: ANN001
        if exc.status_code >= 500:
            logger.error("AppError code={} msg={} trace={}", exc.code, exc.message, _trace_id(request))
        else:
            logger.warning("AppError code={} msg={} trace={}", exc.code, exc.message, _trace_id(request))
        return JSONResponse(
            status_code=exc.status_code,
            content=make_envelope(exc.code, exc.message, exc.data, _trace_id(request)),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:  # noqa: ANN001
        detail = "; ".join(f"{'.'.join(str(p) for p in e.get('loc', []))}: {e.get('msg', '')}" for e in exc.errors()[:5])
        logger.warning("参数校验失败 trace={} detail={}", _trace_id(request), detail)
        return JSONResponse(
            status_code=400,
            content=make_envelope(1001, f"参数校验失败：{detail}", None, _trace_id(request)),
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:  # noqa: ANN001
        logger.exception("未处理异常 trace={}", _trace_id(request))
        return JSONResponse(
            status_code=500,
            content=make_envelope(5001, "系统内部错误", None, _trace_id(request)),
        )


def new_trace_id() -> str:
    return uuid.uuid4().hex[:16]
