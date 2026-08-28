"""工具注册表：Schema 生成、参数校验、执行分发。"""

from __future__ import annotations

import json
from dataclasses import replace

from agent.parser.output import validate_against_schema
from agent.tools.base import Tool, ToolResult
from agent.utils.errors import ToolError


class ToolRegistry:
    def __init__(self, cache_enabled: bool = True):
        self._tools: dict[str, Tool] = {}
        self._cache: dict[str, ToolResult] = {}
        self.cache_enabled = cache_enabled

    def register(self, tool: Tool) -> None:
        if not tool.name:
            raise ToolError("工具必须定义 name")
        self._tools[tool.name] = tool

    def register_many(self, tools) -> None:
        for tool in tools:
            self.register(tool)

    def specs(self) -> list[dict]:
        return [tool.schema() for tool in self._tools.values()]

    def names(self) -> list[str]:
        return sorted(self._tools)

    def has(self, name: str) -> bool:
        return name in self._tools

    def execute(self, name: str, args: dict) -> ToolResult:
        tool = self._tools.get(name)
        if tool is None:
            return ToolResult(ok=False, error=f"未知工具: {name}（可用: {', '.join(self.names())}）")
        errors = validate_against_schema(tool.parameters, args)
        if errors:
            return ToolResult(ok=False, error="参数校验失败: " + "; ".join(errors[:5]))
        key = f"{name}:{json.dumps(args, sort_keys=True, ensure_ascii=False)}"
        if self.cache_enabled and tool.cacheable and key in self._cache:
            cached = self._cache[key]
            return replace(cached, output=cached.output + "\n[缓存命中：该结果来自本次会话]")
        try:
            result = tool.execute(args)
        except Exception as e:  # 工具内部错误不中断 agent，回填给模型处理
            return ToolResult(ok=False, error=f"{type(e).__name__}: {e}")
        if self.cache_enabled:
            if tool.cacheable and result.ok:
                self._cache[key] = result
            elif not tool.cacheable and result.ok:
                # 写/执行类工具成功执行后，文件可能已变化，整体清空缓存保证一致性
                self._cache.clear()
        return result

    def clear_cache(self) -> None:
        self._cache.clear()
