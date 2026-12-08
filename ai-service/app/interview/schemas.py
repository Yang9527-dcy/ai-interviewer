"""面试相关的数据结构（FR-05 / FR-06 / FR-07）。

字段命名与 ``docs/api/ai-service.yaml`` 对齐；``ApiModel`` 负责 snake_case ↔ camelCase。
"""

from __future__ import annotations

from typing import Literal

from app.models_base import ApiModel

QuestionLevel = Literal["L1", "L2", "L3"]
FollowupType = Literal["clarify", "deepen", "transfer", "counter"]

LEVEL_LABELS: dict[str, str] = {
    "L1": "基础概念（考察知识正确性）",
    "L2": "项目深挖（考察真实性与逻辑）",
    "L3": "场景迁移/设计（考察综合运用）",
}

FOLLOWUP_LABELS: dict[str, str] = {
    "clarify": "事实澄清（你说的 X 具体指什么）",
    "deepen": "原理深挖（为什么不用 Y）",
    "transfer": "场景迁移（如果数据量放大 100 倍）",
    "counter": "反例挑战（什么情况下这个方案会失效）",
}


class Question(ApiModel):
    question_id: str = ""
    stem: str = ""
    level: QuestionLevel = "L1"
    competency: str = ""
    key_points: list[str] = []
    scoring_focus: str = ""
    suggested_seconds: int = 120


class QuestionSetLLM(ApiModel):
    """模型返回的题目集合（不含 question_id，由代码统一分配）。"""

    questions: list[Question] = []


class FollowupDecision(ApiModel):
    should_followup: bool = False
    type: FollowupType | None = None
    question: str = ""
    reason: str = ""
    answer_quality: float = 0.0


class FollowupLLM(ApiModel):
    """模型判断的原始结果，规则约束在代码里追加。"""

    should_followup: bool = False
    type: FollowupType | None = None
    question: str = ""
    reason: str = ""
    answer_quality: float = 0.0
