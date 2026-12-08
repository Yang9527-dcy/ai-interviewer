"""宽容 JSON 解析（设计书 §6.6 的四级降级中的前两级）。

模型输出不可靠是常态：会带 ```json 围栏、会多写逗号、会用中文引号。
这里把"能救回来的都救回来"，救不回来才让上层重试。
"""

from __future__ import annotations

import json
import re
from typing import Any

_FENCE = re.compile(r"```(?:json|JSON)?\s*(.*?)```", re.DOTALL)
_TRAILING_COMMA = re.compile(r",\s*([}\]])")
_LINE_COMMENT = re.compile(r"(?<!\")//[^\n]*")


class JsonParseError(ValueError):
    """无法解析为 JSON。"""


def loads_tolerant(text: str) -> Any:
    """尽力把模型输出解析成 Python 对象。顺序：直接解析 → 去围栏 → 截取括号块 → 修复后重试。"""
    if not text or not text.strip():
        raise JsonParseError("模型输出为空")

    candidates: list[str] = [text.strip()]

    fence = _FENCE.search(text)
    if fence:
        candidates.append(fence.group(1).strip())

    block = _extract_balanced(text)
    if block:
        candidates.append(block)

    last_error: Exception | None = None
    for candidate in candidates:
        for attempt in (candidate, _repair(candidate)):
            try:
                return json.loads(attempt)
            except json.JSONDecodeError as exc:
                last_error = exc
                continue

    raise JsonParseError(f"模型输出不是合法 JSON：{last_error}")


def _extract_balanced(text: str) -> str | None:
    """提取第一个括号平衡的 {...} 或 [...] 片段（跳过字符串内的括号）。"""
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start = text.find(open_ch)
        if start < 0:
            continue
        depth = 0
        in_string = False
        escaped = False
        for index in range(start, len(text)):
            ch = text[index]
            if in_string:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
                continue
            if ch == '"':
                in_string = True
            elif ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth == 0:
                    return text[start : index + 1]
    return None


def _repair(text: str) -> str:
    """修常见小毛病：中文引号、尾逗号、行注释、BOM。"""
    repaired = text.strip().lstrip("\ufeff")
    repaired = repaired.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    repaired = _LINE_COMMENT.sub("", repaired)
    repaired = _TRAILING_COMMA.sub(r"\1", repaired)
    return repaired


def dumps(obj: Any) -> str:
    """统一序列化出口：中文不转义，便于留档与人工比对。"""
    return json.dumps(obj, ensure_ascii=False, default=str)


def summarize_validation_error(exc: Exception, *, limit: int = 3) -> str:
    """把 pydantic 校验错误压成一行，作为重试提示喂回模型。"""
    errors = getattr(exc, "errors", None)
    if not callable(errors):
        return str(exc)[:300]
    try:
        items = errors()[:limit]
    except Exception:  # noqa: BLE001
        return str(exc)[:300]
    parts: list[str] = []
    for item in items:
        loc = ".".join(str(p) for p in item.get("loc", ()))
        parts.append(f"{loc}: {item.get('msg', '')}")
    return "; ".join(parts)
