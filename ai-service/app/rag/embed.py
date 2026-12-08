"""文本向量化（FR-11）。

三种状态：
- ``real``    配置了 EMBEDDING_API_KEY，走云端 Embedding（维度 1024，余弦）；
- ``mock``    没配 Key：返回**确定性伪向量**，只用于打通链路与验证切分/融合逻辑；
- ``disabled`` 显式关闭。

Mock 向量由字符哈希构造，**没有语义**。检索结果必须带 ``embedding=mock`` 警告，
否则整条 RAG 的评测数据都会被污染——这是比"跑不起来"更严重的问题。
"""

from __future__ import annotations

import hashlib
from typing import Sequence

from loguru import logger

from app.config import settings

VECTOR_SIZE = 1024
BATCH_SIZE = 25


class EmbeddingUnavailable(Exception):
    """向量化不可用（无 Key 且禁用了 mock，或 SDK 缺失）。"""


def provider_kind() -> str:
    if settings.embedding_provider.strip().lower() == "disabled":
        return "disabled"
    return "real" if settings.embedding_api_key.strip() else "mock"


def is_mock() -> bool:
    return provider_kind() == "mock"


async def embed_texts(texts: Sequence[str]) -> list[list[float]]:
    """批量向量化。单批 25 条（与云端接口上限对齐）。"""
    items = [text or "" for text in texts]
    if not items:
        return []

    kind = provider_kind()
    if kind == "disabled":
        raise EmbeddingUnavailable("EMBEDDING_PROVIDER=disabled，向量化已关闭")
    if kind == "mock":
        return [_mock_vector(text) for text in items]
    return await _embed_real(items)


async def _embed_real(items: list[str]) -> list[list[float]]:
    try:
        from openai import AsyncOpenAI
    except ImportError as exc:  # pragma: no cover
        raise EmbeddingUnavailable("未安装 openai SDK，无法调用云端 Embedding") from exc

    kwargs: dict = {
        "api_key": settings.embedding_api_key,
        "timeout": float(settings.llm_timeout),
        "max_retries": 1,
    }
    if settings.embedding_base_url.strip():
        kwargs["base_url"] = settings.embedding_base_url.strip()
    client = AsyncOpenAI(**kwargs)

    vectors: list[list[float]] = []
    for start in range(0, len(items), BATCH_SIZE):
        batch = items[start : start + BATCH_SIZE]
        response = await client.embeddings.create(
            model=settings.embedding_model or "text-embedding-v3",
            input=batch,
        )
        for item in response.data:
            vectors.append(list(item.embedding))
        logger.info("向量化完成 {}/{}", min(start + BATCH_SIZE, len(items)), len(items))
    return vectors


def _mock_vector(text: str) -> list[float]:
    """确定性伪向量：同样输入得到同样向量，便于对融合与阈值逻辑做可复现验证。"""
    vector = [0.0] * VECTOR_SIZE
    for index in range(len(text)):
        token = text[index : index + 2]
        digest = hashlib.md5(token.encode("utf-8")).digest()
        bucket = int.from_bytes(digest[:4], "big") % VECTOR_SIZE
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vector[bucket] += sign

    norm = sum(value * value for value in vector) ** 0.5
    if norm == 0:
        return vector
    return [value / norm for value in vector]


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = sum(x * x for x in a) ** 0.5
    norm_b = sum(y * y for y in b) ** 0.5
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)
