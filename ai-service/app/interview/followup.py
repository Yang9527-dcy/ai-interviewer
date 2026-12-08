"""动态追问（FR-07，核心创新点 1）。

结构是"规则触发 + 模型生成 + 规则约束"三层：
1. **触发判定**：先用便宜的规则判信号（太短、要点覆盖低、术语未展开），
   命中才调模型——否则每一轮都调模型，成本与时延都扛不住；
2. **追问生成**：模型产出追问类型与具体问题；
3. **规则约束**：重复、层级上限、质量停问全部在代码里强制，**不信模型自觉**。

三条禁止规则是硬约束，模型说什么都要被覆盖：
- 不得重复已问过的追问（相似度 ≥ 0.85 判重）；
- 同类型连续追问 ≤ 2 次；
- 单题追问总数 ≤ 5 层；
- 回答质量 ≥ 4.5 分停止追问。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from loguru import logger

from app.interview.schemas import FOLLOWUP_LABELS, FollowupDecision, FollowupLLM
from app.interview.similarity import find_duplicate, jaccard
from app.llm.prompt_store import store as prompt_store
from app.llm.structured import complete_json

PROMPT_VERSION = "v1"

MIN_ANSWER_CHARS = 40
MAX_DEPTH = 5
MAX_CONSECUTIVE_SAME_TYPE = 2
QUALITY_STOP = 4.5
DUP_THRESHOLD = 0.85
KEY_POINT_HIT_THRESHOLD = 0.3
KEY_POINT_COVERAGE_MIN = 0.5

# 出现的英文技术名词（大写或驼峰开头），用于判断"提了但没展开"
_TECH_TERM = re.compile(r"(?<![A-Za-z])[A-Z][A-Za-z0-9+#.]{2,}(?![A-Za-z])")
_EXPLAIN_MARKERS = ("因为", "由于", "通过", "用于", "用来", "实现了", "原理", "机制", "相比", "取舍", "适用于")

_SYSTEM = """你是资深技术面试官，负责判断候选人的当前回答是否需要追问。

可用追问类型：
- clarify   事实澄清：他说的 X 具体指什么
- deepen    原理深挖：为什么要这样做、为什么不用 Y
- transfer  场景迁移：如果数据量放大 100 倍会怎样
- counter   反例挑战：什么情况下这个方案会失效

判断原则：
1. 回答已经具体、完整、有取舍分析时，**不要追问**（宁可不问，也不要为了凑层数）。
2. 只在下列情况追问：答得太泛、缺少"是什么/为什么/怎么做"中的要素、提到技术名词但没展开、
   与岗位期望水平有明显差距。
3. 追问必须"就着他说的话"往下问，不能换一个无关话题。
4. 给出 answer_quality（0~5，可含 0.5），这是"这轮回答的整体质量"，
   评 4.5 分以上表示已经答得很好、不需要再追问。
5. 只输出一个 JSON 对象，不要代码围栏与解释文字。
"""

_USER_TEMPLATE = """当前题目：{stem}
考察能力项：{competency}
参考要点：{key_points}

候选人回答：
<<<
{answer}
>>>

已问过的追问（不要重复）：
{asked}

当前追问深度：{depth} / {max_depth}
规则前置信号：{signals}

输出 JSON 结构：
{{"should_followup": true|false,
  "type": "clarify|deepen|transfer|counter|null",
  "question": "<追问的完整问句>",
  "reason": "<为什么追问，一句话>",
  "answer_quality": <0~5 的数字>}}"""


@dataclass(slots=True)
class FollowupOutcome:
    decision: FollowupDecision
    signals: list[str] = field(default_factory=list)
    forced_stop: str = ""

    @property
    def followed_up(self) -> bool:
        return self.decision.should_followup


# ------------------------------------------------------------------ 触发信号

def trigger_signals(answer: str, key_points: list[str]) -> list[str]:
    """便宜的前置信号。命中越多越该追问；空列表表示"看起来答得不错"。"""
    text = (answer or "").strip()
    signals: list[str] = []

    if len(text) < MIN_ANSWER_CHARS:
        signals.append(f"回答过短（{len(text)} 字 < {MIN_ANSWER_CHARS}）")

    if key_points:
        hits = sum(1 for point in key_points if jaccard(point, text) >= KEY_POINT_HIT_THRESHOLD)
        coverage = hits / len(key_points)
        if coverage < KEY_POINT_COVERAGE_MIN:
            signals.append(f"参考要点覆盖不足（{coverage:.0%} < {KEY_POINT_COVERAGE_MIN:.0%}）")

    for term in _unexplained_terms(text)[:2]:
        signals.append(f"提到「{term}」但没展开")

    return signals


def _unexplained_terms(text: str) -> list[str]:
    """找出"出现了但没有解释"的技术名词。"""
    unexplained: list[str] = []
    for match in _TECH_TERM.finditer(text):
        term = match.group(0)
        window = text[match.end() : match.end() + 30]
        if any(marker in window for marker in _EXPLAIN_MARKERS):
            continue
        # 术语本身带解释性后缀的（如 SpringBoot实现）不算未展开
        if any(ch in term for ch in ("实现", "配置", "调优")):
            continue
        unexplained.append(term)
    return unexplained


# ------------------------------------------------------------------ 规则约束

def enforce_rules(
    decision: FollowupDecision,
    *,
    depth: int,
    asked: list[str],
    previous_types: list[str],
) -> tuple[FollowupDecision, str]:
    """把模型判断压进硬约束。返回（最终决策, 被强制停止的原因）。"""
    quality = max(0.0, min(5.0, float(decision.answer_quality or 0.0)))
    decision.answer_quality = quality

    if quality >= QUALITY_STOP:
        return _stop(decision, f"回答质量 {quality} ≥ {QUALITY_STOP}，停止追问")

    if depth >= MAX_DEPTH:
        return _stop(decision, f"追问已达上限 {MAX_DEPTH} 层")

    if not decision.should_followup:
        return decision, ""

    question = (decision.question or "").strip()
    if not question:
        return _stop(decision, "追问内容为空")

    duplicate = find_duplicate(question, asked, DUP_THRESHOLD)
    if duplicate:
        return _stop(decision, f"与已问过的追问重复：{duplicate[:30]}…")

    if previous_types and _trailing_same(previous_types) >= MAX_CONSECUTIVE_SAME_TYPE:
        return _stop(
            decision,
            f"同类型追问已连续 {MAX_CONSECUTIVE_SAME_TYPE} 次（{previous_types[-1]}），换角度由下一题承担",
        )

    decision.question = question
    if decision.type not in FOLLOWUP_LABELS:
        decision.type = "clarify"
    return decision, ""


def _stop(decision: FollowupDecision, reason: str) -> tuple[FollowupDecision, str]:
    stopped = FollowupDecision(
        should_followup=False,
        type=decision.type,
        question="",
        reason=reason,
        answer_quality=decision.answer_quality,
    )
    return stopped, reason


def _trailing_same(types: list[str]) -> int:
    """末尾连续相同类型的个数。"""
    if not types:
        return 0
    last = types[-1]
    count = 0
    for item in reversed(types):
        if item != last:
            break
        count += 1
    return count


# ------------------------------------------------------------------ 对外入口

async def decide_followup(
    *,
    question_stem: str,
    competency: str,
    key_points: list[str],
    answer: str,
    asked: list[str] | None = None,
    previous_types: list[str] | None = None,
    depth: int = 0,
) -> FollowupOutcome:
    """判断是否追问，并在需要时生成追问问句。"""
    asked = [a for a in (asked or []) if a and a.strip()]
    previous_types = [t for t in (previous_types or []) if t]

    signals = trigger_signals(answer, key_points)
    messages = _build_messages(
        question_stem=question_stem,
        competency=competency,
        key_points=key_points,
        answer=answer,
        asked=asked,
        depth=depth,
        signals=signals,
    )

    llm = await complete_json(
        messages,
        schema=FollowupLLM,
        task_type="followup",
        temperature=0.7,
        max_tokens=600,
        prompt_version=PROMPT_VERSION,
    )

    decision = FollowupDecision(
        should_followup=llm.should_followup,
        type=llm.type,
        question=llm.question,
        reason=llm.reason,
        answer_quality=llm.answer_quality,
    )

    final, forced_stop = enforce_rules(
        decision, depth=depth, asked=asked, previous_types=previous_types
    )

    logger.info(
        "追问判定 stem={} should={} type={} quality={} signals={} stop={}",
        question_stem[:20],
        final.should_followup,
        final.type,
        final.answer_quality,
        len(signals),
        forced_stop or "-",
    )
    return FollowupOutcome(decision=final, signals=signals, forced_stop=forced_stop)


def _build_messages(
    *,
    question_stem: str,
    competency: str,
    key_points: list[str],
    answer: str,
    asked: list[str],
    depth: int,
    signals: list[str],
) -> list[dict[str, str]]:
    user = _USER_TEMPLATE.format(
        stem=question_stem or "（未知题目）",
        competency=competency or "（未标注）",
        key_points="；".join(key_points) if key_points else "（无）",
        answer=answer or "（空回答）",
        asked="\n".join(f"- {item}" for item in asked) if asked else "（还没有追问过）",
        depth=depth,
        max_depth=MAX_DEPTH,
        signals="；".join(signals) if signals else "（无明显问题信号，倾向不追问）",
    )
    # code = followup.system，可在管理端改；模板里允许使用 {max_depth} 占位符
    system = prompt_store.get("followup.system", _SYSTEM)
    try:
        system = system.replace("{max_depth}", str(MAX_DEPTH))
    except Exception:  # noqa: BLE001 - 替换失败不影响主流程
        system = _SYSTEM
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]
