"""DOCX 解析。

与 PDF 的区别：DOCX 保留段落层级与表格结构，因此把标题的 style 名称也纳入判断
（``Heading 1`` / ``标题 1``），比纯序号正则更准。
"""

from __future__ import annotations

import io
from typing import Any

from app.doc.clean import clean_text
from app.doc.types import ParsedDoc, TextBlock


def _import_docx() -> Any:
    try:
        from docx import Document
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("未安装 python-docx，无法解析 DOCX。请执行：pip install -r requirements-stage2.txt") from exc
    return Document


def parse_docx(data: bytes) -> ParsedDoc:
    """解析 DOCX 字节流：段落 + 表格。"""
    Document = _import_docx()
    try:
        document = Document(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001 - 损坏文件要给出可读错误
        raise RuntimeError(f"DOCX 打开失败，文件可能已损坏：{exc}") from exc

    lines: list[str] = []
    warnings: list[str] = []
    heading_hits: list[str] = []

    for paragraph in document.paragraphs:
        text = (paragraph.text or "").strip()
        if not text:
            continue
        level = _heading_level(paragraph)
        if level:
            # 用序号前缀标记层级，交给 clean 的规则 10 统一判定
            heading_hits.append(text)
            text = f"{'#' * 0 + ' ' * 0}{text}"
        lines.append(text)

    table_rows = 0
    for table in document.tables:
        for row in table.rows:
            cells = [(cell.text or "").strip().replace("\n", " ") for cell in row.cells]
            if not any(cells):
                continue
            lines.append(" | ".join(cells))
            table_rows += 1

    if table_rows:
        warnings.append(f"解析到 {table_rows} 行表格，已按 '|' 拼接为文本")

    if not lines:
        raise RuntimeError("DOCX 未解析出任何文本（可能是空文档或全为图片）")

    raw = "\n".join(lines)
    text, blocks = clean_text(raw)

    # clean 已按序号识别了一遍；这里用 style 信息补强标题块
    if heading_hits:
        known = {h.strip() for h in heading_hits}
        for block in blocks:
            if block.text.strip() in known and block.block_type != "title":
                block.block_type = "title"
                block.level = block.level or 1

    return ParsedDoc(
        source="docx",
        pipeline="docx",
        pages=1,
        text=text,
        blocks=blocks,
        warnings=warnings,
    )


def _heading_level(paragraph: Any) -> int:
    """从段落 style 名推断标题层级；不是标题返回 0。"""
    try:
        name = (paragraph.style.name or "").strip()
    except AttributeError:  # pragma: no cover
        return 0
    lowered = name.lower()
    if lowered.startswith("heading") or name.startswith("标题"):
        digits = "".join(ch for ch in name if ch.isdigit())
        return int(digits) if digits else 1
    if lowered == "title" or name == "标题":
        return 1
    return 0


def extract_text(data: bytes) -> tuple[str, list[TextBlock]]:
    """只要文本时用这个（供切片/字段抽取复用）。"""
    parsed = parse_docx(data)
    return parsed.text, parsed.blocks
