"""知识库相关的数据结构。"""

from __future__ import annotations

from typing import Literal

from app.models_base import ApiModel

ChunkType = Literal["text", "table", "code", "list"]


class Chunk(ApiModel):
    """一个知识片段。``section_id`` 用于"小到大"上下文扩展。"""

    doc_id: int
    job_id: int
    section_id: str = ""
    section_title: str = ""
    chunk_index: int = 0
    type: ChunkType = "text"
    text: str = ""
    char_count: int = 0

    @property
    def point_id(self) -> str:
        """Qdrant 点标识：doc + section + index 唯一确定，便于按 doc 删除重建。"""
        return f"d{self.doc_id}-s{self.section_id}-c{self.chunk_index}"


class ChunkInfo(ApiModel):
    """切片信息：回传给后端落库（原文存 MySQL，Qdrant 只作可重建索引）。"""

    point_id: str = ""
    section_id: str = ""
    section_title: str = ""
    chunk_index: int = 0
    type: str = "text"
    text: str = ""
    char_count: int = 0


class IndexResult(ApiModel):
    doc_id: int
    job_id: int
    chunk_count: int = 0
    embedded: int = 0
    skipped: int = 0
    warnings: list[str] = []
    chunks: list[ChunkInfo] = []


class RetrievedChunk(ApiModel):
    point_id: str = ""
    chunk_id: int | None = None
    doc_id: int = 0
    job_id: int = 0
    section_id: str = ""
    section_title: str = ""
    text: str = ""
    score: float = 0.0
    vector_score: float = 0.0
    keyword_score: float = 0.0
    rrf_score: float = 0.0
    relevance: float = 0.0
    source: str = "vector"  # vector / keyword / both


class SearchResult(ApiModel):
    query: str = ""
    job_id: int = 0
    chunks: list[RetrievedChunk] = []
    context: str = ""
    context_chars: int = 0
    warnings: list[str] = []
