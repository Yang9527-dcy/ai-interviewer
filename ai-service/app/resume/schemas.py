"""简历与岗位相关的数据结构（设计与 PRD FR-02 / FR-03 / FR-04 对应）。

``source_span`` 的语义：字段值在**清洗后原文**中的字符区间 ``[start, end)``，
由代码定位，不由模型给出——模型给的位置基本不可信，这是我们与"直接让模型输出坐标"
的关键区别。
"""

from __future__ import annotations

from typing import Literal

from app.models_base import ApiModel

CoverageLevel = Literal["none", "partial", "good"]

COVERAGE_FACTOR: dict[str, float] = {"none": 0.0, "partial": 0.5, "good": 1.0}


class Span(ApiModel):
    start: int
    end: int


# ---------------------------------------------------------------- 简历（FR-02）

class Education(ApiModel):
    school: str | None = None
    degree: str | None = None
    major: str | None = None
    period: str | None = None
    source_span: Span | None = None


class ProjectItem(ApiModel):
    name: str | None = None
    role: str | None = None
    stack: list[str] = []
    highlights: list[str] = []
    source_span: Span | None = None


class WorkItem(ApiModel):
    company: str | None = None
    title: str | None = None
    period: str | None = None
    highlights: list[str] = []
    source_span: Span | None = None


class ResumeProfile(ApiModel):
    """6 类字段。缺失一律为 ``null`` / 空列表，**禁止推测补全**。"""

    name: str | None = None
    contact: str | None = None
    educations: list[Education] = []
    skills: list[str] = []
    projects: list[ProjectItem] = []
    works: list[WorkItem] = []
    source_span: Span | None = None


# ---------------------------------------------------------------- 岗位（FR-03）

class Competency(ApiModel):
    name: str
    raw_weight: int = 3  # 原始 1~5
    weight: float = 0.0  # 归一化后
    focus: str | None = None
    expected_level: int = 3


class JobProfile(ApiModel):
    job_name: str = ""
    duty_summary: str = ""
    competencies: list[Competency] = []
    pitfalls: list[str] = []


# ---------------------------------------------------------------- 匹配（FR-04）

class CoverageItem(ApiModel):
    competency: str
    level: CoverageLevel = "none"
    reason: str = ""


class MatchLLMOut(ApiModel):
    """模型只负责"判断覆盖度 + 说理由"，分数由代码算——避免模型随口给 87 分。"""

    coverage: list[CoverageItem] = []
    gaps: list[str] = []
    reason: str = ""


class MatchResult(ApiModel):
    score: int = 0
    coverage: list[CoverageItem] = []
    gaps: list[str] = []
    reason: str = ""
