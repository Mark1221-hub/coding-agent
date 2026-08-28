"""补丁式 diff 生成（基于标准库 difflib）。"""

from __future__ import annotations

import difflib


def compute_diff(old: str, new: str, label: str = "file") -> str:
    """生成 unified diff；内容相同时返回空字符串。"""
    if old == new:
        return ""
    lines = list(
        difflib.unified_diff(
            old.splitlines(),
            new.splitlines(),
            fromfile=label,
            tofile=label,
            lineterm="",
        )
    )
    return "\n".join(lines)

