"""文档清洗与脱敏的回归用例。"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["LLM_PROVIDER"] = "mock"

from app.doc.clean import clean_pages, strip_headers_footers  # noqa: E402
from app.doc.mask import RESIDUAL_CHECKS, mask_pii  # noqa: E402


class CleanTest(unittest.TestCase):
    def test_short_pages_keep_body(self) -> None:
        """页面行数 ≤ 2*window 时，不能因首尾窗口重叠把正文一起删掉。"""
        pages = [
            ["公司简历", "正文一", "内部资料"],
            ["公司简历", "正文二", "内部资料"],
            ["公司简历", "正文三", "内部资料"],
        ]
        cleaned = strip_headers_footers(pages)
        flat = "\n".join(line for page in cleaned for line in page)
        self.assertNotIn("公司简历", flat)
        self.assertNotIn("内部资料", flat)
        self.assertIn("正文一", flat)
        self.assertIn("正文三", flat)

    def test_normal_pages_strip_header_footer(self) -> None:
        pages = [
            ["公司简历", "正文一", "第二行", "第三行", "第四行", "第五行", "结尾一", "内部资料"],
            ["公司简历", "正文二", "第二行", "第三行", "第四行", "第五行", "结尾二", "内部资料"],
            ["公司简历", "正文三", "第二行", "第三行", "第四行", "第五行", "结尾三", "内部资料"],
        ]
        flat = "\n".join(line for page in strip_headers_footers(pages) for line in page)
        self.assertNotIn("公司简历", flat)
        self.assertNotIn("内部资料", flat)
        self.assertIn("正文一", flat)
        self.assertIn("正文三", flat)

    def test_clean_pages_keeps_bullet_on_short_page(self) -> None:
        pages = [
            "公司简历\n• 项目A\n第二行\n第三行\n第四行\n第五行\n结尾一\n第 1 页",
            "公司简历\n• 项目B\n第二行\n第三行\n第四行\n第五行\n结尾二\n第 2 页",
            "公司简历\n• 项目C\n第二行\n第三行\n第四行\n第五行\n结尾三\n第 3 页",
        ]
        text, _ = clean_pages(pages)
        self.assertIn("- 项目A", text)
        self.assertNotIn("第 1 页", text)


class MaskTest(unittest.TestCase):
    def test_idcard_residual_pattern_matches_18_digits(self) -> None:
        pattern = next(p for label, p in RESIDUAL_CHECKS if label == "身份证")
        self.assertIsNotNone(pattern.search("110101199003077777"))

    def test_idcard_is_masked(self) -> None:
        result = mask_pii("身份证 110101199003077777")
        self.assertIn("[身份证]", result.text)
        self.assertTrue(result.is_clean)


if __name__ == "__main__":
    unittest.main()
