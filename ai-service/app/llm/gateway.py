"""模型访问网关：系统内**所有**外部模型调用的唯一出口（设计书 §5.3）。

阶段一实现的最小可用集合：
  供应商选择（主 / 备）· 熔断（连续失败 N 次后冷却）· 超时 · 有限重试（仅网络与 5xx）
  · 令牌计量 · 日用量上限 · Mock 模式。

阶段二起补齐：幂等键缓存、JSON 结构化输出的解析与修复、信号量限流。
**任何模块都不得绕过本网关直连模型**，否则计量与降级会失效。
"""

from __future__ import annotations

import asyncio
import hashlib
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import date
from typing import Any, AsyncIterator, Callable, Iterable, Sequence

from loguru import logger

from app.config import Settings, settings as default_settings
from app.errors import AppError
from app.llm import mock as mock_llm

try:  # 允许在未安装 openai 的环境里跑 Mock（例如只做前端联调）
    from openai import AsyncOpenAI
except Exception:  # pragma: no cover - 仅防御性分支
    AsyncOpenAI = None  # type: ignore[assignment]

# 粗估价目（元 / 千 token）。阶段一只为了让 llm_call_log 有数量级，阶段四接真实价目表。
_PRICE_IN_PER_K = 0.0010
_PRICE_OUT_PER_K = 0.0020


class LLMUnavailable(Exception):
    """所有供应商都不可用。路由层据此推送 ``degraded`` 事件并降级。"""


@dataclass
class UsageRecord:
    task_type: str
    provider: str
    model: str
    in_tokens: int
    out_tokens: int
    cost_est: float
    latency_ms: int
    status: str  # success | failed | mocked | degraded
    prompt_version: str = "v0"
    first_token_ms: int | None = None


class _Breaker:
    """单供应商熔断器：连续失败 ``threshold`` 次后冷却 ``cooldown`` 秒。"""

    def __init__(self, threshold: int, cooldown: int) -> None:
        self._threshold = max(1, threshold)
        self._cooldown = max(1, cooldown)
        self._failures = 0
        self._opened_at: float | None = None

    def allow(self) -> bool:
        if self._opened_at is None:
            return True
        if time.monotonic() - self._opened_at >= self._cooldown:
            self._opened_at = None
            self._failures = 0
            return True
        return False

    def on_success(self) -> None:
        self._failures = 0
        self._opened_at = None

    def on_failure(self) -> None:
        self._failures += 1
        if self._failures >= self._threshold and self._opened_at is None:
            self._opened_at = time.monotonic()
            logger.warning("供应商连续失败 {} 次，熔断 {} 秒", self._failures, self._cooldown)

    @property
    def is_open(self) -> bool:
        return not self.allow()


def _estimate_tokens(text: str) -> int:
    """中文约 1 token ≈ 1.5 字符，够用于计量数量级。"""
    if not text:
        return 0
    return max(1, int(len(text) / 1.5))


def _messages_text(messages: Sequence[dict[str, Any]]) -> str:
    return "".join(str(m.get("content") or "") for m in messages)


def _is_retryable(exc: BaseException) -> bool:
    """只重试网络错误与 5xx；429 与 4xx 一律不重试（设计书 §5.3）。"""
    status = getattr(exc, "status_code", None)
    if isinstance(status, int):
        return status >= 500
    return type(exc).__name__ in {
        "APIConnectionError",
        "APITimeoutError",
        "ConnectError",
        "ConnectTimeout",
        "ReadTimeout",
        "InternalServerError",
    }


class LLMGateway:
    def __init__(self, config: Settings | None = None) -> None:
        self._settings = config or default_settings
        self._breakers: dict[str, _Breaker] = {}
        self._clients: dict[str, Any] = {}
        self._usage_sink: Callable[[UsageRecord], None] = self._default_sink
        self._recent: deque[UsageRecord] = deque(maxlen=200)
        self._spent_tokens = 0
        self._spent_day: date | None = None

    # ------------------------------------------------------------------ 配置
    @property
    def kind(self) -> str:
        """mock / real，供 /health 与 SSE meta 事件使用。"""
        return self._settings.provider

    @property
    def primary_model(self) -> str:
        providers = self._settings.providers()
        return providers[0]["model"] if providers else "mock"

    def set_usage_sink(self, sink: Callable[[UsageRecord], None]) -> None:
        """Spring 侧接管计量时替换此回调（阶段二接入 MySQL 的 llm_call_log）。"""
        self._usage_sink = sink

    def usage_snapshot(self) -> dict[str, Any]:
        return {
            "provider": self.kind,
            "callCount": len(self._recent),
            "tokensToday": self._spent_tokens,
            "dailyLimit": self._settings.daily_token_limit,
            "breakers": {name: ("open" if b.is_open else "closed") for name, b in self._breakers.items()},
        }

    def reset_circuit(self) -> None:
        for breaker in self._breakers.values():
            breaker.on_success()

    # ------------------------------------------------------------------ 对外
    async def complete(
        self,
        messages: Sequence[dict[str, Any]],
        *,
        task_type: str,
        temperature: float = 0.3,
        max_tokens: int | None = 512,
        prompt_version: str = "v0",
    ) -> str:
        """非流式补全。阶段一只用于 ping；阶段二起用于结构化抽取。"""
        if self._settings.is_mock:
            text = mock_llm.reply(task_type, messages)
            self._record(
                UsageRecord(
                    task_type=task_type,
                    provider="mock",
                    model="mock-1",
                    in_tokens=_estimate_tokens(_messages_text(messages)),
                    out_tokens=_estimate_tokens(text),
                    cost_est=0.0,
                    latency_ms=0,
                    status="mocked",
                    prompt_version=prompt_version,
                )
            )
            return text

        self._ensure_budget()
        providers = self._settings.providers()
        if not providers:
            raise LLMUnavailable("未配置任何模型供应商的 API Key")

        last_error: str | None = None
        for provider in providers:
            breaker = self._breaker(provider["name"])
            if not breaker.allow():
                last_error = f"供应商 {provider['name']} 处于熔断期"
                continue
            started = time.perf_counter()
            try:
                text = await self._complete_from(
                    provider,
                    messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    task_type=task_type,
                    prompt_version=prompt_version,
                    started=started,
                )
                breaker.on_success()
                return text
            except Exception as exc:  # noqa: BLE001 - 逐个供应商兜底
                breaker.on_failure()
                last_error = f"{provider['name']}: {exc}"
                logger.warning("供应商 {} 调用失败：{}", provider["name"], exc)
        raise LLMUnavailable(last_error or "模型调用失败")

    async def stream_chat(
        self,
        messages: Sequence[dict[str, Any]],
        *,
        task_type: str,
        temperature: float = 0.7,
        max_tokens: int | None = None,
        prompt_version: str = "v0",
    ) -> AsyncIterator[str]:
        """流式补全，逐片 yield 文本。

        ``LLMUnavailable`` 由调用方捕获并推送 ``degraded`` 事件——**不要在这里静默伪造输出**。
        """
        if self._settings.is_mock:
            text = mock_llm.reply(task_type, messages)
            started = time.perf_counter()
            first_token_ms: int | None = None
            async for piece in mock_llm.stream(text, self._settings.llm_mock_latency_ms):
                if first_token_ms is None:
                    first_token_ms = int((time.perf_counter() - started) * 1000)
                yield piece
            self._record(
                UsageRecord(
                    task_type=task_type,
                    provider="mock",
                    model="mock-1",
                    in_tokens=_estimate_tokens(_messages_text(messages)),
                    out_tokens=_estimate_tokens(text),
                    cost_est=0.0,
                    latency_ms=int((time.perf_counter() - started) * 1000),
                    status="mocked",
                    prompt_version=prompt_version,
                    first_token_ms=first_token_ms,
                )
            )
            return

        self._ensure_budget()
        providers = self._settings.providers()
        if not providers:
            raise LLMUnavailable("未配置任何模型供应商的 API Key")

        emitted = False
        last_error: str | None = None
        for provider in providers:
            breaker = self._breaker(provider["name"])
            if not breaker.allow():
                last_error = f"供应商 {provider['name']} 处于熔断期"
                logger.warning(last_error)
                continue
            try:
                async for piece in self._stream_from(
                    provider,
                    messages,
                    task_type=task_type,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    prompt_version=prompt_version,
                ):
                    emitted = True
                    yield piece
                breaker.on_success()
                return
            except LLMUnavailable as exc:
                breaker.on_failure()
                last_error = str(exc)
                logger.warning("供应商 {} 流式失败：{}", provider["name"], exc)
                if emitted:
                    # 已经吐出部分内容，换供应商会造成重复前缀——直接失败，由上层推 degraded
                    raise
                continue
        raise LLMUnavailable(last_error or "模型调用失败")

    # -------------------------------------------------------------- 内部实现
    def _breaker(self, name: str) -> _Breaker:
        if name not in self._breakers:
            self._breakers[name] = _Breaker(
                self._settings.llm_circuit_threshold,
                self._settings.llm_circuit_cooldown,
            )
        return self._breakers[name]

    def _client(self, provider: dict[str, str]) -> Any:
        key = provider["name"]
        client = self._clients.get(key)
        if client is None:
            if AsyncOpenAI is None:
                raise LLMUnavailable("openai SDK 未安装，无法调用真实模型")
            kwargs: dict[str, Any] = {
                "api_key": provider["api_key"],
                "timeout": float(self._settings.llm_timeout),
                "max_retries": 0,  # 重试由网关自己控制
            }
            if provider["base_url"]:
                kwargs["base_url"] = provider["base_url"]
            client = AsyncOpenAI(**kwargs)
            self._clients[key] = client
        return client

    async def _complete_from(
        self,
        provider: dict[str, str],
        messages: Sequence[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int | None,
        task_type: str,
        prompt_version: str,
        started: float,
    ) -> str:
        client = self._client(provider)
        model = provider["model"] or "gpt-4o-mini"
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": list(messages),
            "temperature": temperature,
        }
        if max_tokens:
            kwargs["max_tokens"] = max_tokens

        attempt = 0
        while True:
            try:
                resp = await client.chat.completions.create(**kwargs)
                break
            except Exception as exc:  # noqa: BLE001
                if not _is_retryable(exc) or attempt >= self._settings.llm_max_retries:
                    raise
                attempt += 1
                await asyncio.sleep(min(2**attempt, 4))

        text = ""
        if getattr(resp, "choices", None):
            text = resp.choices[0].message.content or ""
        usage = getattr(resp, "usage", None)
        in_tokens = getattr(usage, "prompt_tokens", None) or _estimate_tokens(_messages_text(messages))
        out_tokens = getattr(usage, "completion_tokens", None) or _estimate_tokens(text)
        self._record(
            UsageRecord(
                task_type=task_type,
                provider=provider["name"],
                model=model,
                in_tokens=int(in_tokens),
                out_tokens=int(out_tokens),
                cost_est=in_tokens / 1000 * _PRICE_IN_PER_K + out_tokens / 1000 * _PRICE_OUT_PER_K,
                latency_ms=int((time.perf_counter() - started) * 1000),
                status="success",
                prompt_version=prompt_version,
            )
        )
        return text

    async def _stream_from(
        self,
        provider: dict[str, str],
        messages: Sequence[dict[str, Any]],
        *,
        task_type: str,
        temperature: float,
        max_tokens: int | None,
        prompt_version: str,
    ) -> AsyncIterator[str]:
        client = self._client(provider)
        model = provider["model"] or "gpt-4o-mini"
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": list(messages),
            "temperature": temperature,
            "stream": True,
        }
        if max_tokens:
            kwargs["max_tokens"] = max_tokens

        started = time.perf_counter()
        stream = None
        attempt = 0
        while True:
            try:
                stream = await client.chat.completions.create(**kwargs)
                break
            except Exception as exc:  # noqa: BLE001
                if not _is_retryable(exc) or attempt >= self._settings.llm_max_retries:
                    raise LLMUnavailable(f"{type(exc).__name__}: {exc}") from exc
                attempt += 1
                logger.warning("建连失败，{} 秒后第 {} 次重试", 2**attempt, attempt)
                await asyncio.sleep(min(2**attempt, 4))

        pieces: list[str] = []
        first_token_ms: int | None = None
        try:
            async for event in stream:
                choices = getattr(event, "choices", None)
                if not choices:
                    continue
                delta = getattr(choices[0], "delta", None)
                piece = getattr(delta, "content", None) if delta else None
                if not piece:
                    continue
                if first_token_ms is None:
                    first_token_ms = int((time.perf_counter() - started) * 1000)
                pieces.append(piece)
                yield piece
        except Exception as exc:  # noqa: BLE001 - 流中出错无法重试
            raise LLMUnavailable(f"流中断：{type(exc).__name__}: {exc}") from exc

        text = "".join(pieces)
        in_tokens = _estimate_tokens(_messages_text(messages))
        out_tokens = _estimate_tokens(text)
        self._record(
            UsageRecord(
                task_type=task_type,
                provider=provider["name"],
                model=model,
                in_tokens=in_tokens,
                out_tokens=out_tokens,
                cost_est=in_tokens / 1000 * _PRICE_IN_PER_K + out_tokens / 1000 * _PRICE_OUT_PER_K,
                latency_ms=int((time.perf_counter() - started) * 1000),
                status="success",
                prompt_version=prompt_version,
                first_token_ms=first_token_ms,
            )
        )

    # ------------------------------------------------------------------ 计量
    def _ensure_budget(self) -> None:
        today = date.today()
        if self._spent_day != today:
            self._spent_day = today
            self._spent_tokens = 0
        if self._spent_tokens >= self._settings.daily_token_limit:
            raise AppError(3002, f"日 token 上限 {self._settings.daily_token_limit} 已触达，请明日再试或调高 DAILY_TOKEN_LIMIT")

    def _record(self, record: UsageRecord) -> None:
        self._recent.append(record)
        self._spent_tokens += record.in_tokens + record.out_tokens
        try:
            self._usage_sink(record)
        except Exception:  # noqa: BLE001 - 计量失败不得影响主链路
            logger.exception("计量回调失败")

    @staticmethod
    def _default_sink(record: UsageRecord) -> None:
        logger.info(
            "llm_call task={} provider={} model={} in={} out={} cost={:.4f} latency={}ms first_token={}ms status={}",
            record.task_type,
            record.provider,
            record.model,
            record.in_tokens,
            record.out_tokens,
            record.cost_est,
            record.latency_ms,
            record.first_token_ms,
            record.status,
        )


gateway = LLMGateway()
