"""LLM 适配层。"""

from agent.llm.client import LLMClient
from agent.llm.fake import FakeLLM

__all__ = ["LLMClient", "FakeLLM"]

