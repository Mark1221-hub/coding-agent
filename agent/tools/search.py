"""代码搜索工具：优先 ripgrep，缺失时降级为 Python 遍历。"""

from __future__ import annotations

import re
import os
import shutil
import subprocess
from pathlib import Path

from agent.tools.base import Tool, ToolResult
from agent.tools.files import resolve_path
from agent.utils.errors import ToolError


_TEXT_EXTS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".c", ".h",
    ".cpp", ".hpp", ".cs", ".rb", ".php", ".sh", ".bat", ".ps1", ".md", ".txt",
    ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".html", ".css", ".sql",
    ".xml", ".env",
}


class SearchCodeTool(Tool):
    name = "search_code"
    description = "在目录中搜索包含关键字的代码行，返回 文件:行号:内容。"
    cacheable = True
    parameters = {
        "type": "object",
        "properties": {
            "pattern": {"type": "string", "description": "搜索关键字"},
            "path": {"type": "string", "description": "搜索目录（相对工作区），默认 '.'"},
            "glob": {"type": "string", "description": "文件通配符过滤，如 '*.py'"},
            "max_results": {"type": "integer", "description": "最多返回行数，默认 50"},
        },
        "required": ["pattern"],
    }

    def __init__(self, workspace: Path):
        self.workspace = Path(workspace)

    def execute(self, args: dict) -> ToolResult:
        pattern = str(args.get("pattern", "")).strip()
        if not pattern:
            return ToolResult(ok=False, error="pattern 不能为空")
        try:
            path = resolve_path(str(args.get("path", ".")), self.workspace)
        except ToolError as e:
            return ToolResult(ok=False, error=str(e))
        max_results = int(args.get("max_results", 50))
        glob_pattern = str(args.get("glob") or "")
        if shutil.which("rg"):
            return self._with_rg(pattern, path, glob_pattern, max_results)
        return self._fallback(pattern, path, max_results)

    def _with_rg(self, pattern: str, path: Path, glob_pattern: str, max_results: int) -> ToolResult:
        cmd = ["rg", "-n", "--no-heading", "-i", "--max-count", "5"]
        if glob_pattern:
            cmd += ["-g", glob_pattern]
        cmd += [pattern, str(path)]
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=30,
            )
        except (OSError, subprocess.SubprocessError) as e:
            return ToolResult(ok=False, error=f"ripgrep 执行失败: {e}")
        lines = proc.stdout.splitlines()
        if proc.returncode not in (0, 1):
            return ToolResult(ok=False, error=f"ripgrep 退出码 {proc.returncode}: {proc.stderr[:300]}")
        return self._format_lines(lines, max_results)

    def _fallback(self, pattern: str, path: Path, max_results: int) -> ToolResult:
        needle = pattern.lower()
        hits: list[str] = []
        try:
            for root, dirs, files in os.walk(path):
                dirs[:] = [d for d in dirs if d not in (".git", ".agent_sessions", "__pycache__")]
                for fname in files:
                    if not Path(fname).suffix.lower() in _TEXT_EXTS:
                        continue
                    fpath = Path(root) / fname
                    try:
                        data = fpath.read_bytes()
                    except OSError:
                        continue
                    if b"\x00" in data[:4096]:
                        continue
                    text = data.decode("utf-8", errors="replace")
                    for lineno, line in enumerate(text.splitlines(), 1):
                        if needle in line.lower():
                            rel = fpath.relative_to(path)
                            hits.append(f"{rel}:{lineno}: {line.strip()[:200]}")
                            if len(hits) >= max_results:
                                break
                    if len(hits) >= max_results:
                        break
                if len(hits) >= max_results:
                    break
        except OSError as e:
            return ToolResult(ok=False, error=str(e))
        return self._format_lines(hits, max_results)

    @staticmethod
    def _format_lines(lines: list[str], max_results: int) -> ToolResult:
        if not lines:
            return ToolResult(ok=True, output="无匹配结果")
        shown = lines[:max_results]
        text = "\n".join(shown)
        if len(lines) > max_results:
            text += f"\n...（共 {len(lines)} 条，仅显示前 {max_results} 条）"
        return ToolResult(ok=True, output=text)


class GlobFilesTool(Tool):
    name = "glob_files"
    description = "按通配符模式查找文件（如 **/*.py），返回相对路径列表。"
    cacheable = True
    parameters = {
        "type": "object",
        "properties": {
            "pattern": {"type": "string", "description": "通配符模式，如 '**/*.py'"},
            "path": {"type": "string", "description": "起始目录（相对工作区），默认 '.'"},
        },
        "required": ["pattern"],
    }

    def __init__(self, workspace: Path):
        self.workspace = Path(workspace)

    def execute(self, args: dict) -> ToolResult:
        pattern = str(args.get("pattern", "")).strip()
        if not pattern:
            return ToolResult(ok=False, error="pattern 不能为空")
        try:
            path = resolve_path(str(args.get("path", ".")), self.workspace)
        except ToolError as e:
            return ToolResult(ok=False, error=str(e))
        try:
            matches = sorted(str(p.relative_to(path)) for p in path.glob(pattern) if p.is_file())
        except OSError as e:
            return ToolResult(ok=False, error=str(e))
        if not matches:
            return ToolResult(ok=True, output="无匹配文件")
        return ToolResult(ok=True, output="\n".join(matches[:200]))
