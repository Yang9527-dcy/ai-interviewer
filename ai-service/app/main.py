"""FastAPI 应用入口。

启动不做任何外部依赖检查——**没有 Key、没有 Qdrant 也必须能起来**（docs/03 §1.1 条件 3）。
真实依赖状态通过 ``/health`` 暴露，由编排层与自检脚本判定。
"""

from __future__ import annotations

import sys

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from app.api.routes import router
from app.api.routes_interview import router as interview_router
from app.api.routes_kb import router as kb_router
from app.api.routes_prompt import router as prompt_router
from app.api.routes_resume import router as resume_router
from app.api.routes_scoring import router as scoring_router
from app.config import settings
from app.errors import new_trace_id, register_exception_handlers


def _configure_logging() -> None:
    logger.remove()
    logger.add(
        sys.stdout,
        level=settings.log_level.upper(),
        enqueue=False,
        backtrace=False,
        diagnose=False,
        format="<green>{time:HH:mm:ss.SSS}</green> | <level>{level: <7}</level> | "
        "<cyan>{extra[trace]}</cyan> | {message}",
    )
    logger.configure(extra={"trace": "-"})


def create_app() -> FastAPI:
    _configure_logging()

    app = FastAPI(
        title="智能面试系统 · 模型服务",
        version=settings.app_version,
        docs_url="/docs",
        openapi_url="/openapi.json",
        description="接口契约见仓库 docs/api/ai-service.yaml。",
    )

    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Trace-Id"],
    )

    @app.middleware("http")
    async def trace_middleware(request: Request, call_next):  # noqa: ANN001
        trace_id = request.headers.get("X-Trace-Id") or new_trace_id()
        request.state.trace_id = trace_id
        with logger.contextualize(trace=trace_id):
            response = await call_next(request)
        response.headers["X-Trace-Id"] = trace_id
        return response

    register_exception_handlers(app)
    app.include_router(router)
    app.include_router(resume_router)
    app.include_router(interview_router)
    app.include_router(scoring_router)
    app.include_router(kb_router)
    app.include_router(prompt_router)

    if settings.is_mock:
        logger.warning(
            "LLM 进入 Mock 演示模式（未配置 LLM_PRIMARY_API_KEY）。"
            "全部接口可用，但输出为本地生成，不得用于评测数据。"
        )
    else:
        logger.info("LLM 真实模式，供应商数量={} 主模型={}", len(settings.providers()), settings.llm_primary_model)
    logger.info("模型服务已就绪 env={} internal_token={}", settings.app_env, "已配置" if settings.internal_token else "未配置（跳过校验）")

    return app


app = create_app()
