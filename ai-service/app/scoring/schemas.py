"""评分相关的数据结构（FR-09 / FR-10 / FR-14）。"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from app.models_base import ApiModel

Confidence = Literal["high", "medium", "low"]


class DimensionScore(ApiModel):
    """单个维度的得分与依据。``evidence`` 必须是**逐字引用**候选人回答。"""

    score: float = 3.0
    evidence: list[str] = []
    reason: str = ""


class PointExtraction(ApiModel):
    """阶段一：要点抽取。先抽要素再打分，避免"一步到位"的主观拍分。"""

    hit_points: list[str] = []
    missed_points: list[str] = []
    evidence: list[str] = []
    off_topic: bool = False


class ScoreLLM(ApiModel):
    """阶段二：模型返回的分维结果。"""

    dimensions: dict[str, DimensionScore] = {}
    key_points_hit: list[str] = []
    key_points_missed: list[str] = []
    suggestions: list[str] = []
    confidence: Confidence = "medium"


class ScoreResult(ApiModel):
    """对外输出（契约里的 ScoreResult）。"""

    question_id: str = ""
    dimensions: dict[str, DimensionScore] = {}
    key_points_hit: list[str] = []
    key_points_missed: list[str] = []
    suggestions: list[str] = []
    confidence: Confidence = "medium"
    insufficient_info: bool = False

    # 以下为额外诊断字段，便于实验与排错（不是契约必需项，但很有用）
    evidence_verified: bool = True
    samples: int = 1
    score_spread: float = 0.0
    degraded: bool = False
    # 本次评分用的增强档位（L0~L4）与是否真的做了校准，实验报告要对得上
    tier: str = "L2"
    calibrated: bool = False


class ScoreRequest(ApiModel):
    question_id: str = ""
    question: str = ""
    answer: str = ""
    key_points: list[str] = []
    rubric_version: str = "v1"
    sample_times: int = Field(default=1, ge=1, le=3)
    # 评分增强阶梯（E2 消融实验的开关）：
    #   L0 纯 rubric 直接打分
    #   L1 + 两阶段（要点抽取）与证据强制
    #   L2 + 边界 Few-shot
    #   L3 + 多次采样取中位
    #   L4 + 分数校准
    # 默认 L2 = 当前线上行为；L0/L1 用于消融，不可用于正式评分。
    tier: str = "L2"


class ReportRequest(ApiModel):
    session_id: str = ""
    weights: dict[str, float] = {
        "knowledge": 0.30,
        "logic": 0.25,
        "fit": 0.35,
        "expression": 0.10,
    }
    scores: list[ScoreResult] = []


class ReportResult(ApiModel):
    total_score: float = 0.0
    dimensions: dict[str, float] = {}
    strengths: list[str] = []
    weaknesses: list[str] = []
    suggestions: list[str] = []
    summary: str = ""
    weights: dict[str, float] = {}
    # 分数分布标准差：低于 0.6 视为评分坍缩（PRD R17）
    score_stddev: float = 0.0
    collapsed: bool = False
