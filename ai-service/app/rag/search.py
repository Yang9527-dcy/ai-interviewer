"""混合检索与上下文组装（设计书 §6.5）。

流程：向量召回 20 + 关键词召回 20 → RRF(k=60) 融合 → 相似度阈值 0.35 过滤
→ 重排取 4 → 按 section_id 回取相邻片段 → 组装到 1800 字预算内，标 [K1]…

两个刻意的选择：
1. **关键词召回保留 BM25**：专业术语与缩写（JVM、GC、RAG）在纯向量检索里经常被
   同义泛化掉，关键词命中在这类 query 上明显更稳；
2. **重排用词面覆盖度而不是再调一次模型**：重排模型（gte-rerank）属于可选依赖，
   在没有它的时候，用"查询词在片段中的覆盖率"作为确定性代理，
   既零成本又不会让检索结果在两次调用间漂移。
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Sequence

from loguru import logger

from app.rag import store
from app.rag.embed import embed_texts, is_mock
from app.rag.schemas import RetrievedChunk, SearchResult

VECTOR_RECALL = 20
KEYWORD_RECALL = 20
RRF_K = 60
SIMILARITY_THRESHOLD = 0.35
DEFAULT_TOP_K = 4
CONTEXT_BUDGET = 1800
PER_CHUNK_CHARS = 400
NEIGHBOUR_LIMIT = 3

_WORD = re.compile(r"[A-Za-z][A-Za-z0-9+#.]{1,}|[\u4e00-\u9fff]{2,}")


def tokenize(text: str) -> list[str]:
    """分词：优先 jieba（中文效果更好），没装则退化为词与字的二元组。"""
    text = (text or "").strip()
    if not text:
        return []
    try:
        import jieba  # type: ignore

        return [token for token in jieba.lcut(text) if token.strip() and token not in "，。；、！？（）"]

    except ImportError:
        tokens = [match.group(0).lower() for match in _WORD.finditer(text)]
        if tokens:
            return tokens
        return [text[index : index + 2] for index in range(max(1, len(text) - 1))]


def bm25_scores(query: str, documents: Sequence[str], k1: float = 1.5, b: float = 0.75) -> list[float]:
    """极简 BM25。文档量在千级以内时性能足够，且结果确定可复现。"""
    query_tokens = tokenize(query)
    if not query_tokens or not documents:
        return [0.0] * len(documents)

    tokenized_docs = [tokenize(doc) for doc in documents]
    avg_len = sum(len(tokens) for tokens in tokenized_docs) / max(1, len(tokenized_docs))
    doc_freq: Counter[str] = Counter()
    for tokens in tokenized_docs:
        for token in set(tokens):
            doc_freq[token] += 1

    total_docs = len(documents)
    scores: list[float] = []
    for tokens in tokenized_docs:
        counter = Counter(tokens)
        length = len(tokens) or 1
        score = 0.0
        for token in query_tokens:
            if token not in counter:
                continue
            df = doc_freq.get(token, 0) or 1
            idf = math.log(1 + (total_docs - df + 0.5) / (df + 0.5))
            tf = counter[token]
            score += idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * length / (avg_len or 1)))
        scores.append(score)
    return scores


def rrf_fuse(ranked_lists: Sequence[Sequence[str]], k: int = RRF_K) -> dict[str, float]:
    """Reciprocal Rank Fusion：score = Σ 1/(k + rank)。"""
    fused: dict[str, float] = {}
    for ranked in ranked_lists:
        for rank, key in enumerate(ranked, start=1):
            fused[key] = fused.get(key, 0.0) + 1.0 / (k + rank)
    return fused


def _coverage(query_tokens: Sequence[str], text: str) -> float:
    """查询词覆盖率，作为确定性重排信号。"""
    if not query_tokens:
        return 0.0
    lowered = (text or "").lower()
    hit = sum(1 for token in query_tokens if token.lower() in lowered)
    return hit / len(query_tokens)


async def hybrid_search(
    query: str,
    *,
    job_id: int,
    top_k: int = DEFAULT_TOP_K,
    context_budget: int = CONTEXT_BUDGET,
) -> SearchResult:
    """混合检索并组装上下文。"""
    query = (query or "").strip()
    if not query:
        return SearchResult(query="", job_id=job_id, warnings=["查询为空"])

    warnings: list[str] = []
    candidates: dict[str, RetrievedChunk] = {}
    pool: list[dict] = []

    # ---- 关键词召回（先做，顺带拿到全量池用于"小到大"扩展）
    try:
        pool = await store.scroll_by_job(job_id, limit=800)
    except store.VectorStoreUnavailable as exc:
        logger.warning("知识库不可用：{}", exc)
        return SearchResult(
            query=query,
            job_id=job_id,
            warnings=[f"知识库不可用（{exc}），本次未做检索；面试与评分不受影响"],
        )

    if pool:
        texts = [str(item.get("text") or "") for item in pool]
        scores = bm25_scores(query, texts)
        ranked = sorted(range(len(pool)), key=lambda i: scores[i], reverse=True)[:KEYWORD_RECALL]
        for index in ranked:
            if scores[index] <= 0:
                continue
            item = pool[index]
            key = str(item.get("point_id") or "")
            candidates[key] = _to_chunk(item, keyword_score=float(scores[index]), source="keyword")

    # ---- 向量召回
    try:
        vectors = await embed_texts([query])
        query_vector = vectors[0] if vectors else []
        hits = await store.search(job_id, query_vector, top_k=VECTOR_RECALL)
        for rank, hit in enumerate(hits, start=1):
            payload = hit.get("payload") or {}
            key = str(payload.get("point_id") or "")
            existing = candidates.get(key)
            chunk = existing or _to_chunk(payload, source="vector")
            chunk.vector_score = float(hit.get("score") or 0.0)
            chunk.source = "both" if existing else "vector"
            candidates[key] = chunk
        if is_mock():
            warnings.append("向量化处于 Mock 模式（未配置 EMBEDDING_API_KEY），向量检索结果无语义意义")
    except Exception as exc:  # noqa: BLE001 - 向量侧失败退化为纯关键词
        logger.warning("向量检索失败，退化为关键词检索：{}", exc)
        warnings.append(f"向量检索不可用（{type(exc).__name__}），本次仅用关键词召回")

    if not candidates:
        return SearchResult(query=query, job_id=job_id, warnings=warnings + ["未召回任何片段"])

    # ---- 融合 + 阈值过滤
    vector_rank = sorted(
        (key for key, chunk in candidates.items() if chunk.vector_score > 0),
        key=lambda key: candidates[key].vector_score,
        reverse=True,
    )
    keyword_rank = sorted(
        (key for key, chunk in candidates.items() if chunk.keyword_score > 0),
        key=lambda key: candidates[key].keyword_score,
        reverse=True,
    )
    fused = rrf_fuse([vector_rank, keyword_rank])

    query_tokens = tokenize(query)
    filtered: list[RetrievedChunk] = []
    for key, chunk in candidates.items():
        # 阈值只对向量分有意义；纯关键词命中的片段不该被余弦阈值误杀
        if chunk.vector_score > 0 and chunk.vector_score < SIMILARITY_THRESHOLD and chunk.keyword_score <= 0:
            continue
        chunk.rrf_score = round(fused.get(key, 0.0), 6)
        chunk.relevance = round(_coverage(query_tokens, chunk.text), 4)
        chunk.score = round(chunk.rrf_score + 0.3 * chunk.relevance, 6)
        filtered.append(chunk)

    if not filtered:
        return SearchResult(query=query, job_id=job_id, warnings=warnings + ["全部片段低于相似度阈值"])

    filtered.sort(key=lambda item: item.score, reverse=True)
    selected = filtered[: max(1, top_k)]

    # ---- 小到大：按 section_id 回取同节相邻片段
    expanded = _expand_with_neighbours(selected, pool)

    context, used = _assemble_context(expanded, budget=context_budget)

    return SearchResult(
        query=query,
        job_id=job_id,
        chunks=expanded,
        context=context,
        context_chars=used,
        warnings=warnings,
    )


def _to_chunk(payload: dict, *, keyword_score: float = 0.0, source: str = "vector") -> RetrievedChunk:
    return RetrievedChunk(
        point_id=str(payload.get("point_id") or ""),
        chunk_id=payload.get("chunk_id"),
        doc_id=int(payload.get("doc_id") or 0),
        job_id=int(payload.get("job_id") or 0),
        section_id=str(payload.get("section_id") or ""),
        section_title=str(payload.get("section_title") or ""),
        text=str(payload.get("text") or ""),
        keyword_score=keyword_score,
        source=source,
    )


def _expand_with_neighbours(selected: list[RetrievedChunk], pool: list[dict]) -> list[RetrievedChunk]:
    """命中某片段后，把同节相邻片段一起带上，保证送入模型的上下文连贯。"""
    by_section: dict[str, list[dict]] = {}
    for item in pool:
        by_section.setdefault(str(item.get("section_id") or ""), []).append(item)
    for items in by_section.values():
        items.sort(key=lambda payload: int(payload.get("chunk_index") or 0))

    result: list[RetrievedChunk] = []
    seen: set[str] = set()
    for chunk in selected:
        if chunk.point_id not in seen:
            seen.add(chunk.point_id)
            result.append(chunk)
        section = by_section.get(chunk.section_id) or []
        if not section:
            continue
        position = next(
            (index for index, item in enumerate(section) if str(item.get("point_id")) == chunk.point_id),
            None,
        )
        if position is None:
            continue
        for offset in (-1, 1):
            target = position + offset
            if 0 <= target < len(section) and len(section) <= NEIGHBOUR_LIMIT * 4:
                neighbour = section[target]
                neighbour_key = str(neighbour.get("point_id") or "")
                if neighbour_key in seen:
                    continue
                seen.add(neighbour_key)
                result.append(_to_chunk(neighbour, source="neighbour"))
    return result


def _assemble_context(chunks: Sequence[RetrievedChunk], *, budget: int) -> tuple[str, int]:
    """按预算组装上下文并打编号 [K1] [K2]，便于模型引用与报告回溯。"""
    lines: list[str] = []
    used = 0
    for index, chunk in enumerate(chunks, start=1):
        text = (chunk.text or "").strip()
        if not text:
            continue
        if len(text) > PER_CHUNK_CHARS:
            text = text[:PER_CHUNK_CHARS] + "…"
        header = f"[K{index}]"
        if chunk.section_title:
            header += f"（{chunk.section_title}）"
        block = f"{header}\n{text}"
        if used + len(block) > budget:
            break
        lines.append(block)
        used += len(block)
        chunk.chunk_id = chunk.chunk_id or index
    return "\n\n".join(lines), used
