"""请求模型。字段命名与 ``docs/api/ai-service.yaml`` 保持一致（camelCase 出参、两种入参都收）。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _CamelModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class PingRequest(_CamelModel):
    echo: str = Field(default="ping", max_length=200)


class EchoStreamRequest(_CamelModel):
    text: str = Field(min_length=1, max_length=2000)
    task_type: str = Field(default="echo", alias="taskType", max_length=32)
