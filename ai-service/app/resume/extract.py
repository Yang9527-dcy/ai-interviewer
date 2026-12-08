"""简历结构化抽取（FR-02）。

四条硬约束，来自 PRD 复述：
1. **输出受 JSON Schema 约束**，解析失败按四级降级处理（见 :mod:`app.llm.structured`）；
2. **无该字段返回 null**，绝不允许"猜一个"；
3. 每个字段值必须能在原文中定位，位置由代码计算（``source_span``）；
4. 超长简历（> 8000 字）分块抽取后再合并，最多 3 块，避免单次提示词失控。

送给模型的是**脱敏文本**（``masked_text``）；span 定位在**原文**（``raw_text``）上做。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from loguru import logger

from app.doc.pipeline import DocumentContent
from app.llm.json_utils import loads_tolerant, summarize_validation_error
from app.llm.structured import StructuredOutputError, complete_json, schema_hint
from app.resume.schemas import Education, ProjectItem, ResumeProfile, Span, WorkItem

PROMPT_VERSION = "v1"
MAX_CHARS_PER_CHUNK = 8000
CHUNK_SIZE = 6000
CHUNK_OVERLAP = 500
MAX_CHUNKS = 3

_SYSTEM = """你是一个严谨的简历信息抽取引擎。你的任务是把简历文本转成 JSON。

铁律：
1. 只输出简历中**明确写出**的信息。没有就填 null 或空数组，**绝不允许推测、补全、编造**。
2. 不要输出 source_span、位置、坐标类字段。
3. 技能列表只放具体技术名词（如 Java、Redis、PyTorch），不要把整句职责塞进去。
4. 项目与工作经历只保留简历里出现的条目，不要合并、不要改写标题。
5. 只输出一个 JSON 对象，不要 Markdown 代码围栏，不要任何解释性文字。
"""

_USER_TEMPLATE = """请从下面的简历文本中抽取信息。

要求输出的 JSON 结构（字段名必须完全一致）：
{schema}

简历文本：
<<<
{text}
>>>"""


@dataclass(slots=True)
class ExtractOutcome:
    profile: ResumeProfile
    chunks: int = 1
    warnings: list[str] = field(default_factory=list)
    degraded: bool = False


def build_messages(text: str) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": _SYSTEM},
        {
            "role": "user",
            "content": _USER_TEMPLATE.format(schema=schema_hint(ResumeProfile), text=text),
        },
    ]


async def extract_profile(content: DocumentContent) -> ExtractOutcome:
    """抽取简历结构化字段。

    :param content: :class:`app.doc.pipeline.DocumentContent`（含原文与脱敏文本）
    """
    raw_text = content.parsed.text
    masked_text = content.masked_text or raw_text
    warnings = list(content.parsed.warnings)
    if content.mask.residuals:
        warnings.append("脱敏后仍有疑似 PII 残留，请人工核对")

    chunks = _split_chunks(masked_text)
    profiles: list[ResumeProfile] = []
    degraded = False

    for index, chunk in enumerate(chunks, start=1):
        try:
            profiles.append(
                await complete_json(
                    build_messages(chunk),
                    schema=ResumeProfile,
                    task_type="resume.parse",
                    temperature=0.1,
                    max_tokens=2000,
                    prompt_version=f"{PROMPT_VERSION}-chunk{index}",
                )
            )
        except StructuredOutputError as exc:
            degraded = True
            warnings.append(f"第 {index} 段结构化失败，已跳过：{exc}")
            logger.warning("简历抽取降级 chunk={} reason={}", index, exc)

    if not profiles:
        raise StructuredOutputError("全部文本块抽取失败，无法得到结构化结果")

    merged = _merge_profiles(profiles) if len(profiles) > 1 else profiles[0]
    if len(chunks) > 1:
        warnings.append(f"文本较长（{len(masked_text)} 字），已分为 {len(chunks)} 段抽取并合并")

    _fill_spans(merged, raw_text)
    merged.educations = [e for e in merged.educations if any([e.school, e.degree, e.major])]
    merged.projects = [p for p in merged.projects if p.name or p.highlights]
    merged.works = [w for w in merged.works if w.company or w.title]

    return ExtractOutcome(profile=merged, chunks=len(chunks), warnings=warnings, degraded=degraded)


# ------------------------------------------------------------------ 分块与合并

def _split_chunks(text: str) -> list[str]:
    """按长度切块，带重叠。短文本直接返回单块。"""
    if len(text) <= MAX_CHARS_PER_CHUNK:
        return [text]

    chunks: list[str] = []
    start = 0
    while start < len(text) and len(chunks) < MAX_CHUNKS:
        end = min(start + CHUNK_SIZE, len(text))
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = end - CHUNK_OVERLAP
    return chunks


def _merge_profiles(profiles: Sequence[ResumeProfile]) -> ResumeProfile:
    """多块合并：标量取首个非空，列表按业务键去重。"""
    merged = ResumeProfile()
    for profile in profiles:
        merged.name = merged.name or profile.name
        merged.contact = merged.contact or profile.contact
        merged.educations.extend(profile.educations)
        merged.skills.extend(profile.skills)
        merged.projects.extend(profile.projects)
        merged.works.extend(profile.works)

    merged.educations = _dedup(merged.educations, lambda e: (e.school or "", e.major or ""))
    merged.projects = _dedup(merged.projects, lambda p: (p.name or "",))
    merged.works = _dedup(merged.works, lambda w: (w.company or "", w.title or ""))
    merged.skills = list(dict.fromkeys(s.strip() for s in merged.skills if s and s.strip()))
    return merged


def _dedup(items: Sequence[object], key) -> list:
    seen: set[tuple] = set()
    out: list = []
    for item in items:
        try:
            signature = key(item)
        except Exception:  # noqa: BLE001 - 防御性
            signature = (str(item),)
        if signature in seen or not any(signature):
            continue
        seen.add(signature)
        out.append(item)
    return out


# ------------------------------------------------------------------- span 定位

def _fill_spans(profile: ResumeProfile, raw_text: str) -> None:
    """在原文中定位字段值，写入 source_span。定位不到就留空，不瞎猜。"""
    if profile.name:
        profile.source_span = locate(raw_text, profile.name)
    for education in profile.educations:
        education.source_span = (
            locate(raw_text, education.school)
            or locate(raw_text, education.major)
            or locate(raw_text, education.degree)
        )
    for project in profile.projects:
        project.source_span = locate(raw_text, project.name) or _span_of_first(raw_text, project.highlights)
    for work in profile.works:
        work.source_span = locate(raw_text, work.company) or locate(raw_text, work.title)


def locate(text: str, needle: str | None) -> Span | None:
    """返回 needle 在 text 中首次出现的区间；找不到返回 None。"""
    if not needle:
        return None
    needle = needle.strip()
    if not needle:
        return None
    index = text.find(needle)
    if index < 0:
        return None
    return Span(start=index, end=index + len(needle))


def _span_of_first(text: str, candidates: Sequence[str]) -> Span | None:
    for candidate in candidates:
        span = locate(text, candidate)
        if span:
            return span
    return None


# ------------------------------------------------------------------ 兜底工具

def rule_based_fallback(text: str) -> ResumeProfile:
    """规则模板降级：四级降级里的最后一层。

    只做最保守的事——照抄前几行可能的姓名、正则找邮箱/电话，其余留空。
    宁可交出一份字段大量为 null 的结果，也不交一份编造的结果。
    """
    import re

    profile = ResumeProfile()
    head = [line.strip() for line in text.splitlines() if line.strip()][:5]
    for line in head:
        if re.fullmatch(r"[\u4e00-\u9fff]{2,4}", line):
            profile.name = line
            break

    email = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text)
    phone = re.search(r"(?<!\d)1[3-9]\d{9}(?!\d)", text)
    parts = [p for p in (phone.group(0) if phone else None, email.group(0) if email else None) if p]
    if parts:
        profile.contact = " / ".join(parts)

    _fill_spans(profile, text)
    logger.warning("简历抽取降级为规则模板，字段完整度为最低保证")
    return profile


def safe_validate(payload: dict) -> ResumeProfile | None:
    """给"模型输出半对"的场景一个软着陆：能过就过，过不了返回 None。"""
    try:
        return ResumeProfile.model_validate(payload)
    except Exception as exc:  # noqa: BLE001
        logger.warning("简历输出校验失败：{}", summarize_validation_error(exc))
        return None


def parse_raw_output(raw: str) -> ResumeProfile | None:
    """从原始字符串尽量解析（供测试与离线回放使用）。"""
    try:
        return safe_validate(loads_tolerant(raw))
    except Exception:  # noqa: BLE001
        return None
