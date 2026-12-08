"""对外模型的公共基类。

约定：
- 内部字段用 ``snake_case``（与提示词里的 JSON Schema 一致，模型更容易照做）；
- 对外序列化用 ``camelCase``（与 ``docs/api/ai-service.yaml`` 一致）；
- 解析时两种写法都接受（``populate_by_name=True``）。
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


def to_camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(part[:1].upper() + part[1:] for part in rest if part)


class ApiModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="ignore",
    )
