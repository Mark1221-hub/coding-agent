"""命令执行与 git 状态工具。"""

from __future__ import annotations

import subprocess
from pathlib import Path

from agent.tools.base import Tool, ToolResult


def _truncate(text: str, max_chars: int) -> str:
    if max_chars and len(text) > max_chars:
        return text[:max_chars] + "\n...(输出已截断)"
    return text


def _format_output(proc: subprocess.CompletedProcess, max_chars: int) -> str:
    parts = [f"[exit code: {proc.returncode}]"]
    if proc.stdout.strip():
        parts.append("[stdout]\n" + proc.stdout.rstrip())
    if proc.stderr.strip():
        parts.append("[stderr]\n" + proc.stderr.rstrip())
    return _truncate("\n".join(parts), max_chars)


def _run_shell(command: str, cwd: Path, timeout: int, max_output_chars: int) -> ToolResult:
    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return ToolResult(ok=False, error=f"命令超过 {timeout}s 超时")
    except OSError as e:
        return ToolResult(ok=False, error=f"无法执行命令: {e}")
    return ToolResult(ok=True, output=_format_output(proc, max_output_chars))


class RunCommandTool(Tool):
    name = "run_command"
    description = (
        "在 shell 中执行一条命令并返回输出（含退出码）。支持管道、重定向等 shell 语法。"
        "cwd 默认是工作区。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "command": {"type": "string", "description": "要执行的命令"},
            "cwd": {"type": "string", "description": "工作目录（相对工作区），默认 '.'"},
            "timeout": {"type": "integer", "description": "超时秒数，默认取配置值"},
        },
        "required": ["command"],
    }

    def __init__(self, workspace: Path, timeout: int = 120, max_output_chars: int = 20000):
        self.workspace = Path(workspace)
        self.timeout = timeout
        self.max_output_chars = max_output_chars

    def execute(self, args: dict) -> ToolResult:
        command = str(args.get("command", "")).strip()
        if not command:
            return ToolResult(ok=False, error="command 不能为空")
        cwd_arg = str(args.get("cwd", "."))
        cwd = Path(cwd_arg)
        if not cwd.is_absolute():
            cwd = self.workspace / cwd
        timeout = int(args.get("timeout", self.timeout))
        return _run_shell(command, cwd, timeout, self.max_output_chars)


class GitStatusTool(Tool):
    name = "git_status"
    description = "查看 Git 仓库状态与改动摘要（git status --short --branch 和 git diff --stat）。"
    cacheable = True
    parameters = {
        "type": "object",
        "properties": {"path": {"type": "string", "description": "仓库目录（默认工作区）"}},
    }

    def __init__(self, workspace: Path):
        self.workspace = Path(workspace)

    def execute(self, args: dict) -> ToolResult:
        path = Path(str(args.get("path", ".")))
        if not path.is_absolute():
            path = self.workspace / path
        parts: list[str] = []
        for cmd in (["git", "status", "--short", "--branch"], ["git", "diff", "--stat"]):
            try:
                proc = subprocess.run(
                    cmd,
                    cwd=str(path),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=30,
                )
            except (OSError, subprocess.SubprocessError) as e:
                parts.append(f"$ {' '.join(cmd)}\n执行失败: {e}")
                continue
            output = proc.stdout.strip() or proc.stderr.strip()
            parts.append(f"$ {' '.join(cmd)} (exit {proc.returncode})\n{output}")
        return ToolResult(ok=True, output="\n\n".join(parts))
