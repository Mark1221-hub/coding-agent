"""模型输出解析：结构化 tool_calls 为主，文本协议兜底，全部自写。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from agent.llm.types import LLMReply
from agent.utils.errors import ParseError


@dataclass
class ToolInvocation:
    name: str
    arguments: dict
    tool_call_id: str = ""


def load_arguments(raw: str) -> dict:
    """解析工具参数 JSON，带容错修复（围栏、尾逗号、提取最外层对象）。"""
    if raw is None:
        return {}
    s = raw.strip()
    if not s:
        return {}
    try:
        value = json.loads(s)
        if isinstance(value, dict):
            return value
    except json.JSONDecodeError:
        pass
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s, flags=re.MULTILINE).strip()
    start, end = s.find("{"), s.rfind("}")
    if start != -1 and end > start:
        candidate = s[start : end + 1]
        candidate = re.sub(r",\s*([}\]])", r"\1", candidate)
        try:
            value = json.loads(candidate)
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            pass
    raise ParseError(f"无法解析工具参数 JSON: {raw[:120]!r}")


def parse_structured(tool_calls: list) -> list[ToolInvocation]:
    out: list[ToolInvocation] = []
    for tc in tool_calls:
        name = (tc.name or "").strip()
        if not name:
            raise ParseError("工具调用缺少名称")
        out.append(ToolInvocation(name=name, arguments=load_arguments(tc.arguments), tool_call_id=tc.id))
    return out


_TEXT_TOOL_RE = re.compile(r"```tool\s*\n(.*?)```", re.DOTALL)
_INLINE_JSON_RE = re.compile(r"\{[^{}]*\"(?:name|tool)\"\s*:\s*\"[^\"]+\"[^{}]*\}")


def parse_text_protocol(content: str | None) -> list[ToolInvocation]:
    """文本协议兜底：解析 ```tool 代码块中的 JSON。"""
    if not content:
        return []
    invocations: list[ToolInvocation] = []
    blocks = _TEXT_TOOL_RE.findall(content)
    for block in blocks:
        inv = _invocation_from_json(block)
        if inv:
            invocations.append(inv)
    if not blocks:
        for m in _INLINE_JSON_RE.finditer(content):
            inv = _invocation_from_json(m.group(0))
            if inv:
                invocations.append(inv)
    return invocations


def _invocation_from_json(text: str) -> ToolInvocation | None:
    try:
        obj = json.loads(text.strip())
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict):
        return None
    name = obj.get("name") or obj.get("tool")
    if not name or not isinstance(name, str):
        return None
    args = obj.get("arguments", {})
    if isinstance(args, str):
        args = load_arguments(args)
    if not isinstance(args, dict):
        args = {}
    return ToolInvocation(name=name, arguments=args)


def parse_reply(reply: LLMReply) -> list[ToolInvocation]:
    """主路径：原生 tool_calls；无则尝试文本协议。"""
    if reply.tool_calls:
        return parse_structured(reply.tool_calls)
    if reply.content:
        return parse_text_protocol(reply.content)
    return []


_TYPE_CHECKS = {
    "string": str,
    "integer": (int,),
    "number": (int, float),
    "boolean": bool,
    "null": type(None),
    "array": list,
    "object": dict,
}


def validate_against_schema(schema: dict, value: Any, path: str = "$") -> list[str]:
    """轻量 JSON Schema 校验（自写）：类型、必填、enum、嵌套对象。"""
    errors: list[str] = []
    if not schema:
        return errors
    expected = schema.get("type")
    if expected and expected not in ("object", "array"):
        ok = _TYPE_CHECKS.get(expected)
        if ok is not None:
            if expected == "integer" and isinstance(value, bool):
                errors.append(f"{path}: 期望 integer，实际 boolean")
            elif not isinstance(value, ok):
                errors.append(f"{path}: 期望 {expected}，实际 {type(value).__name__}")
        if "enum" in schema and value not in schema["enum"]:
            errors.append(f"{path}: 值 {value!r} 不在允许集合 {schema['enum']} 内")
        return errors
    if expected == "array":
        if not isinstance(value, list):
            errors.append(f"{path}: 期望 array，实际 {type(value).__name__}")
            return errors
        items = schema.get("items")
        if items:
            for i, item in enumerate(value):
                errors.extend(validate_against_schema(items, item, f"{path}[{i}]"))
        return errors
    if not isinstance(value, dict):
        errors.append(f"{path}: 期望 object，实际 {type(value).__name__}")
        return errors
    for req in schema.get("required", []):
        if req not in value:
            errors.append(f"{path}: 缺少必填字段 {req!r}")
    for key, sub in (schema.get("properties") or {}).items():
        if key in value:
            errors.extend(validate_against_schema(sub, value[key], f"{path}.{key}"))
    return errors

