"""文档处理的数据模型。

一条重要约定：**``source_span`` 指向清洗后的原文（``ParsedDoc.text``），不指向脱敏文本。**
脱敏只用于出网调用，二者的偏移量不通用——混用会让前端高亮错位。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

BlockType = Literal["title", "paragraph", "list_item", "table", "code"]
Pipeline = Literal["text_layer", "layout", "ocr", "docx"]


@dataclass(slots=True)
class TextBlock:
    """解析出的文本块。"""

    text: str
    page: int = 1
    bbox: tuple[float, float, float, float] | None = None
    confidence: float | None = None
    suspicious: bool = False
    block_type: BlockType = "paragraph"
    level: int = 0

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "page": self.page,
            "bbox": list(self.bbox) if self.bbox else None,
            "confidence": self.confidence,
            "suspicious": self.suspicious,
            "type": self.block_type,
            "level": self.level,
        }


@dataclass(slots=True)
class ParsedDoc:
    """解析 + 清洗后的文档。"""

    source: str
    pipeline: Pipeline
    pages: int
    text: str
    blocks: list[TextBlock] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def char_count(self) -> int:
        return len(self.text)

    def to_dict(self, *, with_blocks: bool = True) -> dict:
        data: dict = {
            "source": self.source,
            "pipeline": self.pipeline,
            "pages": self.pages,
            "text": self.text,
            "charCount": self.char_count,
            "warnings": self.warnings,
        }
        if with_blocks:
            data["blocks"] = [b.to_dict() for b in self.blocks]
        return data


@dataclass(slots=True)
class QualityReport:
    """文本层质量判定结果（设计书 §6.1）。"""

    total_chars: int
    effective_ratio: float
    garbage_ratio: float

    @property
    def is_usable(self) -> bool:
        return (
            self.total_chars >= 100
            and self.effective_ratio >= 0.6
            and self.garbage_ratio <= 0.1
        )

    def to_dict(self) -> dict:
        return {
            "totalChars": self.total_chars,
            "effectiveRatio": round(self.effective_ratio, 3),
            "garbageRatio": round(self.garbage_ratio, 3),
            "usable": self.is_usable,
        }
