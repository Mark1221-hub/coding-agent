"""工具抽象与结果类型。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ToolResult:
    ok: bool
    output: str = ""
    error: str = ""
    diff: str = ""

    def to_message_content(self) -> str:
        if self.ok:
            return self.output
        return f"[工具执行失败] {self.error}\n{self.output}".strip()


class Tool:
    name: str = ""
    description: str = ""
    parameters: dict = {}
    cacheable: bool = False  # 只读工具可缓存结果；写/执行类工具必须保持 False

    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def execute(self, args: dict) -> ToolResult:
        raise NotImplementedError
