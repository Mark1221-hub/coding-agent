"""token 估算：优先 tiktoken 精确计数，不可用时回退到无依赖启发式估计。"""

from __future__ import annotations

import math
import re
import threading


_CJK_RE = re.compile(r"[\u3000-\u303f\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef]")

_strategy = "auto"  # auto / tiktoken / heuristic
_encoding = None
_tiktoken_error: Exception | None = None


def configure_tokenizer(strategy: str = "auto") -> None:
    """设置 token 计数策略：auto=优先 tiktoken；tiktoken=强制；heuristic=仅启发式。"""
    global _strategy
    _strategy = strategy if strategy in ("auto", "tiktoken", "heuristic") else "auto"


def _get_encoding():
    global _encoding, _tiktoken_error
    if _encoding is not None:
        return _encoding
    if _tiktoken_error is not None:
        return None
    result: dict = {}

    def _load():
        try:
            import tiktoken

            result["enc"] = tiktoken.get_encoding("cl100k_base")
        except Exception as e:  # 未安装或无法下载编码表时回退
            result["err"] = e

    loader = threading.Thread(target=_load, daemon=True)
    loader.start()
    loader.join(timeout=5.0)
    if loader.is_alive():
        # 编码表下载在受限网络下可能长时间无响应，直接回退启发式，避免卡死
        _tiktoken_error = TimeoutError("tiktoken 编码表加载超时，已回退启发式估算")
        _encoding = None
        return None
    if "err" in result:
        _tiktoken_error = result["err"]
        _encoding = None
    else:
        _encoding = result["enc"]
    return _encoding


def estimate_tokens(text: str) -> int:
    """估算一段文本的 token 数。tiktoken 可用且策略允许时用精确计数，否则启发式。"""
    if not text:
        return 0
    if _strategy != "heuristic":
        enc = _get_encoding()
        if enc is not None:
            try:
                return len(enc.encode(text, disallowed_special=()))
            except Exception:
                pass
    return _heuristic_tokens(text)


def _heuristic_tokens(text: str) -> int:
    """启发式：CJK 约 1 token/字，其余约 4 字符/token，偏保守。"""
    cjk = len(_CJK_RE.findall(text))
    rest = len(text) - cjk
    return max(1, cjk + math.ceil(rest / 4))


def message_tokens(msg) -> int:
    """估算单条消息的 token 数（含消息结构开销）。"""
    total = 4
    if getattr(msg, "role", None):
        total += 1
    content = getattr(msg, "content", None)
    if content:
        total += estimate_tokens(content)
    tool_calls = getattr(msg, "tool_calls", None)
    if tool_calls:
        for call in tool_calls:
            total += 10
            fn = call.get("function", {}) if isinstance(call, dict) else {}
            total += estimate_tokens(str(fn.get("name", "")))
            total += estimate_tokens(str(fn.get("arguments", "")))
    if getattr(msg, "tool_call_id", None):
        total += 5 + estimate_tokens(str(msg.tool_call_id))
    if getattr(msg, "name", None):
        total += 5 + estimate_tokens(str(msg.name))
    return total


def messages_tokens(messages) -> int:
    return sum(message_tokens(m) for m in messages)


def truncate_text(text: str, max_tokens: int, suffix: str = "\n...(输出已截断)") -> str:
    """按 token 预算截断文本（近似）。"""
    if estimate_tokens(text) <= max_tokens:
        return text
    target_chars = max(80, int(max_tokens * 2.5))
    return text[:target_chars] + suffix
