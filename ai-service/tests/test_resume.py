"""岗位画像与人岗匹配的回归用例。"""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["LLM_PROVIDER"] = "mock"

from app.resume.job import build_job_profile, normalize_weights  # noqa: E402
from app.resume.match import _fill_gaps, match_resume  # noqa: E402
from app.resume.schemas import Competency, CoverageItem, JobProfile, ResumeProfile  # noqa: E402


class WeightTest(unittest.TestCase):
    def test_raw_weight_clamped_before_normalize(self) -> None:
        competencies = [Competency(name="a", raw_weight=10), Competency(name="b", raw_weight=1)]
        normalize_weights(competencies)
        self.assertAlmostEqual(competencies[0].weight, 5 / 6, places=4)
        self.assertAlmostEqual(sum(item.weight for item in competencies), 1.0, places=4)

    def test_single_competency_weight_is_one(self) -> None:
        competencies = normalize_weights([Competency(name="only", raw_weight=3)])
        self.assertEqual(competencies[0].weight, 1.0)


class GapTest(unittest.TestCase):
    def test_fill_gaps_from_none_then_partial(self) -> None:
        coverage = [
            CoverageItem(competency="A", level="none"),
            CoverageItem(competency="B", level="partial"),
            CoverageItem(competency="C", level="good"),
        ]
        gaps = _fill_gaps(["模型给的差距"], coverage)
        self.assertEqual(len(gaps), 3)
        self.assertIn("能力项「A」", gaps[1])
        self.assertIn("能力项「B」", gaps[2])

    def test_fill_gaps_does_not_invent_when_not_enough_evidence(self) -> None:
        coverage = [CoverageItem(competency="A", level="good")]
        gaps = _fill_gaps([], coverage)
        self.assertEqual(gaps, [])

    def test_mock_match_returns_three_gaps(self) -> None:
        job = asyncio.run(build_job_profile("后端开发工程师，熟悉 Java、MySQL、Redis。")).profile
        result = asyncio.run(match_resume(ResumeProfile(name="演示候选人"), job))
        self.assertEqual(len(result.gaps), 3, result.gaps)


if __name__ == "__main__":
    unittest.main()
