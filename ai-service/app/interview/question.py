"""分层题库生成（FR-05）。

三条硬约束：
1. **三层结构**：L1 基础概念 / L2 项目深挖 / L3 场景迁移，默认 3:4:3。
2. **每题可追溯到能力项**：generated.competency 必须来自岗位画像里的能力项，
   追溯不到的要标出来——否则"为什么问这题"在报告里就说不清。
3. **重复率 ≤ 10%**：用字符二元组 Jaccard 去重（阈值 0.9），
   刻意不用模型判断，因为那会让"重复率"这个验收指标每次跑出来都不一样。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from loguru import logger

from app.interview.schemas import LEVEL_LABELS, Question, QuestionSetLLM
from app.interview.similarity import jaccard
from app.llm.structured import complete_json, schema_hint
from app.resume.digest import resume_digest
from app.resume.schemas import JobProfile, ResumeProfile

PROMPT_VERSION = "v1"

DEFAULT_RATIO: dict[str, int] = {"L1": 3, "L2": 4, "L3": 3}
MIN_QUESTIONS = 6
MAX_QUESTIONS = 14
# PRD 的验收口径是"题干语义相似度 > 0.9 视为重复"，但那是语义模型的口径。
# 这里用字符二元组 Jaccard 做**确定性代理指标**，它对改写型重复会系统性低估，
# 因此把阈值下调到 0.85 作为等效近似（另加"包含判定"兜住近乎逐字重复）。
# 不直接上 Embedding 的理由见 :mod:`app.interview.similarity`。
DUPLICATE_THRESHOLD = 0.85
MAX_DUPLICATE_RATE = 0.1
KEY_POINT_MIN = 3
KEY_POINT_MAX = 5
SECONDS_RANGE = (60, 300)

_SYSTEM = """你是资深技术面试官，负责按岗位能力模型设计面试题。

铁律：
1. 题目分三层：L1 基础概念、L2 项目深挖、L3 场景迁移/设计。按其要求的数量分布产出。
2. **每道题必须标注 competency，且该名称必须与给定能力项列表中的某一项完全一致**，
   不允许自创能力项名称。
3. key_points 写 3~5 条「答对这题应该覆盖的要点」，要具体（例如"能说出 Redis 持久化两种方式及取舍"），
   不要写"回答完整"这类空话。
4. L2 必须基于简历里的真实项目，题干要引用项目名或技术栈，不要泛泛而问。
5. L3 必须是场景迁移或设计题，考察综合运用，不要与 L1 重复。
6. 不要输出 question_id，由系统统一分配。
7. 只输出一个 JSON 对象，不要代码围栏与解释文字。
"""

_USER_TEMPLATE = """请为下面的岗位与候选人设计 {count} 道面试题。

题目数量分布（必须满足）：{distribution}

岗位：{job_name}
职责摘要：{duty_summary}

能力项（competency 只能从下面选）：
{competencies}

候选人简历摘要：
<<<
{resume}
>>>

{knowledge_block}
输出 JSON 结构（字段名必须完全一致）：
{schema}"""


@dataclass(slots=True)
class QuestionOutcome:
    questions: list[Question]
    warnings: list[str] = field(default_factory=list)
    duplicate_rate: float = 0.0
    distribution: dict[str, int] = field(default_factory=dict)


def split_counts(total: int) -> dict[str, int]:
    """按 3:4:3 分配题量；余数优先补给 L2（项目深挖最能验证真实性）。"""
    total = max(MIN_QUESTIONS, min(MAX_QUESTIONS, total))
    weight_sum = sum(DEFAULT_RATIO.values())
    counts = {level: total * weight // weight_sum for level, weight in DEFAULT_RATIO.items()}

    remainder = total - sum(counts.values())
    order = ["L2", "L1", "L3"]
    index = 0
    while remainder > 0:
        counts[order[index % len(order)]] += 1
        remainder -= 1
        index += 1
    return counts


def _competency_digest(job: JobProfile) -> str:
    if not job.competencies:
        return "（岗位没有能力项）"
    lines = []
    for item in job.competencies:
        line = f"- {item.name}（权重 {item.weight:.2f}，期望水平 {item.expected_level}/5"
        if item.focus:
            line += f"；考察点：{item.focus}"
        lines.append(line + "）")
    return "\n".join(lines)


def build_messages(
    job: JobProfile,
    resume: ResumeProfile,
    count: int,
    distribution: dict[str, int],
    knowledge_context: str = "",
) -> list[dict[str, str]]:
    dist_text = "、".join(f"{level} {distribution[level]} 道（{LEVEL_LABELS[level]}）" for level in ("L1", "L2", "L3"))
    knowledge_block = ""
    if knowledge_context.strip():
        # 有知识依据时明确告诉模型"可引用但要改写"，并要求题干里不出现 [K1] 这类编号，
        # 否则候选人会看到"根据 [K2]…"这种明显是拼接出来的题面。
        knowledge_block = (
            "参考知识片段（可用其术语与要点来保证题目的专业性；"
            "不要逐字照抄，也不要在题干中出现片段编号）：\n"
            f"<<<\n{knowledge_context.strip()}\n>>>\n"
        )
    user = _USER_TEMPLATE.format(
        count=count,
        distribution=dist_text,
        job_name=job.job_name or "未命名岗位",
        duty_summary=job.duty_summary or "—",
        competencies=_competency_digest(job),
        resume=resume_digest(resume),
        knowledge_block=knowledge_block,
        schema=schema_hint(QuestionSetLLM),
    )
    return [{"role": "system", "content": _SYSTEM}, {"role": "user", "content": user}]


async def generate_questions(
    job: JobProfile,
    resume: ResumeProfile,
    *,
    scene: str = "screening",
    question_count: int = 8,
    knowledge_context: str = "",
) -> QuestionOutcome:
    """生成题库。"""
    if not job.competencies:
        raise ValueError("岗位没有能力项，无法生成题目")

    count = max(MIN_QUESTIONS, min(MAX_QUESTIONS, question_count))
    distribution = split_counts(count)

    raw = await complete_json(
        build_messages(job, resume, count, distribution, knowledge_context),
        schema=QuestionSetLLM,
        task_type="question.generate",
        temperature=0.8,
        max_tokens=3000,
        prompt_version=PROMPT_VERSION,
    )

    warnings: list[str] = []
    cleaned, invalid = _normalize(raw.questions, job)
    if invalid:
        warnings.append(f"{invalid} 道题的能力项无法追溯到岗位画像，已标注为未映射")

    kept, dropped, duplicate_rate = _dedupe(cleaned)
    if dropped:
        warnings.append(f"检测到 {dropped} 道重复题（相似度 ≥ {DUPLICATE_THRESHOLD}），已剔除")
    if duplicate_rate > MAX_DUPLICATE_RATE:
        warnings.append(f"重复率 {duplicate_rate:.0%} 超过阈值 {MAX_DUPLICATE_RATE:.0%}，建议重新生成")

    if len(kept) > count:
        kept = _trim_to_count(kept, distribution)

    actual = _distribution(kept)
    for level in ("L1", "L2", "L3"):
        if actual.get(level, 0) == 0:
            warnings.append(f"缺少 {level} 层题目（{LEVEL_LABELS[level]}）")

    if len(kept) < count:
        warnings.append(f"题目数量不足：请求 {count} 道，实际 {len(kept)} 道（模型返回不足，未编造补足）")
    if actual != distribution:
        warnings.append(f"题目层级分布与要求不一致（要求 {distribution}，实际 {actual}）")
    if len(kept) < MIN_QUESTIONS:
        warnings.append(f"有效题目只有 {len(kept)} 道，少于建议下限 {MIN_QUESTIONS} 道，建议重新生成")

    logger.info(
        "题库生成完成 scene={} requested={} generated={} dupRate={:.0%} dist={}",
        scene, count, len(kept), duplicate_rate, actual,
    )

    return QuestionOutcome(
        questions=kept,
        warnings=warnings,
        duplicate_rate=round(duplicate_rate, 4),
        distribution=actual,
    )


# ------------------------------------------------------------------ 清洗与去重

def _normalize(questions: list[Question], job: JobProfile) -> tuple[list[Question], int]:
    """字段规整 + 能力项追溯 + question_id 分配。"""
    valid_names = {c.name.strip() for c in job.competencies}
    out: list[Question] = []
    invalid = 0

    for item in questions:
        stem = (item.stem or "").strip()
        if not stem:
            continue

        level = item.level if item.level in ("L1", "L2", "L3") else "L1"
        competency = (item.competency or "").strip()
        if competency not in valid_names:
            invalid += 1
            competency = f"未映射：{competency or '空'}"

        points = [p.strip() for p in (item.key_points or []) if p and p.strip()]
        if len(points) > KEY_POINT_MAX:
            points = points[:KEY_POINT_MAX]
        low, high = SECONDS_RANGE
        seconds = item.suggested_seconds or 120
        seconds = max(low, min(high, int(seconds)))

        out.append(
            Question(
                question_id="",
                stem=stem,
                level=level,  # type: ignore[arg-type]
                competency=competency,
                key_points=points,
                scoring_focus=(item.scoring_focus or "").strip(),
                suggested_seconds=seconds,
            )
        )

    for index, item in enumerate(out, start=1):
        item.question_id = f"Q{index:02d}"
    return out, invalid


def _dedupe(questions: list[Question]) -> tuple[list[Question], int, float]:
    """按题干相似度去重，返回（保留项, 剔除数, 重复率）。"""
    kept: list[Question] = []
    dropped = 0
    for item in questions:
        if any(jaccard(item.stem, existing.stem) >= DUPLICATE_THRESHOLD for existing in kept):
            dropped += 1
            continue
        kept.append(item)

    # 重新编号，保证 Q01..Qnn 连续
    for index, item in enumerate(kept, start=1):
        item.question_id = f"Q{index:02d}"

    total = len(questions)
    rate = dropped / total if total else 0.0
    return kept, dropped, rate


def _distribution(questions: list[Question]) -> dict[str, int]:
    counts = {"L1": 0, "L2": 0, "L3": 0}
    for item in questions:
        counts[item.level] = counts.get(item.level, 0) + 1
    return counts


def _trim_to_count(questions: list[Question], distribution: dict[str, int]) -> list[Question]:
    """模型给多了：按各层配额裁剪到请求题量，而不是把多出来的题全塞给前端。"""
    quota = dict(distribution)
    chosen: set[int] = set()
    for index, item in enumerate(questions):
        if quota.get(item.level, 0) > 0:
            chosen.add(index)
            quota[item.level] -= 1

    # 某一层不足时，用其他层的题按原顺序补齐，保证题量对得上请求
    if len(chosen) < sum(distribution.values()):
        for index in range(len(questions)):
            if len(chosen) >= sum(distribution.values()):
                break
            chosen.add(index)

    kept = [item for index, item in enumerate(questions) if index in chosen]
    for index, item in enumerate(kept, start=1):
        item.question_id = f"Q{index:02d}"
    return kept
