"""LLM 相关数据结构（OpenAI 兼容格式）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str  # 原始 JSON 字符串


@dataclass
class LLMReply:
    content: Optional[str]
    tool_calls: list[ToolCall]
    finish_reason: str = ""
    usage: Optional[dict] = None
    reasoning: str = ""
    raw: Optional[dict] = None


@dataclass
class Message:
    role: str  # system / user / assistant / tool
    content: Optional[str] = None
    tool_call_id: Optional[str] = None
    tool_calls: Optional[list[dict]] = None
    name: Optional[str] = None

    def to_dict(self) -> dict:
        d: dict[str, Any] = {"role": self.role}
        if self.content is not None:
            d["content"] = self.content
        if self.tool_call_id is not None:
            d["tool_call_id"] = self.tool_call_id
        if self.tool_calls is not None:
            d["tool_calls"] = self.tool_calls
        if self.name is not None:
            d["name"] = self.name
        return d

