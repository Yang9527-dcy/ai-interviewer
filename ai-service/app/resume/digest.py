"""简历摘要工具。

抽出来单独放，是因为**题库生成**与**人岗匹配**都要把结构化简历压成一段摘要送进提示词，
两处各写一份必然会出现"匹配看到的信息和出题看到的不一样"这种问题。

摘要**不含姓名与联系方式**：匹配与出题都不需要它们，少送一份 PII 就少一份风险。
"""

from __future__ import annotations

from app.resume.schemas import ResumeProfile

DEFAULT_MAX_CHARS = 1200


def resume_digest(profile: ResumeProfile, *, max_chars: int = DEFAULT_MAX_CHARS) -> str:
    """把结构化简历压成一段适合放进提示词的摘要。"""
    lines: list[str] = []

    if profile.skills:
        lines.append("技能：" + "、".join(profile.skills[:30]))

    for education in profile.educations[:3]:
        parts = [p for p in (education.school, education.major, education.degree, education.period) if p]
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
