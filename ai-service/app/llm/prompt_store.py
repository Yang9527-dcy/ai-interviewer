"""提示词注册表（FR-13）。

设计取舍：**提示词的可配置版本存 MySQL，运行时的生效副本在 ai-service 内存里。**

为什么不每次调用都查库：提示词在每轮对话、每题评分都要用，查库会把模型调用的
延迟预算吃光。所以走"后端推送 + 本地缓存"：
- 管理端激活某个版本 → 后端把该 code 的全部激活版本推给 ai-service；
- ai-service 覆盖内存里的条目，**无需重启**；
- 缓存带 TTL 兜底（10 分钟），即使推送丢了也会过期失效，不会一直用旧版本跑。

代码里保留内置默认值：数据库为空、推送失败、内容格式不对时一律回落到默认，
保证"提示词配置坏了也不会让服务变成不可用"。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Iterable

from loguru import logger

CACHE_TTL_SECONDS = 600


@dataclass(slots=True)
class PromptEntry:
    code: str
    version: str
    content: str
    updated_at: float


class PromptStore:
    """按 code 存放当前生效的提示词。"""

    def __init__(self) -> None:
        self._entries: dict[str, PromptEntry] = {}
        self._loaded_at: float = 0.0

    # ------------------------------------------------------------------ 读
    def get(self, code: str, default: str) -> str:
        """取当前生效版本；没有或已过期则返回默认值。"""
        if self._is_expired():
            self._entries.clear()
            self._loaded_at = 0.0
            return default

        entry = self._entries.get(code)
        if entry is None or not entry.content.strip():
            return default
        return entry.content

    def version_of(self, code: str) -> str:
        entry = self._entries.get(code)
        return entry.version if entry else "builtin"

    def snapshot(self) -> list[dict]:
        return [
            {"code": entry.code, "version": entry.version, "chars": len(entry.content)}
            for entry in self._entries.values()
        ]

    # ------------------------------------------------------------------ 写
    def reload(self, prompts: Iterable[dict]) -> int:
        """全量替换内存中的提示词（后端推送时调用）。返回生效条数。"""
        fresh: dict[str, PromptEntry] = {}
        now = time.time()
        for item in prompts:
            code = str(item.get("code") or "").strip()
            content = str(item.get("content") or "")
            if not code or not content.strip():
                continue
            fresh[code] = PromptEntry(
                code=code,
                version=str(item.get("version") or "v0"),
                content=content,
                updated_at=now,
            )

        self._entries = fresh
        self._loaded_at = now
        logger.info("提示词已热更新，共 {} 条：{}", len(fresh), sorted(fresh.keys()))
        return len(fresh)

    def _is_expired(self) -> bool:
        if not self._entries:
            return True
        return (time.time() - self._loaded_at) > CACHE_TTL_SECONDS


store = PromptStore()


def fill(template: str, default: str, *, required: tuple[str, ...] = (), **values: str) -> str:
    """安全地做模板填充；任何异常都回落到内置默认模板。

    必须**显式校验必需占位符**：``str.format`` 在模板缺少占位符时不会报错
    （多余的关键字会被忽略），也就是说管理端把 ``{rubric}`` 删掉后，
    评分仍会正常跑，只是提示词里没有量表——分数全崩而且没有任何报错。
    这类静默失败比异常更危险，所以这里主动检查。
    """
    source = template if template and template.strip() else default

    missing = [key for key in required if "{" + key + "}" not in source]
    if missing:
        logger.warning("提示词模板缺少必需占位符 {}，回落到内置默认模板", missing)
        source = default

    try:
        return source.format(**values)
    except (KeyError, IndexError, ValueError) as exc:
        logger.warning("提示词模板占位符不匹配，回落到内置默认：{}", exc)
        return default.format(**values)
