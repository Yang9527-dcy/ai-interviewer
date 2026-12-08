"""接口层回归用例：Mock 降级标记。"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["LLM_PROVIDER"] = "mock"
os.environ.setdefault("INTERNAL_TOKEN", "dev-internal-token")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

HEADERS = {"X-Internal-Token": "dev-internal-token", "Accept": "application/json"}


class DegradedMarkerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_envelope_carries_degraded_flag(self) -> None:
        response = self.client.post(
            "/ai/v1/job/profile", json={"jdText": "后端开发工程师"}, headers=HEADERS
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["code"], 0)
        self.assertTrue(body["degraded"])

    def test_sse_meta_carries_degraded_flag(self) -> None:
        with self.client.stream(
            "POST", "/ai/v1/echo-stream", json={"text": "你好"}, headers=HEADERS
        ) as response:
            text = "".join(response.iter_text())
        self.assertIn('"degraded": true', text)


if __name__ == "__main__":
    unittest.main()
