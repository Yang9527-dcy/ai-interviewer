"""解析入口：扩展名分流 → 解析 → 清洗 → 脱敏。

调用方（API 层 / 服务层）只需要记住一件事：
**送给云端模型的是 ``masked_text``，落库与前端高亮用的是 ``parsed.text``。**
二者偏移量不通用，混用会导致高亮错位。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from loguru import logger

from app.doc.mask import MaskResult, mask_pii
from app.doc.types import ParsedDoc

MAX_FILE_SIZE = 10 * 1024 * 1024  # FR-01：单文件 ≤ 10MB
SUPPORTED_EXTENSIONS = {".pdf", ".docx"}


class DocParseError(Exception):
    """解析失败。``code`` 对应统一错误码段（1xxx 参数 / 5xxx 系统）。"""

    def __init__(self, message: str, *, code: int = 1002) -> None:
        super().__init__(message)
        self.code = code


@dataclass(slots=True)
class DocumentContent:
    parsed: ParsedDoc
    masked_text: str
    mask: MaskResult

    def to_dict(self, *, with_blocks: bool = False) -> dict:
        return {
            "pipeline": self.parsed.pipeline,
            "pages": self.parsed.pages,
            "charCount": self.parsed.char_count,
            "warnings": self.parsed.warnings,
            "mask": self.mask.to_dict(),
            "ocr": collect_ocr_stats(self.parsed),
            **({"blocks": [b.to_dict() for b in self.parsed.blocks]} if with_blocks else {}),
        }


LOW_CONFIDENCE = 0.6


def collect_ocr_stats(parsed: ParsedDoc) -> dict | None:
    """统计 OCR 置信度分布（FR-01 验收要求"OCR 路径占比与置信度分布需在报告中记录"）。

    只有走过 OCR 的块才带 confidence，纯文本层解析返回 ``None``——
    这样上层能一眼区分"没走 OCR"与"OCR 全都很准"。
    """
    confidences = [b.confidence for b in parsed.blocks if b.confidence is not None]
    if not confidences:
        return None

    suspicious = sum(1 for b in parsed.blocks if b.suspicious)
    return {
        "blockCount": len(confidences),
        "suspiciousCount": suspicious,
        "avgConfidence": round(sum(confidences) / len(confidences), 3),
        "minConfidence": round(min(confidences), 3),
        "lowConfidenceRatio": round(suspicious / len(confidences), 3),
    }


def parse_document(
    filename: str,
    data: bytes,
    *,
    enable_ocr: bool = True,
    known_names: Sequence[str] | None = None,
) -> DocumentContent:
    """解析一份简历文件。

    :param filename: 原始文件名，仅用于判断扩展名与错误提示
    :param data: 文件字节
    :param enable_ocr: 扫描件是否允许走 OCR（阶段二默认开启）
    :param known_names: 已知姓名，用于更彻底地脱敏
    :raises DocParseError: 格式不支持、文件过大、内容无法解析
    """
    if not data:
        raise DocParseError("文件内容为空")
    if len(data) > MAX_FILE_SIZE:
        raise DocParseError(f"文件超过 {MAX_FILE_SIZE // (1024 * 1024)}MB 限制")

    suffix = Path(filename or "").suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise DocParseError(f"不支持的文件格式：{suffix or '未知'}，仅支持 PDF / DOCX")

    if suffix == ".pdf":
        from app.doc.pdf import parse_pdf

        parsed = parse_pdf(data, enable_ocr=enable_ocr)
    else:
        from app.doc.docx import parse_docx

        parsed = parse_docx(data)

    mask_result = mask_pii(parsed.text, names=known_names)
    if not mask_result.is_clean:
        # 有残留就说明规则没覆盖到，必须让人知道——但**不能**把残留内容写进日志
        logger.warning(
            "脱敏后仍有疑似残留：{}（文件 {}，pipeline={}）",
            mask_result.residuals,
            Path(filename).name,
            parsed.pipeline,
        )

    logger.info(
        "文档解析完成 file={} pipeline={} pages={} chars={} maskHits={} warnings={}",
        Path(filename).name,
        parsed.pipeline,
        parsed.pages,
        parsed.char_count,
        mask_result.total,
        len(parsed.warnings),
    )

    return DocumentContent(parsed=parsed, masked_text=mask_result.text, mask=mask_result)
