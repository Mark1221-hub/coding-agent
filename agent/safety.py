"""安全策略：危险命令检测、审批模式。"""

from __future__ import annotations

import re

from agent.utils.errors import SafetyError


DANGEROUS_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\brm\s+-rf\b", re.I), "递归强制删除（rm -rf）"),
    (re.compile(r"\brm\s+-fr\b", re.I), "递归强制删除（rm -fr）"),
    (re.compile(r"\brm\s+-r\b", re.I), "递归删除（rm -r）"),
    (re.compile(r"\brmdir\s+/s\b", re.I), "Windows 递归删除目录（rmdir /s）"),
    (re.compile(r"\bRemove-Item\b", re.I), "PowerShell Remove-Item"),
    (re.compile(r"\bdel\s+/[sq]\b", re.I), "Windows 强制删除（del /s /q）"),
    (re.compile(r"\bformat\b", re.I), "磁盘格式化"),
    (re.compile(r"\bmkfs\b", re.I), "创建文件系统"),
    (re.compile(r"\bshutdown\b", re.I), "关机/重启"),
    (re.compile(r"\breboot\b", re.I), "重启系统"),
    (re.compile(r"\bdiskpart\b", re.I), "diskpart 磁盘工具"),
    (re.compile(r"\bgit\s+push\b[^\n]*--force\b", re.I), "强制推送（--force）"),
    (re.compile(r"\bcurl\b[^\n]*\|\s*(?:ba)?sh\b", re.I), "管道安装脚本（curl | sh）"),
    (re.compile(r":\(\)\{\s*:\|:&\s*\}\s*;", re.I), "fork 炸弹"),
    (re.compile(r">\s*/dev/sd[a-z]", re.I), "直接写块设备"),
    (re.compile(r"\breg\s+delete\b", re.I), "删除注册表"),
    (re.compile(r"\bgit\s+reset\s+--hard\b", re.I), "git reset --hard"),
]


class SafetyManager:
    def __init__(self, mode: str = "ask", interactive: bool = True):
        if mode not in ("auto", "ask", "deny"):
            raise SafetyError(f"非法审批模式: {mode!r}")
        self.mode = mode
        self.interactive = interactive

    def check(self, tool_name: str, args: dict) -> None:
        """执行前检查；不安全时抛出 SafetyError。"""
        if tool_name != "run_command":
            return
        command = str(args.get("command", ""))
        match = self._match_danger(command)
        if not match:
            return
        reason = f"危险命令「{match[0].strip()}」：{match[1]}"
        if self.mode == "deny":
            raise SafetyError(f"已拒绝执行。{reason}")
        if self.mode == "ask":
            if not self.interactive:
                raise SafetyError(f"非交互模式已拒绝。{reason}")
            answer = input(f"[WARN] {reason}\n确认执行？[y/N] ").strip().lower()
            if answer not in ("y", "yes"):
                raise SafetyError(f"用户拒绝执行。{reason}")
        # auto 模式放行

    @staticmethod
    def _match_danger(command: str) -> tuple[str, str] | None:
        for pattern, label in DANGEROUS_PATTERNS:
            m = pattern.search(command)
            if m:
                return (m.group(0), label)
        return None
