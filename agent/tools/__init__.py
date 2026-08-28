"""工具系统：接口、注册表与内置工具。"""

from agent.tools.files import EditFileTool, ListDirTool, ReadFileTool, WriteFileTool
from agent.tools.registry import ToolRegistry
from agent.tools.search import GlobFilesTool, SearchCodeTool
from agent.tools.shell import GitStatusTool, RunCommandTool


def default_registry(
    workspace,
    timeout: int = 120,
    max_output_chars: int = 20000,
    cache_enabled: bool = True,
) -> ToolRegistry:
    registry = ToolRegistry(cache_enabled=cache_enabled)
    registry.register_many(
        [
            RunCommandTool(workspace, timeout=timeout, max_output_chars=max_output_chars),
            GitStatusTool(workspace),
            ReadFileTool(workspace, max_output_chars=max_output_chars),
            WriteFileTool(workspace),
            EditFileTool(workspace),
            ListDirTool(workspace, max_items=200),
            SearchCodeTool(workspace),
            GlobFilesTool(workspace),
        ]
    )
    return registry


__all__ = ["default_registry", "ToolRegistry"]
