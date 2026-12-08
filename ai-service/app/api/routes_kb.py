"""阶段五接口：知识库索引与检索（FR-11）。"""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Depends, Request
from loguru import logger

from app.api.deps import require_internal_token
from app.errors import AppError, make_envelope
from app.models_base import ApiModel
from app.rag import store
from app.rag.embed import embed_texts, is_mock
from app.rag.schemas import ChunkInfo, IndexResult
from app.rag.search import hybrid_search
from app.rag.split import split_document

router = APIRouter()

MAX_INDEX_CHARS = 200_000


class IndexRequest(ApiModel):
    doc_id: int
    job_id: int
    raw_text: str = ""
    doc_title: str = ""


class SearchRequestBody(ApiModel):
    query: str = ""
    job_id: int
    top_k: int = 4


@router.post("/ai/v1/kb/index", summary="知识文档切片与向量化", tags=["kb"])
async def kb_index(
    request: Request,
    payload: IndexRequest,
    _: None = Depends(require_internal_token),
) -> dict[str, Any]:
    """同步索引。

    <p>为什么先做同步：单篇文档（≤200k 字）在本机切分+向量化通常在秒级，
    异步任务状态机的复杂度应当由并发上传的真实需求来驱动，而不是提前引入。
    若后续需要批量导入，再按设计书 §8.3 的任务接口改造。</p>
    """
    trace_id = getattr(request.state, "trace_id", "-")
    text = (payload.raw_text or "").strip()
    if not text:
        raise AppError(1001, "raw_text 不能为空")

    warnings: list[str] = []
    if len(text) > MAX_INDEX_CHARS:
        text = text[:MAX_INDEX_CHARS]
        warnings.append(f"文档超过 {MAX_INDEX_CHARS} 字，已截断索引（原文仍完整保存在 MySQL）")

    started = time.perf_counter()
    chunks = split_document(text, doc_id=payload.doc_id, job_id=payload.job_id, title=payload.doc_title)
    if not chunks:
        raise AppError(1001, "文档切分后没有任何片段")

    try:
        await store.delete_by_doc(payload.doc_id)
    except store.VectorStoreUnavailable as exc:
        raise AppError(4001, f"向量库不可用：{exc}") from exc

    try:
        vectors = await embed_texts([chunk.text for chunk in chunks])
        written = await store.upsert_chunks(chunks, vectors)
    except store.VectorStoreUnavailable as exc:
        raise AppError(4001, f"向量库不可用：{exc}") from exc
    except Exception as exc:  # noqa: BLE001
        raise AppError(4001, f"向量化或写入失败：{exc}") from exc

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    if is_mock():
        warnings.append("向量化处于 Mock 模式（未配置 EMBEDDING_API_KEY），本次索引不可用于真实检索评测")
    if elapsed_ms > 60_000:
        warnings.append(f"索引耗时 {elapsed_ms}ms，超过 60s/篇 的目标")

    logger.info(
        "知识库索引完成 docId={} jobId={} chunks={} 耗时={}ms",
        payload.doc_id, payload.job_id, written, elapsed_ms,
    )

    result = IndexResult(
        doc_id=payload.doc_id,
        job_id=payload.job_id,
        chunk_count=len(chunks),
        embedded=written,
        skipped=len(chunks) - written,
        warnings=warnings,
        # 回传切片内容：后端把它落进 knowledge_chunk，Qdrant 仅作可重建索引
        chunks=[
            ChunkInfo(
                point_id=chunk.point_id,
                section_id=chunk.section_id,
                section_title=chunk.section_title,
                chunk_index=chunk.chunk_index,
                type=chunk.type,
                text=chunk.text,
                char_count=chunk.char_count,
            )
            for chunk in chunks
        ],
    )
    return make_envelope(0, "ok", {**result.model_dump(by_alias=True), "elapsedMs": elapsed_ms}, trace_id)


@router.post("/ai/v1/kb/search", summary="混合检索 + 重排 + 上下文组装", tags=["kb"])
async def kb_search(
    request: Request,
    payload: SearchRequestBody,
    _: None = Depends(require_internal_token),
) -> dict[str, Any]:
    trace_id = getattr(request.state, "trace_id", "-")
    query = (payload.query or "").strip()
    if not query:
        raise AppError(1001, "query 不能为空")

    started = time.perf_counter()
    result = await hybrid_search(query, job_id=payload.job_id, top_k=max(1, min(8, payload.top_k)))
    elapsed_ms = int((time.perf_counter() - started) * 1000)

    if elapsed_ms > 300:
        result.warnings.append(f"检索耗时 {elapsed_ms}ms，超过 300ms 目标（向量库未预热或片段过多）")

    body = {**result.model_dump(by_alias=True), "elapsedMs": elapsed_ms}
    return make_envelope(0, "ok", body, trace_id)
