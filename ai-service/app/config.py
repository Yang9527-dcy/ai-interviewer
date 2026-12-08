"""全局配置。

设计原则（对应 docs/03 §1.1「可启动的必要条件」）：
- 所有外部依赖都由环境变量注入；
- **任何一项缺失都不得导致启动失败**；
- 云端 Key 全空时自动进入 Mock 模式，见 :attr:`Settings.provider`。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

# ai-service/app/config.py -> 仓库根目录。容器内该路径不存在，pydantic-settings 会自动跳过。
_REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """环境变量映射。变量名大小写不敏感，例如 llm_primary_api_key ↔ LLM_PRIMARY_API_KEY。"""

    model_config = SettingsConfigDict(
        env_file=(str(_REPO_ROOT / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- 运行身份 ----
    app_name: str = "ai-interviewer-ai-service"
    app_version: str = "0.1.0"
    app_env: str = "dev"
    log_level: str = "INFO"
    internal_token: str = "dev-internal-token"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # ---- 模型供应商：默认全空 = Mock ----
    llm_provider: str = ""
    llm_primary_base_url: str = ""
    llm_primary_api_key: str = ""
    llm_primary_model: str = ""
    llm_backup_base_url: str = ""
    llm_backup_api_key: str = ""
    llm_backup_model: str = ""

    # ---- 网关行为 ----
    llm_timeout: int = 60
    llm_max_retries: int = 2
    llm_circuit_threshold: int = 3
    llm_circuit_cooldown: int = 60
    daily_token_limit: int = 200_000
    llm_mock_latency_ms: int = 80

    # ---- 阶段五才用到，先留空 ----
    embedding_provider: str = ""
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    embedding_model: str = ""
    qdrant_url: str = ""

    @property
    def provider(self) -> Literal["mock", "real"]:
        """有效供应商类型。

        - ``LLM_PROVIDER`` 显式写了 mock/real 就听它的；
        - 否则看主 Key 是否为空：空 → mock（保证零配置可启动）。
        """
        explicit = self.llm_provider.strip().lower()
        if explicit in ("mock", "real"):
            return explicit  # type: ignore[return-value]
        return "real" if self.llm_primary_api_key.strip() else "mock"

    @property
    def is_mock(self) -> bool:
        return self.provider == "mock"

    def providers(self) -> list[dict[str, str]]:
        """按优先级返回**已配置**的供应商；没有 Key 的一律跳过（不做无意义的重试）。"""
        candidates = [
            {
                "name": "primary",
                "base_url": self.llm_primary_base_url.strip(),
                "api_key": self.llm_primary_api_key.strip(),
                "model": self.llm_primary_model.strip(),
            },
            {
                "name": "backup",
                "base_url": self.llm_backup_base_url.strip(),
                "api_key": self.llm_backup_api_key.strip(),
                "model": self.llm_backup_model.strip(),
            },
        ]
        return [c for c in candidates if c["api_key"]]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
