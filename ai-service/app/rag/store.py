"""Qdrant 封装（设计书 §6.4）。

**使用原则：向量库只作可重建的索引。** 知识片段原文存 MySQL（后端负责），
这里的 payload 里也带一份 ``text``——这是一个刻意的取舍：
关键词召回需要拿到文本，而 ai-service 不直接连 MySQL；
带上 text 后索引可以自洽地完成"向量 + 关键词"两路召回。
MySQL 仍是主数据，Qdrant 集合随时可按 doc 删除重建。

缺失依赖或服务未启动时抛 :class:`VectorStoreUnavailable`，
由上层降级为"仅关键词检索"，而不是让整个知识库功能 500。
"""

from __future__ import annotations

from typing import Any, Sequence

from loguru import logger

from app.config import settings
from app.rag.schemas import Chunk

COLLECTION = "knowledge_chunks"
VECTOR_SIZE = 1024


class VectorStoreUnavailable(Exception):
    """Qdrant 不可用（未安装客户端或服务未启动）。"""


def _models() -> Any:
    """延迟导入 qdrant 的模型定义；缺依赖时抛可降级的异常，而不是裸 ModuleNotFoundError。"""
    try:
        from qdrant_client.http import models as qmodels
    except ImportError as exc:
        raise VectorStoreUnavailable(
            "未安装 qdrant-client，请执行：pip install -r requirements-stage5.txt"
        ) from exc
    return qmodels


_CLIENT: Any = None

def _client() -> Any:
    global _CLIENT
    if _CLIENT is not None:
        return _CLIENT
    if not settings.qdrant_url.strip():
        raise VectorStoreUnavailable("未配置 QDRANT_URL")
    try:
        from qdrant_client import AsyncQdrantClient
    except ImportError as exc:
        raise VectorStoreUnavailable("未安装 qdrant-client，请安装 requirements-stage5.txt") from exc
    _CLIENT = AsyncQdrantClient(url=settings.qdrant_url.strip(), timeout=5)
    return _CLIENT


async def ensure_collection() -> None:
    """确保集合存在。向量维度与距离度量按设计书固定。"""
    qmodels = _models()

    client = _client()
    collections = await client.get_collections()
    names = {item.name for item in collections.collections}
    if COLLECTION in names:
        return
    await client.create_collection(
        collection_name=COLLECTION,
        vectors_config=qmodels.VectorParams(size=VECTOR_SIZE, distance=qmodels.Distance.COSINE),
    )
    logger.info("已创建 Qdrant 集合 {}（{} 维 / Cosine）", COLLECTION, VECTOR_SIZE)


async def upsert_chunks(chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]) -> int:
    """写入片段向量与 payload。同 point_id 覆盖写，天然幂等。"""
    qmodels = _models()

    if not chunks:
        return 0
    await ensure_collection()
    client = _client()

    points = []
    for chunk, vector in zip(chunks, vectors):
        points.append(
            qmodels.PointStruct(
                id=_point_uuid(chunk.point_id),
                vector=list(vector),
                payload={
                    "point_id": chunk.point_id,
                    "doc_id": chunk.doc_id,
                    "job_id": chunk.job_id,
                    "section_id": chunk.section_id,
                    "section_title": chunk.section_title,
                    "chunk_index": chunk.chunk_index,
                    "type": chunk.type,
                    "char_count": chunk.char_count,
                    "text": chunk.text,
                },
            )
        )
    await client.upsert(collection_name=COLLECTION, points=points, wait=True)
    return len(points)


async def delete_by_doc(doc_id: int) -> None:
    qmodels = _models()

    await ensure_collection()
    client = _client()
    await client.delete(
        collection_name=COLLECTION,
        points_selector=qmodels.FilterSelector(
            filter=qmodels.Filter(
                must=[qmodels.FieldCondition(key="doc_id", match=qmodels.MatchValue(value=doc_id))]
            )
        ),
        wait=True,
    )
    logger.info("已删除 doc_id={} 的旧向量", doc_id)


async def search(job_id: int, vector: Sequence[float], top_k: int = 20) -> list[dict]:
    """向量召回，按 job_id 做岗位隔离。"""
    qmodels = _models()

    await ensure_collection()
    client = _client()
    result = await client.query_points(
        collection_name=COLLECTION,
        query=list(vector),
        limit=top_k,
        with_payload=True,
        query_filter=qmodels.Filter(
            must=[qmodels.FieldCondition(key="job_id", match=qmodels.MatchValue(value=job_id))]
        ),
    )
    hits = []
    for point in getattr(result, "points", []) or []:
        payload = point.payload or {}
        hits.append(
            {
                "point_id": payload.get("point_id", str(point.id)),
                "score": float(point.score or 0.0),
                "payload": payload,
            }
        )
    return hits


async def scroll_by_job(job_id: int, limit: int = 500) -> list[dict]:
    """按岗位取全部片段的 payload，供关键词召回使用。"""
    qmodels = _models()

    await ensure_collection()
    client = _client()
    points, _offset = await client.scroll(
        collection_name=COLLECTION,
        limit=limit,
        with_payload=True,
        scroll_filter=qmodels.Filter(
            must=[qmodels.FieldCondition(key="job_id", match=qmodels.MatchValue(value=job_id))]
        ),
    )
    return [dict(point.payload or {}) for point in points]


def _point_uuid(key: str) -> str:
    """Qdrant 的 point id 必须是 UUID 或整数；这里把业务键稳定映射成 UUIDv5。"""
    import uuid

    return str(uuid.uuid5(uuid.NAMESPACE_URL, key))
