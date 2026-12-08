"""PII 脱敏（PRD §8 合规要求 / 设计书 §10.4）。

**必须发生在文本出网之前**：调用云端模型用的是 ``masked_text``，
``raw_text`` 只留在本机数据库里，且前端高亮用的是 raw 文本的 span。

模型：rule-based。原因是没有可靠的本地中文姓名识别，而误判姓名比漏判更糟
（会把"项目经理"这种词打成掩码）。因此姓名采用"显式名单 + 结构提示词"双层策略：
1. 调用方能把已知姓名传进来（简历解析出 name 后二次调用）；
2. 正则匹配 ``姓名：张三`` / ``Name: Zhang San`` 这类明确结构。

尚未覆盖：图片中的证件照内容（不解析图片）、手写体。见 PRD R4b 的"人工确认"兜底。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Sequence

MASK_PHONE = "[手机号]"
MASK_EMAIL = "[邮箱]"
MASK_IDCARD = "[身份证]"
MASK_LANDLINE = "[固话]"
MASK_BANKCARD = "[银行卡]"
MASK_ADDRESS = "[住址]"
MASK_NAME = "[姓名]"
MASK_PHOTO = "[证件照路径]"

# 顺序很重要：身份证/银行卡这类长数字必须比手机号先匹配，否则会被切碎
_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "idcard",
        re.compile(r"(?<!\d)([1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx])(?!\d)"),
        MASK_IDCARD,
    ),
    (
        "bankcard",
        re.compile(r"(?<!\d)(\d{16,19})(?!\d)"),
        MASK_BANKCARD,
    ),
    (
        "phone",
        re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)"),
        MASK_PHONE,
    ),
    (
        "landline",
        re.compile(r"(?<!\d)(0\d{2,3}[-\s]?\d{7,8})(?!\d)"),
        MASK_LANDLINE,
    ),
    (
        "email",
        re.compile(r"([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})"),
        MASK_EMAIL,
    ),
    (
        "photo",
        re.compile(r"(?:证件照|照片|头像)[^\n]{0,6}?(?:\.(?:jpg|jpeg|png|bmp|gif)|文件|包)", re.IGNORECASE),
        MASK_PHOTO,
    ),
    (
        "address",
        re.compile(
            r"(?:[\u4e00-\u9fff]{2,8}(?:省|自治区|特别行政区))?"
            r"(?:[\u4e00-\u9fff]{2,10}(?:市|自治州|地区))?"
            r"(?:[\u4e00-\u9fff]{2,10}(?:区|县|旗|市))"
            r"(?:[\u4e00-\u9fff\d]{2,20}(?:路|街|道|巷|弄))"
            r"(?:[\u4e00-\u9fff\d\-]{0,20}(?:号|栋|单元|室|楼))?"
        ),
        MASK_ADDRESS,
    ),
    (
        "name_cn",
        re.compile(r"(?:姓\s*名|名字)\s*[:：]\s*([\u4e00-\u9fff]{2,4})"),
        MASK_NAME,
    ),
    (
        "name_en",
        re.compile(r"(?:Name|NAME)\s*[:：]\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})"),
        MASK_NAME,
    ),
]

# 出网前最后的体检：还剩这些形态就说明有漏网的
RESIDUAL_CHECKS: list[tuple[str, re.Pattern[str]]] = [
    ("手机号", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("邮箱", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")),
    (
        "身份证",
        re.compile(
            r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"
        ),
    ),
]


@dataclass(slots=True)
class MaskResult:
    text: str
    hits: dict[str, int] = field(default_factory=dict)
    residuals: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(self.hits.values())

    @property
    def is_clean(self) -> bool:
        return not self.residuals

    def to_dict(self) -> dict:
        return {
            "hits": self.hits,
            "total": self.total,
            "residuals": self.residuals,
            "clean": self.is_clean,
        }


def mask_pii(text: str, *, names: Sequence[str] | None = None) -> MaskResult:
    """对文本做 PII 掩码。

    :param text: 待脱敏文本（清洗后）
    :param names: 已知姓名列表（来自上一轮结构化抽取），会按长度倒序替换，避免"张三丰"只替换掉"张三"
    """
    if not text:
        return MaskResult(text="")

    hits: dict[str, int] = {}
    masked = text

    # 已知姓名优先：长名字先替换，防止子串误伤
    for name in sorted({n.strip() for n in (names or []) if n and len(n.strip()) >= 2}, key=len, reverse=True):
        if name in masked:
            hits["name_explicit"] = hits.get("name_explicit", 0) + masked.count(name)
            masked = masked.replace(name, MASK_NAME)

    for key, pattern, token in _PATTERNS:
        def _repl(match: re.Match[str]) -> str:
            hits[key] = hits.get(key, 0) + 1
            return token

        masked = pattern.sub(_repl, masked)

    residuals = [label for label, pattern in RESIDUAL_CHECKS if pattern.search(masked)]
    return MaskResult(text=masked, hits=hits, residuals=residuals)


def assert_masked(text: str) -> None:
    """出网前的硬校验。有残留就抛异常——宁可不调用模型，也不要把 PII 送出去。"""
    if mask_pii(text).residuals:
        raise ValueError("脱敏后仍存在 PII 残留，已阻止外发请求")
