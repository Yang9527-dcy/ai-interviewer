"""文档处理：解析 → 清洗 → 脱敏（FR-01 / FR-02 的输入侧）。

模块划分：
- :mod:`.types`     数据模型
- :mod:`.pdf`       PDF 三级管道（文本层 → 版面恢复 → OCR 兜底）
- :mod:`.docx`      DOCX 段落与表格
- :mod:`.ocr`       RapidOCR 封装（懒加载，缺依赖不影响服务启动）
- :mod:`.clean`     10 条清洗规则
- :mod:`.mask`      PII 掩码（**出网前**执行）
- :mod:`.pipeline`  串起来的入口
"""

from app.doc.pipeline import parse_document
from app.doc.types import ParsedDoc, TextBlock

__all__ = ["ParsedDoc", "TextBlock", "parse_document"]
