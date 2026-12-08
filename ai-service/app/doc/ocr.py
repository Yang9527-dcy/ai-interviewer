"""RapidOCR 封装（设计书 §6.1 三级兜底）。

三条设计约束：
1. **懒加载**：OCR 引擎首次加载要几百毫秒到数秒。服务启动时绝不加载它，
   否则 `/health` 会误判为不健康（这是"环境依赖阻塞启动"的典型翻车点）。
2. **可选依赖**：没装 rapidocr 时只是 PDF 的 OCR 路径不可用，其余功能照常。
3. **低置信度必标记**：低于 0.6 的块打 ``suspicious``，随结果返回给前端做人工确认
   （PRD R4b）。
"""

from __future__ import annotations

import threading
from typing import Any

from loguru import logger

from app.doc.types import TextBlock

CONFIDENCE_THRESHOLD = 0.6

_LOCK = threading.Lock()
_ENGINE: Any = None


def _get_engine() -> Any:
    """单例惰性加载。并发调用时用锁保护，避免重复初始化 ONNX 会话。"""
    global _ENGINE
    if _ENGINE is not None:
        return _ENGINE
    with _LOCK:
        if _ENGINE is not None:
            return _ENGINE
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError as exc:
            raise RuntimeError(
                "未安装 rapidocr-onnxruntime，无法对扫描件做 OCR。"
                "请执行：pip install -r requirements-stage2.txt"
            ) from exc
        _ENGINE = RapidOCR()
        logger.info("RapidOCR 引擎已加载（首次加载较慢，属正常现象）")
    return _ENGINE


def recognize_bytes(image_bytes: bytes, *, page: int = 1) -> list[TextBlock]:
    """识别一张位图，返回文本块（含 bbox 与置信度）。"""
    engine = _get_engine()
    image = _decode(image_bytes)
    result, _elapsed = engine(image)

    blocks: list[TextBlock] = []
    for item in result or []:
        try:
            box, text, score = item[0], item[1], item[2]
        except (TypeError, IndexError):
            continue
        if not text or not str(text).strip():
            continue
        confidence = float(score)
        blocks.append(
            TextBlock(
                text=str(text).strip(),
                page=page,
                bbox=_bbox(box),
                confidence=confidence,
                suspicious=confidence < CONFIDENCE_THRESHOLD,
            )
        )
    return _order_blocks(blocks)


def _decode(image_bytes: bytes) -> Any:
    """把 PNG 字节解成 ndarray。opencv/numpy 由 rapidocr 带入，这里才导入。"""
    try:
        import cv2
        import numpy as np
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("OCR 需要 numpy 与 opencv，请安装 requirements-stage2.txt") from exc

    array = np.frombuffer(image_bytes, dtype=np.uint8)
    image = cv2.imdecode(array, cv2.IMREAD_COLOR)
    if image is None:
        raise RuntimeError("图像解码失败：OCR 输入不是有效的图片字节")
    return image


def _bbox(box: Any) -> tuple[float, float, float, float] | None:
    """RapidOCR 返回四点多边形，这里取外接矩形。"""
    try:
        xs = [float(point[0]) for point in box]
        ys = [float(point[1]) for point in box]
        return (min(xs), min(ys), max(xs), max(ys))
    except (TypeError, IndexError, ValueError):
        return None


def _order_blocks(blocks: list[TextBlock]) -> list[TextBlock]:
    """按 (栏, 行) 排序：先按 bbox 中点 x 分栏，再按 y 排序。

    OCR 的输出顺序不保证阅读顺序（尤其双栏），所以这里重排一次。
    """
    if not blocks:
        return blocks
    with_box = [b for b in blocks if b.bbox]
    if not with_box:
        return blocks

    xs = sorted((b.bbox[0] + b.bbox[2]) / 2 for b in with_box)  # type: ignore[index]
    gap, split = 0.0, 0.0
    for left, right in zip(xs, xs[1:]):
        if right - left > gap:
            gap, split = right - left, (left + right) / 2

    # 没有明显空隙就单栏处理，避免把正常单栏文档排乱
    two_column = gap > 120

    def sort_key(block: TextBlock) -> tuple[int, float]:
        if not block.bbox:
            return (0, 0.0)
        centre = (block.bbox[0] + block.bbox[2]) / 2
        column = 1 if (two_column and centre >= split) else 0
        return (column, block.bbox[1])

    return sorted(blocks, key=sort_key)
