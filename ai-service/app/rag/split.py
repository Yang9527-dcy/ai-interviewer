"""结构感知切片（设计书 §6.3 / FR-11）。

参数（改之前先看论文里怎么论证的）：
- 目标块长 300~500 字；重叠 60~80 字；硬上限 800 字；最小 60 字；
- 按标题层级优先切分，记录标题面包屑；
- 表格、代码块**整体保留**，不与正文混切、不加重叠。

中文按字符计而不按 token 计：中文 tokenizer 的计数不稳定，
用字符数才能让"切片可预期"这件事在实验里复现。

管道分四步，类型信息全程携带：
    分节（标题）→ 分块（table/code/text 原子块）→ 长度切分 → 合并小段（仅同类）→ 加重叠（仅 text）
"""

from __future__ import annotations

import re
from typing import Iterable

from app.rag.schemas import Chunk

TARGET_MIN = 300
TARGET_MAX = 500
OVERLAP_CHARS = 70
HARD_MAX = 800
MIN_CHUNK = 60

HEADING = re.compile(r"^(#{1,4})\s+(.+)$")
NUMBERED_HEADING = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,2})[.、]\s*(\S.{0,40})$")
CODE_FENCE = re.compile(r"^```")
TABLE_LINE = re.compile(r"^\s*\|.*\|\s*$")
LIST_LINE = re.compile(r"^\s*(?:[-*+]|\d{1,2}[.、)]|•)\s+")

# 分隔符优先级：从高到低尝试（设计书 §6.3）
SEPARATORS = ["\n## ", "\n### ", "\n\n", "\n", "。", "；", "，"]

AtomicPiece = tuple[str, str]  # (文本, 类型)


def split_document(text: str, *, doc_id: int, job_id: int, title: str = "") -> list[Chunk]:
    """把一篇知识文档切成片段列表。"""
    if not text or not text.strip():
        return []

    chunks: list[Chunk] = []
    for section_index, (section_title, body) in enumerate(_iter_sections(text, title)):
        section_id = f"{section_index:02d}"
        pieces = _split_body(body)
        pieces = _merge_small(pieces)
        pieces = _apply_overlap(pieces)

        for chunk_index, (piece, kind) in enumerate(pieces):
            content = piece.strip()
            if not content:
                continue
            chunks.append(
                Chunk(
                    doc_id=doc_id,
                    job_id=job_id,
                    section_id=section_id,
                    section_title=section_title,
                    chunk_index=chunk_index,
                    type=kind if kind in ("code", "table") else _detect_type(content),
                    text=content,
                    char_count=len(content),
                )
            )
    return chunks


# ---------------------------------------------------------------- 一级：按标题

def _iter_sections(text: str, fallback_title: str) -> Iterable[tuple[str, str]]:
    """按标题切节，返回（标题面包屑, 正文）。没有标题结构时整篇算一节。"""
    current_title = fallback_title or "正文"
    buffer: list[str] = []

    for line in text.splitlines():
        heading = HEADING.match(line.strip()) or NUMBERED_HEADING.match(line.strip())
        if heading:
            if buffer and "".join(buffer).strip():
                yield current_title, "\n".join(buffer)
            current_title = line.strip().lstrip("#").strip()
            buffer = []
            continue
        buffer.append(line)

    if buffer and "".join(buffer).strip():
        yield current_title, "\n".join(buffer)


# --------------------------------------------------- 二级：按块类型做原子切分

def _split_body(body: str) -> list[AtomicPiece]:
    """先分出 code / table / text 原子块，再对 text 按长度切。"""
    text = body.strip()
    if not text:
        return []

    pieces: list[AtomicPiece] = []
    for block, kind in _iter_blocks(text):
        content = block.strip()
        if not content:
            continue

        if kind in ("code", "table"):
            # 原子块：整体保留；仅在超过硬上限时才被迫切（并保持类型标记）
            if len(content) <= HARD_MAX:
                pieces.append((content, kind))
            else:
                pieces.extend((part, kind) for part in _hard_split(content))
            continue

        if len(content) <= TARGET_MAX:
            pieces.append((content, "text"))
        else:
            pieces.extend((part, "text") for part in _split_text_block(content))
    return pieces


def _iter_blocks(body: str) -> list[AtomicPiece]:
    """把正文切成（块内容, 类型）序列：code / table / text 三种。"""
    blocks: list[AtomicPiece] = []
    buffer: list[str] = []
    kind = "text"
    in_code = False

    for line in body.splitlines():
        stripped = line.strip()

        if in_code:
            buffer.append(line)
            if CODE_FENCE.match(stripped):
                blocks.append(("\n".join(buffer), "code"))
                buffer = []
                in_code = False
            continue

        if CODE_FENCE.match(stripped):
            if buffer:
                blocks.append(("\n".join(buffer), kind))
                buffer = []
            in_code = True
            kind = "code"
            buffer.append(line)
            continue

        if TABLE_LINE.match(stripped):
            if kind != "table":
                if buffer:
                    blocks.append(("\n".join(buffer), kind))
                    buffer = []
                kind = "table"
            buffer.append(line)
            continue

        if kind == "table":
            blocks.append(("\n".join(buffer), "table"))
            buffer = []
            kind = "text"
        buffer.append(line)

    if buffer:
        blocks.append(("\n".join(buffer), kind))
    return blocks


def _detect_type(piece: str) -> str:
    lines = [line for line in piece.splitlines() if line.strip()]
    if not lines:
        return "text"
    if sum(1 for line in lines if CODE_FENCE.search(line)) >= 2:
        return "code"
    if sum(1 for line in lines if TABLE_LINE.match(line)) >= max(2, len(lines) // 2):
        return "table"
    if sum(1 for line in lines if LIST_LINE.match(line)) >= max(2, len(lines) // 2):
        return "list"
    return "text"


# ------------------------------------------------------- 三级：普通文本按长度

def _split_text_block(text: str) -> list[str]:
    if len(text) <= TARGET_MAX:
        return [text]

    for separator in SEPARATORS:
        parts = _split_keep_separator(text, separator)
        if len(parts) > 1:
            result: list[str] = []
            for part in parts:
                if len(part) <= TARGET_MAX:
                    result.append(part)
                else:
                    result.extend(_hard_split(part))
            return result

    return _hard_split(text)


def _split_keep_separator(text: str, separator: str) -> list[str]:
    """按分隔符切分并**保留分隔符**，保证拼回去与原文一致（切片不丢字）。

    中文标点跟在上一段句尾（"…。"），换行/标题类分隔符留在下一段块首（"\n## 标题"）。
    """
    pieces = text.split(separator)
    if len(pieces) <= 1:
        return [text]

    result: list[str] = []
    is_punctuation = separator in ("。", "；", "，")

    for index, piece in enumerate(pieces):
        if not piece.strip():
            continue
        if index == 0:
            result.append(piece)
            continue
        if is_punctuation:
            if result:
                result[-1] = result[-1] + separator
                result.append(piece)
            else:
                result.append(piece + separator)
        else:
            result.append(separator + piece)

    return [item for item in result if item.strip()]


def _hard_split(text: str, size: int = TARGET_MAX) -> list[str]:
    """最后手段：按字符硬切，尽量在句号/换行处断开。"""
    if len(text) <= size:
        return [text]

    result: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            window = text[start:end]
            cut = max(window.rfind("。"), window.rfind("\n"), window.rfind("；"))
            if cut > size // 2:
                end = start + cut + 1
        result.append(text[start:end])
        start = end
    return result


# ---------------------------------------------------------- 四级：合并与重叠

def _merge_small(pieces: list[AtomicPiece]) -> list[AtomicPiece]:
    """过短的**同类**文本块与相邻合并；表格与代码块永不合并。"""
    if not pieces:
        return []

    merged: list[AtomicPiece] = []
    for content, kind in pieces:
        if kind in ("code", "table"):
            merged.append((content, kind))
            continue
        if not merged:
            merged.append((content, kind))
            continue

        previous_content, previous_kind = merged[-1]
        if previous_kind == "text" and len(previous_content) < MIN_CHUNK:
            merged[-1] = ((previous_content + "\n" + content).strip(), "text")
        elif len(content) < MIN_CHUNK and previous_kind == "text":
            merged[-1] = ((previous_content + "\n" + content).strip(), "text")
        else:
            merged.append((content, kind))
    return merged


def _apply_overlap(pieces: list[AtomicPiece]) -> list[AtomicPiece]:
    """相邻 **text** 块之间加尾部重叠；表格/代码块不加重叠（会破坏其完整性）。"""
    if len(pieces) <= 1:
        return pieces

    result: list[AtomicPiece] = [pieces[0]]
    for index in range(1, len(pieces)):
        content, kind = pieces[index]
        previous_content, previous_kind = result[-1]

        if kind != "text" or previous_kind != "text":
            result.append((content, kind))
            continue

        tail = previous_content[-OVERLAP_CHARS:] if len(previous_content) > OVERLAP_CHARS else previous_content
        candidate = (tail + content).strip()
        result.append((candidate if len(candidate) <= HARD_MAX else content, "text"))
    return result


def estimate_chunks(text: str) -> int:
    """估算切片数量（不真正切），用于索引前的额度检查。"""
    if not text:
        return 0
    return max(1, len(text) // TARGET_MAX)
