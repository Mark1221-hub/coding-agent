"""文件读写工具：读取、写入、精准编辑、列目录。"""

from __future__ import annotations

from pathlib import Path

from agent.tools.base import Tool, ToolResult
from agent.utils.diff import compute_diff
from agent.utils.errors import ToolError


def resolve_path(path: str, base: Path) -> Path:
    """把相对路径解析到工作区内，越界则报错（路径边界防护）。"""
    p = Path(path)
    if not p.is_absolute():
        p = base / p
    p = p.resolve()
    base_resolved = base.resolve()
    try:
        p.relative_to(base_resolved)
    except ValueError:
        raise ToolError(f"路径越界（仅允许访问工作区 {base_resolved}）: {path}")
    return p


def _truncate(text: str, max_chars: int) -> str:
    if max_chars and len(text) > max_chars:
        return text[:max_chars] + "\n...(输出已截断)"
    return text


class ReadFileTool(Tool):
    name = "read_file"
    description = "读取文本文件内容，可指定行区间（从 1 开始，含端点）。"
    cacheable = True
    parameters = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "文件路径（相对工作区）"},
            "start_line": {"type": "integer", "description": "起始行号，默认 1"},
            "end_line": {"type": "integer", "description": "结束行号，默认到文件末尾"},
        },
        "required": ["path"],
    }

    def __init__(self, workspace: Path, max_output_chars: int = 20000):
        self.workspace = Path(workspace)
        self.max_output_chars = max_output_chars

    def execute(self, args: dict) -> ToolResult:
        try:
            path = resolve_path(str(args.get("path", ".")), self.workspace)
        except ToolError as e:
            return ToolResult(ok=False, error=str(e))
        if not path.exists():
            return ToolResult(ok=False, error=f"文件不存在: {path}")
        if path.is_dir():
            return ToolResult(ok=False, error=f"是目录，请改用 list_dir: {path}")
        try:
            data = path.read_bytes()
        except OSError as e:
            return ToolResult(ok=False, error=str(e))
        if b"\x00" in data[:4096]:
            return ToolResult(ok=False, error=f"二进制文件，跳过读取: {path}")
        text = data.decode("utf-8", errors="replace")
        lines = text.splitlines()
        start = int(args.get("start_line") or 1)
        end = int(args.get("end_line") or len(lines))
        start = max(1, start)
        end = min(len(lines), end)
        if start > end:
            return ToolResult(ok=False, error="start_line 大于 end_line")
        selected = lines[start - 1 : end]
        width = len(str(end))
        numbered = "\n".join(f"{i:>{width}} | {line}" for i, line in enumerate(selected, start))
        head = f"文件: {path}（共 {len(lines)} 行，显示 {len(selected)} 行）"
        return ToolResult(ok=True, output=_truncate(head + "\n" + numbered, self.max_output_chars))


class WriteFileTool(Tool):
    name = "write_file"
    description = "整体写入文件（覆盖已有内容），自动创建父目录。"
    parameters = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "文件路径（相对工作区）"},
            "content": {"type": "string", "description": "完整文件内容"},
        },
        "required": ["path", "content"],
    }

    def __init__(self, workspace: Path):
        self.workspace = Path(workspace)

    def execute(self, args: dict) -> ToolResult:
        try:
            path = resolve_path(str(args.get("path", ".")), self.workspace)
        except ToolError as e:
            return ToolResult(ok=False, error=str(e))
        content = str(args.get("content", ""))
        original = ""
        if path.exists():
            try:
                original = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                original = ""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        except OSError as e:
            return ToolResult(ok=False, error=str(e))
        diff = compute_diff(original, content, str(path))
        return ToolResult(ok=True, output=f"已写入 {path}（{len(content.encode('utf-8'))} 字节）", diff=diff)


class EditFileTool(Tool):
    name = "edit_file"
    description = (
        "精确编辑文件：把 old_string 替换为 new_string。默认要求唯一匹配；"
        "匹配多处时设置 replace=true 替换全部。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "文件路径（相对工作区）"},
            "old_string": {"type": "string", "description": "要查找的原文（注意空格与换行）"},
            "new_string": {"type": "string", "description": "替换后的内容"},
            "replace": {"type": "boolean", "description": "是否替换所有匹配，默认 false"},
        },
        "required": ["path", "old_string", "new_string"],
    }

    def __init__(self, workspace: Path):
        self.workspace = Path(workspace)

    def execute(self, args: dict) -> ToolResult:
        try:
            path = resolve_path(str(args.get("path", ".")), self.workspace)
        except ToolError as e:
            return ToolResult(ok=False, error=str(e))
        old = str(args.get("old_string", ""))
        new = str(args.get("new_string", ""))
        if not old:
            return ToolResult(ok=False, error="old_string 不能为空")
        if not path.exists():
            return ToolResult(ok=False, error=f"文件不存在: {path}")
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            return ToolResult(ok=False, error=str(e))
        count = text.count(old)
        if count == 0:
            return ToolResult(ok=False, error="未找到 old_string，请检查内容（注意空格与换行）")
        replace_all = bool(args.get("replace"))
        if count > 1 and not replace_all:
            return ToolResult(ok=False, error=f"old_string 出现 {count} 次，请提供更长上下文或设置 replace=true")
        new_text = text.replace(old, new) if replace_all else text.replace(old, new, 1)
        try:
            path.write_text(new_text, encoding="utf-8")
        except OSError as e:
            return ToolResult(ok=False, error=str(e))
        changed = count if replace_all else 1
        diff = compute_diff(text, new_text, str(path))
        return ToolResult(ok=True, output=f"已替换 {changed} 处（{path}）", diff=diff)


class ListDirTool(Tool):
    name = "list_dir"
    description = "列出目录内容（名称、类型、大小）。可递归，默认最多 200 项。"
    cacheable = True
    parameters = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "目录路径（相对工作区），默认 '.'"},
            "recursive": {"type": "boolean", "description": "是否递归列出子目录"},
            "max_items": {"type": "integer", "description": "最多返回项数，默认 200"},
        },
    }

    def __init__(self, workspace: Path, max_items: int = 200):
        self.workspace = Path(workspace)
        self.max_items = max_items

    def execute(self, args: dict) -> ToolResult:
        try:
            path = resolve_path(str(args.get("path", ".")), self.workspace)
        except ToolError as e:
            return ToolResult(ok=False, error=str(e))
        if not path.exists():
            return ToolResult(ok=False, error=f"目录不存在: {path}")
        if not path.is_dir():
            return ToolResult(ok=False, error=f"不是目录: {path}")
        recursive = bool(args.get("recursive"))
        max_items = int(args.get("max_items", self.max_items))
        try:
            iterator = path.rglob("*") if recursive else path.iterdir()
            entries = sorted(iterator, key=lambda p: (p.is_file(), p.name.lower()))
        except OSError as e:
            return ToolResult(ok=False, error=str(e))
        rows = [f"目录: {path}（递归: {recursive}）", f"{'名称':<40}\t类型\t大小"]
        shown = 0
        for entry in entries:
            if shown >= max_items:
                rows.append(f"...（已截断，共 {len(entries)} 项）")
                break
            try:
                kind = "DIR" if entry.is_dir() else "FILE"
                size = "" if entry.is_dir() else str(entry.stat().st_size)
            except OSError:
                kind, size = "?", ""
            rows.append(f"{str(entry.relative_to(path)):<40}\t{kind}\t{size}")
            shown += 1
        return ToolResult(ok=True, output="\n".join(rows))
