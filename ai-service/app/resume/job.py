"""岗位画像抽取（FR-03）。

能力项数量是硬约束：**5~8 项**。
- 少于 5：区分度不够，题库与评分都会塌；
- 多于 8：题库生成与评分的注意力被摊薄，实际效果更差。

模型给多了我们截断（保留权重最高的），给少了只警告不编造——
"编造一个能力项"比"少一个"危害大得多。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from loguru import logger

from app.llm.structured import complete_json, schema_hint
from app.resume.schemas import Competency, JobProfile

PROMPT_VERSION = "v1"
MIN_COMPETENCIES = 5
MAX_COMPETENCIES = 8
MAX_DUTY_SUMMARY = 120

_SYSTEM = """你是岗位能力模型专家。给定一段 JD（岗位描述），输出结构化岗位画像。

铁律：
1. 能力项必须是"可被面试问题考察的能力"，例如"Java 并发编程"、"分布式事务"、
   "需求拆解"，而不是"工作认真"这类无法验证的表述。
2. 能力项数量必须是 5 到 8 个之间。
3. 每项给出 raw_weight（1~5 的整数，表示相对重要度）与 expected_level（1~5）。
4. weight 字段留空或填 0，由系统统一归一化，不要自己算百分比。
5. duty_summary 不超过 120 个汉字。
6. pitfalls 写"不适合该岗位的典型回答特征"，2~4 条。
7. 只输出一个 JSON 对象，不要代码围栏与解释文字。
"""

_USER_TEMPLATE = """请为下面这份 JD 生成岗位画像。

输出 JSON 结构（字段名必须完全一致）：
{schema}

JD 原文：
<<<
{jd}
>>>"""


@dataclass(slots=True)
class JobOutcome:
    profile: JobProfile
    warnings: list[str] = field(default_factory=list)
    trimmed: int = 0


def build_messages(jd_text: str) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": _SYSTEM},
        {"role": "user", "content": _USER_TEMPLATE.format(schema=schema_hint(JobProfile), jd=jd_text)},
    ]


async def build_job_profile(jd_text: str) -> JobOutcome:
    """从 JD 文本构建岗位画像。"""
    text = (jd_text or "").strip()
    if not text:
        raise ValueError("JD 文本为空")

    profile = await complete_json(
        build_messages(text),
        schema=JobProfile,
        task_type="job.profile",
        temperature=0.2,
        max_tokens=1500,
        prompt_version=PROMPT_VERSION,
    )

    warnings: list[str] = []
    trimmed = 0

    profile.competencies = _dedupe(profile.competencies)
    if len(profile.competencies) > MAX_COMPETENCIES:
        trimmed = len(profile.competencies) - MAX_COMPETENCIES
        profile.competencies.sort(key=lambda c: (c.raw_weight, c.expected_level), reverse=True)
        profile.competencies = profile.competencies[:MAX_COMPETENCIES]
        warnings.append(f"能力项超过上限，已按重要度截断 {trimmed} 项")
    if len(profile.competencies) < MIN_COMPETENCIES:
        warnings.append(
            f"能力项只有 {len(profile.competencies)} 项（建议 {MIN_COMPETENCIES}~{MAX_COMPETENCIES} 项），"
            "建议补充 JD 细节后重试；系统不会自动编造能力项"
        )

    profile.competencies = normalize_weights(profile.competencies)
    for item in profile.competencies:
        item.expected_level = max(1, min(5, int(item.expected_level or 3)))
        item.raw_weight = max(1, min(5, int(item.raw_weight or 3)))

    profile.duty_summary = (profile.duty_summary or "").strip()[:MAX_DUTY_SUMMARY]
    profile.pitfalls = [p.strip() for p in profile.pitfalls if p and p.strip()][:4]
    profile.job_name = (profile.job_name or "").strip()

    if not profile.job_name:
        warnings.append("未能识别岗位名称，已留空，可由用户在页面上补填")

    logger.info(
        "岗位画像完成 job={} competencies={} trimmed={} warnings={}",
        profile.job_name,
        len(profile.competencies),
        trimmed,
        len(warnings),
    )
    return JobOutcome(profile=profile, warnings=warnings, trimmed=trimmed)


def normalize_weights(competencies: list[Competency]) -> list[Competency]:
    """把 raw_weight 归一化为和为 1 的 weight。

    先按 1~5 夹取再求和：模型偶尔会给出 10 这类越界值，若直接参与归一化，
    权重口径会与后面 ``expected_level/raw_weight`` 的夹取不一致。
    用整数求和后统一除，避免逐个相除的累积误差；最后一个按残差补齐，
    保证严格和为 1（前端要拿它显示百分比，差 0.01 都会显示成 99.99%）。
    """
    if not competencies:
        return []

    def raw_weight(item: Competency) -> int:
        return max(1, min(5, int(item.raw_weight or 1)))

    total = sum(raw_weight(item) for item in competencies)
    if total <= 0:
        even = round(1 / len(competencies), 4)
        for item in competencies:
            item.weight = even
        return competencies

    accumulated = 0.0
    for index, item in enumerate(competencies):
        if index == len(competencies) - 1:
            item.weight = round(1.0 - accumulated, 4)
        else:
            item.weight = round(raw_weight(item) / total, 4)
            accumulated = round(accumulated + item.weight, 4)
    return competencies


def _dedupe(competencies: list[Competency]) -> list[Competency]:
    seen: set[str] = set()
    out: list[Competency] = []
    for item in competencies:
        name = (item.name or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        item.name = name
        out.append(item)
    return out
