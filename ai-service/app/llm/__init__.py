"""模型访问层：所有外部模型调用必须经 :mod:`app.llm.gateway`。"""

from app.llm.gateway import LLMGateway, LLMUnavailable, UsageRecord, gateway

__all__ = ["LLMGateway", "LLMUnavailable", "UsageRecord", "gateway"]
