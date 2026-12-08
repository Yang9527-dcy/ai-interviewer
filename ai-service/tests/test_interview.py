"""题库生成的题量与分布回归用例。"""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["LLM_PROVIDER"] = "mock"

from app.interview.question import generate_questions  # noqa: E402
from app.resume.schemas import Competency, JobProfile, ResumeProfile  # noqa: E402

JOB = JobProfile(
    job_name="后端开发工程师",
    competencies=[
        Competency(name="Java 并发与 JVM"),
        Competency(name="数据库设计与优化"),
        Competency(name="分布式系统"),
        Competency(name="接口设计能力"),
        Competency(name="工程化与测试"),
    ],
)
RESUME = ResumeProfile(name="演示候选人", skills=["Java", "Redis"])


def generate(count: int):
    return asyncio.run(generate_questions(JOB, RESUME, question_count=count))


class QuestionCountTest(unittest.TestCase):
    def test_mock_supports_twelve_questions(self) -> None:
        outcome = generate(12)
        self.assertEqual(len(outcome.questions), 12)
        self.assertEqual(outcome.distribution, {"L1": 4, "L2": 5, "L3": 3})
        self.assertFalse(any("题目数量不足" in warning for warning in outcome.warnings), outcome.warnings)

    def test_more_than_requested_is_trimmed(self) -> None:
        outcome = generate(8)
        self.assertEqual(len(outcome.questions), 8)
        self.assertEqual(outcome.distribution, {"L1": 2, "L2": 4, "L3": 2})
        self.assertFalse(any("题目数量不足" in warning for warning in outcome.warnings), outcome.warnings)

    def test_shortfall_is_reported(self) -> None:
        outcome = generate(14)
        self.assertEqual(len(outcome.questions), 12)
        self.assertTrue(any("题目数量不足" in warning for warning in outcome.warnings), outcome.warnings)


if __name__ == "__main__":
    unittest.main()
