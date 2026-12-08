"""PDF 解析：三级管道（设计书 §6.1）。

一级：PyMuPDF 文本层提取 + 质量判定
二级：版面顺序恢复（双栏按 (栏序号, y) 重排）
三级：渲染位图走 OCR 兜底

**注意**：三级管道不是"全都跑一遍"，而是"前一级不合格才降级"。
文本层合格时绝不会调用 OCR——OCR 慢且会引入识别错误，属于最后手段。
"""

from __future__ import annotations

import io
from typing import Any

from loguru import logger

from app.doc.clean import clean_pages, text_stats
from app.doc.types import ParsedDoc, QualityReport, TextBlock


def _import_fitz() -> Any:
    try:
        import fitz  # PyMuPDF
    except ImportError as exc:  # pragma: no cover - 依赖缺失时的明确提示
        raise RuntimeError("未安装 PyMuPDF，无法解析 PDF。请执行：pip install pymupdf") from exc
    return fitz


def parse_pdf(data: bytes, *, enable_ocr: bool = True) -> ParsedDoc:
    """解析 PDF 字节流。"""
    fitz = _import_fitz()
    doc = fitz.open(stream=io.BytesIO(data), filetype="pdf")
    try:
        pages = doc.page_count
        if pages == 0:
            raise RuntimeError("PDF 没有任何页面")

        page_texts: list[str] = []
        page_blocks: list[list[TextBlock]] = []
        suspicious: set[str] = set()

        for index in range(pages):
            page = doc.load_page(index)
            raw_text = page.get_text("text") or ""
            page_texts.append(raw_text)
            blocks = _blocks_from_text(raw_text, page=index + 1)
            page_blocks.append(blocks)

        quality = _quality_of(page_texts)
        warnings: list[str] = []
        pipeline: str = "text_layer"

        if not quality.is_usable:
            warnings.append(
                f"文本层质量不足（有效字符占比 {quality.effective_ratio:.2f}、"
                f"乱码率 {quality.garbage_ratio:.2f}），降级处理"
            )
            page_texts, page_blocks = _recover_layout(doc, page_texts, page_blocks, warnings)
            pipeline = "layout"
            quality = _quality_of(page_texts)

        if not quality.is_usable:
            if not enable_ocr:
                raise RuntimeError("文本层不可用且已禁用 OCR：请改用 DOCX 或手工补录")
            warnings.append("版面恢复后仍不可用，启用 OCR 兜底")
            page_texts, page_blocks, suspicious = _run_ocr(doc, pages, warnings)
            pipeline = "ocr"

        text, blocks = clean_pages(page_texts, suspicious_texts=suspicious)
        if not blocks:
            raise RuntimeError("PDF 未解析出任何可用文本")

        # 用清洗后的块替换文本层块，保证 source_span 与 text 同源
        blocks = _repage(blocks, page_blocks)

        return ParsedDoc(
            source="pdf",
            pipeline=pipeline,  # type: ignore[arg-type]
            pages=pages,
            text=text,
            blocks=blocks,
            warnings=warnings,
        )
    finally:
        doc.close()


# --------------------------------------------------------------------- 一级

def _blocks_from_text(raw_text: str, *, page: int) -> list[TextBlock]:
    return [
        TextBlock(text=line.strip(), page=page)
        for line in raw_text.splitlines()
        if line.strip()
    ]


def _quality_of(page_texts: list[str]) -> QualityReport:
    joined = "\n".join(page_texts)
    stats = text_stats(joined)
    return QualityReport(
        total_chars=int(stats["totalChars"]),
        effective_ratio=float(stats["effectiveRatio"]),
        garbage_ratio=float(stats["garbageRatio"]),
    )


# --------------------------------------------------------------------- 二级

def _recover_layout(
    doc: Any,
    page_texts: list[str],
    page_blocks: list[list[TextBlock]],
    warnings: list[str],
) -> tuple[list[str], list[list[TextBlock]]]:
    """双栏恢复：按 (栏序号, y) 排序。

    判定方式：取该页所有文本块中心 x，若存在一个足够宽、且靠近页中线的空隙，
    并且两侧都有 ≥2 个块，则认为是双栏。
    """
    new_texts: list[str] = []
    new_blocks: list[list[TextBlock]] = []
    recovered_any = False

    for index in range(doc.page_count):
        page = doc.load_page(index)
        width = float(page.rect.width) or 1.0
        raw_blocks = [b for b in page.get_text("blocks") if len(b) >= 5 and str(b[4]).strip()]

        if len(raw_blocks) < 4:
            new_texts.append(page_texts[index])
            new_blocks.append(page_blocks[index])
            continue

        centres = sorted((float(b[0]) + float(b[2])) / 2 for b in raw_blocks)
        gap, split_x = _largest_gap(centres)
        is_two_column = (
            gap > width * 0.15
            and width * 0.3 <= split_x <= width * 0.7
            and sum(1 for c in centres if c < split_x) >= 2
            and sum(1 for c in centres if c >= split_x) >= 2
        )

        if not is_two_column:
            new_texts.append(page_texts[index])
            new_blocks.append(page_blocks[index])
            continue

        recovered_any = True
        ordered = sorted(
            raw_blocks,
            key=lambda b: (0 if (float(b[0]) + float(b[2])) / 2 < split_x else 1, float(b[1])),
        )
        lines = [str(b[4]).strip() for b in ordered]
        new_texts.append("\n".join(lines))
        new_blocks.append(
            [TextBlock(text=line, page=index + 1, bbox=_bbox_of(b)) for line, b in zip(lines, ordered)]
        )

    if recovered_any:
        warnings.append("检测到双栏版面，已按栏序 + 纵坐标恢复阅读顺序")
    return new_texts, new_blocks


def _largest_gap(sorted_values: list[float]) -> tuple[float, float]:
    """返回（最大间隙宽度, 间隙中点）。"""
    best_gap = 0.0
    best_mid = 0.0
    for left, right in zip(sorted_values, sorted_values[1:]):
        gap = right - left
        if gap > best_gap:
            best_gap = gap
            best_mid = (left + right) / 2
    return best_gap, best_mid


def _bbox_of(block: Any) -> tuple[float, float, float, float]:
    try:
        return (float(block[0]), float(block[1]), float(block[2]), float(block[3]))
    except (TypeError, IndexError):  # pragma: no cover - 防御性
        return (0.0, 0.0, 0.0, 0.0)


# --------------------------------------------------------------------- 三级

def _run_ocr(
    doc: Any,
    pages: int,
    warnings: list[str],
) -> tuple[list[str], list[list[TextBlock]], set[str]]:
    from app.doc.ocr import recognize_bytes

    page_texts: list[str] = []
    page_blocks: list[list[TextBlock]] = []
    suspicious: set[str] = set()
    low_conf_pages: list[int] = []

    for index in range(pages):
        page = doc.load_page(index)
        # dpi=200 是识别率与耗时的折中（设计书 §6.1）
        pixmap = page.get_pixmap(dpi=200)
        blocks = recognize_bytes(pixmap.tobytes("png"), page=index + 1)
        if not blocks:
            warnings.append(f"第 {index + 1} 页 OCR 未识别出文本")
        if any(b.suspicious for b in blocks):
            low_conf_pages.append(index + 1)
        for block in blocks:
            if block.suspicious:
                suspicious.add(block.text)
        page_texts.append("\n".join(b.text for b in blocks))
        page_blocks.append(blocks)

    if low_conf_pages:
        warnings.append(
            "第 " + "、".join(str(p) for p in low_conf_pages) + " 页存在低置信度片段，建议人工确认"
        )
    return page_texts, page_blocks, suspicious


# ------------------------------------------------------------------- 收尾

def _repage(blocks: list[TextBlock], page_blocks: list[list[TextBlock]]) -> list[TextBlock]:
    """把清洗后丢失的页码信息尽量补回（按文本内容反查）。"""
    index: dict[str, int] = {}
    for page_no, blocks_of_page in enumerate(page_blocks, start=1):
        for block in blocks_of_page:
            index.setdefault(block.text.strip(), page_no)

    for block in blocks:
        block.page = index.get(block.text.strip(), block.page)
    return blocks


def looks_like_scanned(data: bytes) -> bool:
    """快速判断是否扫描件（无文本层），用于日志与告警占比统计。"""
    fitz = _import_fitz()
    doc = fitz.open(stream=io.BytesIO(data), filetype="pdf")
    try:
        total = sum(len((doc.load_page(i).get_text("text") or "").strip()) for i in range(doc.page_count))
        return total < 100
    finally:
        doc.close()


def log_pipeline(result: ParsedDoc) -> None:
    logger.info(
        "PDF 解析完成 pipeline={} pages={} chars={} warnings={}",
        result.pipeline,
        result.pages,
        result.char_count,
        len(result.warnings),
    )
