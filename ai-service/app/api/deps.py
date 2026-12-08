"""接口层依赖：层间令牌校验。"""

from __future__ import annotations

import secrets

from fastapi import Header

from app.config import settings
from app.errors import AppError


def require_internal_token(
    x_internal_token: str | None = Header(default=None, alias="X-Internal-Token"),
) -> None:
    """校验 ``X-Internal-Token``。

    若配置里 ``INTERNAL_TOKEN`` 为空，则跳过校验（仅本地便利，生产必须设值）。
    使用 :func:`secrets.compare_digest` 避免时序侧信道。
    """
    expected = settings.internal_token.strip()
    if not expected:
        return
    if not x_internal_token or not secrets.compare_digest(x_internal_token, expected):
        raise AppError(2001, "内部令牌缺失或无效")
