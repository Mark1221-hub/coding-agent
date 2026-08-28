"""FakeLLM：无 API key 时的演示/冒烟测试用模拟模型。"""

from __future__ import annotations

import json

from agent.llm.types import LLMReply, Message, ToolCall


class FakeLLM:
    """极简模拟：先列目录，随后根据工具结果给出最终回答。"""

    def __init__(self, model: str = "fake-model"):
        self.model = model
        self.calls = 0

    def chat(self, messages: list[Message], tools: list[dict] | None = None) -> LLMReply:
        self.calls += 1
        last_tool = None
        for m in reversed(messages):
            if m.role == "tool":
                last_tool = m.content
                break
        if last_tool is None:
            return LLMReply(
                content=None,
                tool_calls=[ToolCall(id="call_1", name="list_dir", arguments=json.dumps({"path": "."}))],
                finish_reason="tool_calls",
            )
        return LLMReply(
            content=f"（模拟完成）目录工具返回：\n{last_tool[:200]}",
            tool_calls=[],
            finish_reason="stop",
        )

