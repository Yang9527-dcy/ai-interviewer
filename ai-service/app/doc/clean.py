"""文本清洗（设计书 §6.2 的 10 条规则）。

输入是原始抽出的文本/块，输出是**结构化段落序列**（含层级与类型标记），
供后续字段抽取与切片复用。

规则顺序有意义：先删控制字符与页眉页脚（否则它们会被当成正文合并），
再做断行合并与全半角归一，最后才识别标题层级。
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

from app.doc.types import TextBlock

# ---------------------------------------------------------------- 正则与常量

CONTROL_CHARS = re.compile(r"[\u200b-\u200f\ufeff\x00-\x08\x0b\x0c\x0e-\x1f]")

PAGE_NUMBER_PATTERNS = [
    re.compile(r"^\s*[-–—]?\s*\d{1,4}\s*[-–—]?\s*$"),
    re.compile(r"^\s*第\s*\d{1,4}\s*页(\s*[/／]?\s*共?\s*\d{1,4}\s*页)?\s*$"),
    re.compile(r"^\s*\d{1,4}\s*[/／]\s*\d{1,4}\s*$"),
    re.compile(r"^\s*page\s*\d{1,4}\s*(of\s*\d{1,4})?\s*$", re.IGNORECASE),
]

BULLET_CHARS = "•●▪◾◽·✓✔◆■□➢➤➔»※"

# 列表起始标记：1. / 1) / (1) / 一、 / （一） / ① / -
LIST_START = re.compile(
    r"^\s*(\d{1,2}[.、)）]|[（(]\s*\d{1,2}\s*[)）]|[一二三四五六七八九十]{1,3}[、.)]|"
    r"[\u2460-\u2473]|[-*+•]\s)"
)

# 标题层级判定（按序号模式，字号/加粗在 PDF 里不可靠，见 §6.2 规则 10）
HEADING_PATTERNS: list[tuple[re.Pattern[str], int]] = [
    (re.compile(r"^第[一二三四五六七八九十]{1,3}[章篇部分]"), 1),
    (re.compile(r"^[一二三四五六七八九十]{1,3}、"), 1),
    (re.compile(r"^[（(]\s*[一二三四五六七八九十]{1,3}\s*[)）]"), 2),
    (re.compile(r"^\d{1,2}\s*[.、]\s*\S"), 3),
    (re.compile(r"^\d{1,2}\.\d{1,2}\s*\S"), 3),
]

# 全角转半角时保留的中文标点（规则 6：中文标点保持不变）
KEEP_FULLWIDTH = set("，。、；！？：…“”‘’《》〈〉【】〔〕")

# 行末不应合并的标点（出现这些说明句子结束）
SENTENCE_END = set("。！？!?：:；;…")

# 字段行标签，如 "姓名：张三" / "Education:"。这类行是结构，不是被折行的正文。
FIELD_LABEL = re.compile(r"^\s*[\u4e00-\u9fffA-Za-z/、（）()·\s]{1,12}\s*[:：]")

# 断行合并的最小长度门槛。
# 为什么必须有：简历是"短行结构"（姓名/电话/项目名各占一行且多数不带标点），
# 若不加门槛，规则 4 会把整份简历合并成一大段，后面字段抽取全废。
# 只有"较长且没有句末标点"的行才可能是被折行的句子。
MERGE_MIN_PREV_LEN = 24

# OCR 误识别纠正：仅在 suspicious 块内、且仅纠正单词内部
OCR_CONFUSIONS = [
    (re.compile(r"(?<=[A-Za-z])0(?=[A-Za-z])"), "O"),
    (re.compile(r"(?<=[A-Za-z])1(?=[A-Za-z])"), "l"),
    (re.compile(r"rn(?=[a-z])"), "m"),
    (re.compile(r"(?<=[A-Za-z])5(?=[A-Za-z])"), "S"),
]

_CJK = re.compile(r"[\u4e00-\u9fff]")
_WORDISH = re.compile(r"[A-Za-z0-9\u4e00-\u9fff]")


# -------------------------------------------------------------------- 规则实现

def strip_control_chars(text: str) -> str:
    """规则 1：删除零宽字符、BOM 与不可见控制符。"""
    return CONTROL_CHARS.sub("", text)


def normalize_fullwidth(text: str) -> str:
    """规则 6：数字、字母、括号、冒号转半角；中文标点保持不变。"""
    chars: list[str] = []
    for ch in text:
        code = ord(ch)
        if ch in KEEP_FULLWIDTH:
            chars.append(ch)
            continue
        # 全角 ASCII 区（！ 到 ～）映射到半角
        if 0xFF01 <= code <= 0xFF5E:
            chars.append(chr(code - 0xFEE0))
        elif code == 0x3000:  # 全角空格
            chars.append(" ")
        else:
            chars.append(ch)
    return "".join(chars)


def normalize_bullets(line: str) -> str:
    """规则 5：各种项目符号归一为 ``- ``。"""
    stripped = line.lstrip("\u3000 \t")
    if stripped and stripped[0] in BULLET_CHARS:
        return "- " + stripped[1:].lstrip()
    return line


def strip_page_numbers(lines: list[str]) -> list[str]:
    """规则 3：剔除页码行。"""
    out: list[str] = []
    for line in lines:
        if any(p.match(line) for p in PAGE_NUMBER_PATTERNS):
            continue
        out.append(line)
    return out


def strip_headers_footers(pages: list[list[str]], window: int = 3, threshold: float = 0.6) -> list[list[str]]:
    """规则 2：每页首尾各 ``window`` 行中，出现率超过 ``threshold`` 的行判为页眉页脚。

    统计口径是**页面数**而不是行出现次数：同一页里首尾窗口可能重叠（页面行数
    ≤ 2×window 时），按出现次数会把每行重复计一遍，导致短页被整页删光。
    只对多页文档生效（单页无从统计，硬删会误伤正文）。
    """
    if len(pages) < 2:
        return pages

    page_signatures: list[set[str]] = []
    for lines in pages:
        signatures = {_signature(line) for line in lines[:window]}
        signatures.update(_signature(line) for line in lines[-window:])
        signatures.discard("")
        page_signatures.append(signatures)

    counter: Counter[str] = Counter()
    for signatures in page_signatures:
        counter.update(signatures)

    required = max(2, math.ceil(len(pages) * threshold))
    repeated = {sig for sig, count in counter.items() if count >= required}
    if not repeated:
        return pages

    cleaned: list[list[str]] = []
    for lines in pages:
        kept = [
            line
            for idx, line in enumerate(lines)
            if not (
                (idx < window or idx >= len(lines) - window)
                and _signature(line) in repeated
            )
        ]
        cleaned.append(kept)
    return cleaned


def _signature(line: str) -> str:
    """页眉页脚比对用的归一化签名：去掉数字，避免“第 3 页”与“第 4 页”被当成不同行。"""
    return re.sub(r"\d+", "#", line.strip().lower())


def merge_broken_lines(lines: list[str]) -> list[str]:
    """规则 4 / 8：合并断行，并修复行末连字符断词。

    只在"确实是被折行的正文"时才合并，判定要同时满足：
    - 上一行没有句末标点；
    - 上一行足够长（≥ :data:`MERGE_MIN_PREV_LEN`）或以连字符结尾；
    - 当前行不是列表项、不是字段行（``姓名：`` 这类）、不是标题；
    - 上一行本身也不是字段行。
    """
    merged: list[str] = []
    for line in lines:
        current = line.rstrip()
        if not merged:
            merged.append(current)
            continue

        prev = merged[-1]
        should_merge = (
            bool(prev)
            and bool(current)
            and prev[-1] not in SENTENCE_END
            and (len(prev.strip()) >= MERGE_MIN_PREV_LEN or prev.rstrip().endswith("-"))
            and not _is_structural_line(current)
            and not _is_structural_line(prev)
        )

        if should_merge:
            if prev.endswith("-") and len(prev) >= 2 and prev[-2].isalpha() and current[:1].islower():
                merged[-1] = prev[:-1] + current.lstrip()
            elif _needs_space(prev[-1], current[0]):
                merged[-1] = prev + " " + current.lstrip()
            else:
                merged[-1] = prev + current.lstrip()
        else:
            merged.append(current)
    return merged


def _is_structural_line(line: str) -> bool:
    """结构行（字段/列表/标题）不参与断行合并。"""
    stripped = line.strip()
    if not stripped:
        return True
    if LIST_START.match(stripped) or _looks_like_heading(stripped):
        return True
    if FIELD_LABEL.match(stripped):
        return True
    # 极短且无标点的行（姓名、技能名、公司名）也按结构行处理
    return len(stripped) <= 12 and stripped[-1] not in "，、,;；"


def _needs_space(left: str, right: str) -> bool:
    """英文与英文合并时补空格；中文直接拼接（规则 4）。"""
    return left.isascii() and left.isalnum() and right.isascii() and right.isalnum()


def _looks_like_heading(line: str) -> bool:
    return any(p.match(line) for p, _ in HEADING_PATTERNS)


def collapse_whitespace(text: str) -> str:
    """规则 7：连续空格折为一个，连续空行折为两个。"""
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def fix_ocr_confusions(text: str) -> str:
    """规则 9：常见 OCR 混淆纠正（只在可疑块上调用，避免误伤正常文本）。"""
    for pattern, repl in OCR_CONFUSIONS:
        text = pattern.sub(repl, text)
    return text


def detect_heading(line: str) -> tuple[bool, int]:
    """规则 10：按序号模式判定标题层级。返回 (是否标题, 层级)。"""
    stripped = line.strip()
    if not stripped or len(stripped) > 40:
        return False, 0
    for pattern, level in HEADING_PATTERNS:
        if pattern.match(stripped):
            # 以句末标点结尾的多半是正文句子，不是标题
            if stripped[-1] in "。！？!?":
                return False, 0
            return True, level
    return False, 0


# ------------------------------------------------------------------ 对外入口

def clean_text(raw: str) -> tuple[str, list[TextBlock]]:
    """对纯文本执行完整清洗，返回（清洗后全文, 段落序列）。

    适用于 DOCX / 已合并的 PDF 文本；PDF 逐页处理请用 :func:`clean_pages`。
    """
    lines = raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    cleaned = _clean_line_list([lines])
    blocks = _to_blocks(cleaned)
    text = "\n".join(_join_lines(cleaned))
    return text, blocks


def clean_pages(pages: list[str], *, suspicious_texts: set[str] | None = None) -> tuple[str, list[TextBlock]]:
    """逐页清洗（能识别页眉页脚），返回（清洗后全文, 段落序列）。"""
    split_pages = [
        page.replace("\r\n", "\n").replace("\r", "\n").split("\n") for page in pages
    ]
    cleaned = _clean_line_list(split_pages, suspicious_texts=suspicious_texts or set())
    blocks = _to_blocks(cleaned)
    text = "\n".join(_join_lines(cleaned))
    return text, blocks


def _clean_line_list(
    pages: list[list[str]],
    *,
    suspicious_texts: set[str] | None = None,
) -> list[list[str]]:
    suspicious = suspicious_texts or set()
    result: list[list[str]] = []
    for page_lines in pages:
        lines: list[str] = []
        for line in page_lines:
            line = strip_control_chars(line)
            if line.strip() in suspicious:
                line = fix_ocr_confusions(line)
            lines.append(normalize_bullets(normalize_fullwidth(line)))
        lines = strip_page_numbers(lines)
        result.append(lines)
    result = strip_headers_footers(result)
    return [merge_broken_lines(p) for p in result]


def _join_lines(pages: list[list[str]]) -> list[str]:
    out: list[str] = []
    for lines in pages:
        out.extend(lines)
    return [line for line in _collapse(out)]


def _collapse(lines: list[str]) -> list[str]:
    text = collapse_whitespace("\n".join(lines))
    return text.split("\n") if text else []


def _to_blocks(pages: list[list[str]]) -> list[TextBlock]:
    blocks: list[TextBlock] = []
    for lines in pages:
        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue
            is_heading, level = detect_heading(stripped)
            if is_heading:
                blocks.append(TextBlock(text=stripped, block_type="title", level=level))
            elif stripped.startswith("- "):
                blocks.append(TextBlock(text=stripped[2:].strip(), block_type="list_item", level=2))
            else:
                blocks.append(TextBlock(text=stripped, block_type="paragraph"))
    return blocks


def text_stats(text: str) -> dict[str, float]:
    """统计有效字符占比与乱码率，供解析质量判定使用（设计书 §6.1）。"""
    if not text:
        return {"totalChars": 0, "effectiveRatio": 0.0, "garbageRatio": 0.0}
    total = len(text)
    effective = sum(
        1
        for ch in text
        if _WORDISH.match(ch) or unicodedata.category(ch).startswith("P") or ch.isspace()
    )
    garbage = sum(1 for ch in text if unicodedata.category(ch) in {"Co", "Cn"} or ch == "\ufffd")
    return {
        "totalChars": total,
        "effectiveRatio": effective / total,
        "garbageRatio": garbage / total,
    }


def count_cjk(text: str) -> int:
    """中文字符数，用于判断是否需要 OCR（英文简历与中文简历阈值不同）。"""
    return len(_CJK.findall(text))
