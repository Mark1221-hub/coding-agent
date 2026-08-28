"""手写 OpenAI 兼容客户端（httpx + SSE 流解析），不依赖官方 SDK。"""

from __future__ import annotations

import json
import time
from typing import Optional

import httpx

from agent.llm.types import LLMReply, Message, ToolCall
from agent.utils.errors import LLMError


RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


class LLMClient:
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.deepseek.com",
        model: str = "deepseek-chat",
        timeout: float = 120.0,
        max_retries: int = 3,
        stream: bool = True,
        include_usage: bool = False,
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.max_retries = max_retries
        self.stream = stream
        self.include_usage = include_usage
        self._headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

    @property
    def endpoint(self) -> str:
        return f"{self.base_url}/chat/completions"

    def chat(self, messages: list[Message], tools: Optional[list[dict]] = None) -> LLMReply:
        payload: dict = {
            "model": self.model,
            "messages": [m.to_dict() if hasattr(m, "to_dict") else m for m in messages],
        }
        if tools:
            payload["tools"] = tools
        if self.stream:
            payload["stream"] = True
            if self.include_usage:
                payload["stream_options"] = {"include_usage": True}
            return self._request_stream(payload)
        return self._request_once(payload)

    # ---------- 非流式 ----------

    def _request_once(self, payload: dict) -> LLMReply:
        last_error: Optional[LLMError] = None
        for attempt in range(self.max_retries + 1):
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    resp = client.post(self.endpoint, headers=self._headers, json=payload)
                return self._parse_response(resp)
            except LLMError as e:
                if not e.retryable:
                    raise
                last_error = e
            except httpx.HTTPError as e:
                last_error = LLMError(f"网络错误: {e}", retryable=True)
            if attempt < self.max_retries:
                time.sleep(0.5 * (2 ** attempt))
        raise last_error  # type: ignore[misc]

    def _parse_response(self, resp: httpx.Response) -> LLMReply:
        try:
            data = resp.json()
        except json.JSONDecodeError:
            raise LLMError(f"响应不是合法 JSON (HTTP {resp.status_code})", retryable=False)
        if resp.status_code >= 400:
            msg = ""
            if isinstance(data, dict):
                err = data.get("error", {})
                msg = err.get("message", "") if isinstance(err, dict) else str(err)
            raise LLMError(
                f"API 错误 {resp.status_code}: {msg or resp.text[:300]}",
                retryable=resp.status_code in RETRYABLE_STATUS,
            )
        return self._extract(data)

    @staticmethod
    def _extract(data: dict) -> LLMReply:
        choice = data["choices"][0]
        msg = choice.get("message", {}) or {}
        tool_calls = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function", {}) or {}
            tool_calls.append(
                ToolCall(
                    id=tc.get("id", ""),
                    name=fn.get("name", ""),
                    arguments=fn.get("arguments", "") or "{}",
                )
            )
        return LLMReply(
            content=msg.get("content"),
            tool_calls=tool_calls,
            finish_reason=choice.get("finish_reason", ""),
            usage=data.get("usage"),
            raw=data,
        )

    # ---------- 流式（SSE） ----------

    def _request_stream(self, payload: dict) -> LLMReply:
        last_error: Optional[LLMError] = None
        for attempt in range(self.max_retries + 1):
            try:
                return self._stream_once(payload)
            except LLMError as e:
                if not e.retryable:
                    raise
                last_error = e
            except httpx.HTTPError as e:
                last_error = LLMError(f"网络错误: {e}", retryable=True)
            if attempt < self.max_retries:
                time.sleep(0.5 * (2 ** attempt))
        raise last_error  # type: ignore[misc]

    def _stream_once(self, payload: dict) -> LLMReply:
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_calls: dict[int, dict] = {}
        finish_reason = ""
        usage = None
        with httpx.Client(timeout=self.timeout) as client:
            with client.stream("POST", self.endpoint, headers=self._headers, json=payload) as resp:
                if resp.status_code >= 400:
                    body = resp.read().decode("utf-8", "replace")
                    raise LLMError(
                        f"API 错误 {resp.status_code}: {body[:300]}",
                        retryable=resp.status_code in RETRYABLE_STATUS,
                    )
                for line in resp.iter_lines():
                    line = line.strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    if chunk.get("usage"):
                        usage = chunk["usage"]
                    if chunk.get("error"):
                        raise LLMError(f"API 错误: {chunk['error']}", retryable=False)
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    choice = choices[0]
                    if not finish_reason:
                        finish_reason = choice.get("finish_reason") or ""
                    delta = choice.get("delta", {}) or {}
                    if delta.get("content"):
                        content_parts.append(delta["content"])
                    if delta.get("reasoning_content"):
                        reasoning_parts.append(delta["reasoning_content"])
                    for tc in delta.get("tool_calls") or []:
                        idx = tc.get("index", 0)
                        slot = tool_calls.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                        if tc.get("id"):
                            slot["id"] = tc["id"]
                        fn = tc.get("function") or {}
                        if fn.get("name"):
                            slot["name"] = fn["name"]
                        if fn.get("arguments"):
                            slot["arguments"] += fn["arguments"]
        ordered = [tool_calls[i] for i in sorted(tool_calls)]
        calls = [
            ToolCall(id=s["id"], name=s["name"], arguments=s["arguments"] or "{}")
            for s in ordered
        ]
        return LLMReply(
            content="".join(content_parts) or None,
            tool_calls=calls,
            finish_reason=finish_reason,
            usage=usage,
            reasoning="".join(reasoning_parts),
        )

