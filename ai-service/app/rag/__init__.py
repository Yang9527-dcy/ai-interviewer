"""知识处理：切片、向量化、索引、检索（FR-11）。

设计约束（来自设计书 §4.3.2 / §6.3 / §6.5）：
- **向量库只是可重建的索引**，不承担主数据职责；
- 切片结构优先、语义完整、长度可控；
- 检索走「向量召回 + 关键词召回 → RRF 融合 → 阈值过滤 → 重排」。
"""

from app.rag.schemas import Chunk, IndexResult, RetrievedChunk, SearchResult
from app.rag.search import hybrid_search
from app.rag.split import split_document

__all__ = [
    "Chunk",
    "IndexResult",
    "RetrievedChunk",
    "SearchResult",
    "hybrid_search",
    "split_document",
]
