"""评分与报告（FR-09 / FR-10 / FR-14）。"""

from app.scoring.calibrate import IsotonicCalibrator, evaluate_calibration, mean_absolute_error
from app.scoring.evidence import (
    clamp_dimensions,
    detect_dont_know,
    detect_insufficient,
    is_verbatim,
    round_score,
    verify,
)
from app.scoring.points import extract_points
from app.scoring.report import build_report, normalize_weights, weighted_total
from app.scoring.rubric import (
    DIMENSIONS,
    DIMENSION_LABELS,
    MAX_SCORE,
    MIN_SCORE,
    RUBRIC_VERSION,
    render_rubric,
)
from app.scoring.sample import aggregate_samples, median_score, spread, stddev
from app.scoring.schemas import (
    DimensionScore,
    PointExtraction,
    ReportRequest,
    ReportResult,
    ScoreLLM,
    ScoreRequest,
    ScoreResult,
)
from app.scoring.score import score_answer, score_once

__all__ = [
    "DIMENSIONS",
    "DIMENSION_LABELS",
    "DimensionScore",
    "IsotonicCalibrator",
    "MAX_SCORE",
    "MIN_SCORE",
    "PointExtraction",
    "RUBRIC_VERSION",
    "ReportRequest",
    "ReportResult",
    "ScoreLLM",
    "ScoreRequest",
    "ScoreResult",
    "aggregate_samples",
    "build_report",
    "clamp_dimensions",
    "detect_dont_know",
    "detect_insufficient",
    "evaluate_calibration",
    "extract_points",
    "is_verbatim",
    "mean_absolute_error",
    "median_score",
    "normalize_weights",
    "render_rubric",
    "round_score",
    "score_answer",
    "score_once",
    "spread",
    "stddev",
    "verify",
    "weighted_total",
]
