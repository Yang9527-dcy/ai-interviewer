"""人岗匹配打分（FR-04）。

**分工原则：模型只判断"覆盖度"，代码算分数。**
理由：让模型直接输出 0~100 的分会让同一输入两次调用差出十几分（PRD 要求波动 ≤ 5 分）；
而"这项能力覆盖得怎么样"是模型擅长且有依据的判断，映射到分数用固定公式即可稳定。

分数公式（设计书 §6.10）：``score = 100 × Σ(weight_i × factor(level_i))``
``factor``：未覆盖 0 / 部分 0.5 / 良好 1.0。
"""

from __future__ import annotations

from loguru import logger

from app.llm.structured import complete_json
from app.resume.schemas import (
    COVERAGE_FACTOR,
    CoverageItem,
    JobProfile,
    MatchLLMOut,
    MatchResult,
    ResumeProfile,
)

PROMPT_VERSION = "v1"
MAX_GAPS = 3

_SYSTEM = """你是资深技术面试官。给定候选人简历摘要与岗位能力项，判断每项能力的覆盖程度。

铁律：
1. 只依据给出的简历内容判断，不臆测。
   简历没写 → 判 none；简历写了但没展开细节 → 判 partial；有具体项目或量化证据 → 判 good。
2. coverage 必须**逐项覆盖**岗位给出的每一个能力项，名称与输入完全一致，不能增删。
3. 不要输出分数，分数由系统计算。
4. gaps 最多 3 条，必须是「具体缺什么」，不要写「需要加强学习」这类空话。
5. 只输出一个 JSON 对象，不要代码围栏与解释文字。
"""

_USER_TEMPLATE = """请判断下面的简历对岗位能力项的覆盖度。

输出 JSON 结构（字段名必须完全一致）：
{{
  "coverage": [
    {{"competency": "<能力项名称，必须与输入完全一致>",
      "level": "none | partial | good",
      "reason": "<判断依据，引用简历里的具体信息>"}}
  ],
  "gaps": ["<关键差距 1>", "<关键差距 2>", "<关键差距 3>"],
  "reason": "<整体匹配结论，不超过 120 字>"
}}

岗位：{job_name}
能力项（共 {count} 项）：
{competencies}

简历摘要：
<<<
{resume}
>>>"""


def _resume_digest(profile: ResumeProfile, *, max_chars: int = 1200) -> str:
    """把结构化简历压成一段摘要。姓名与联系方式不参与匹配，避免任何与岗位无关的偏见。"""
    lines: list[str] = []
    if profile.skills:
        lines.append("技能：" + "、".join(profile.skills[:30]))
    for edu in profile.educations[:3]:
        parts = [p for p in (edu.school, edu.major, edu.degree, edu.period) if p]
        if parts:
            lines.append("教育：" + " / ".join(parts))
    for project in profile.projects[:5]:
        head = project.name or "项目"
        if project.stack:
            head += f"（{'、'.join(project.stack[:8])}）"
        lines.append("项目：" + head)
        lines.extend("  - " + h for h in project.highlights[:3])
    for work in profile.works[:3]:
        head = " / ".join(p for p in (work.company, work.title) if p)
        if head:
            lines.append("工作：" + head)
        lines.extend("  - " + h for h in work.highlights[:2])
    text = "\n".join(lines).strip() or "（简历结构化为空）"
    return text[:max_chars]


def _competency_digest(job: JobProfile) -> str:
    lines = []
    for item in job.competencies:
        line = f"- {item.name}（权重 {item.weight:.2f}，期望水平 {item.expected_level}/5"
        if item.focus:
            line += f"；考察点：{item.focus}"
        lines.append(line + "）")
    return "\n".join(lines) if lines else "（无能力项）"


def build_messages(profile: ResumeProfile, job: JobProfile) -> list[dict[str, str]]:
    user = _USER_TEMPLATE.format(
        job_name=job.job_name or "未命名岗位",
        count=len(job.competencies),
        competencies=_competency_digest(job),
        resume=_resume_digest(profile),
    )
    return [{"role": "system", "content": _SYSTEM}, {"role": "user", "content": user}]


async def match_resume(profile: ResumeProfile, job: JobProfile) -> MatchResult:
    """对一份简历与岗位做匹配。"""
    if not job.competencies:
        raise ValueError("岗位没有能力项，无法匹配")

    llm = await complete_json(
        build_messages(profile, job),
        schema=MatchLLMOut,
        task_type="match",
        temperature=0.3,
        max_tokens=1200,
        prompt_version=PROMPT_VERSION,
    )

    coverage = _align_coverage(job, llm.coverage)
    score = compute_score(job, coverage)
    gaps = [g.strip() for g in llm.gaps if g and g.strip()][:MAX_GAPS]

    logger.info(
        "人岗匹配完成 job={} score={} coverage={} gaps={}",
        job.job_name,
        score,
        {c.level for c in coverage},
        len(gaps),
    )
    return MatchResult(score=score, coverage=coverage, gaps=gaps, reason=llm.reason.strip()[:400])


def compute_score(job: JobProfile, coverage: list[CoverageItem]) -> int:
    """纯函数：按权重与覆盖系数算总分。抽出来单独可测。"""
    by_name = {c.competency: c for c in coverage}
    total = 0.0
    for item in job.competencies:
        hit = by_name.get(item.name)
        factor = COVERAGE_FACTOR.get(hit.level, 0.0) if hit else 0.0
        total += item.weight * factor
    return max(0, min(100, int(round(total * 100))))


def _align_coverage(job: JobProfile, coverage: list[CoverageItem]) -> list[CoverageItem]:
    """把模型给的覆盖度对齐到岗位能力项。

    模型偶尔会漏项或改名，这里按名称精确匹配后补 ``none``，
    保证"每一维都有结论"——否则前端条形图会缺轴。
    """
    by_name = {c.competency.strip(): c for c in coverage}
    aligned: list[CoverageItem] = []
    for item in job.competencies:
        hit = by_name.get(item.name.strip())
        if hit is None:
            aligned.append(
                CoverageItem(competency=item.name, level="none", reason="未在简历中找到相关证据")
            )
        else:
            hit.competency = item.name  # 统一回岗位侧名称
            aligned.append(hit)
    return aligned
