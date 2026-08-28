"""上下文管理：token 预算、旧对话裁剪、长输出截断、摘要压缩。题目点名的自写逻辑。"""

from __future__ import annotations

from dataclasses import replace
from typing import Callable, Optional

from agent.llm.tokens import estimate_tokens, messages_tokens, truncate_text
from agent.llm.types import Message
from agent.utils.errors import ContextError


class ContextManager:
    def __init__(
        self,
        system_prompt: str,
        budget_tokens: int = 56000,
        keep_recent_exchanges: int = 4,
        summarize_fn: Optional[Callable[[str], str]] = None,
    ):
        self.system_prompt = system_prompt
        self.budget_tokens = budget_tokens
        self.keep_recent_exchanges = max(1, keep_recent_exchanges)
        self.summarize_fn = summarize_fn

    def system_message(self) -> Message:
        return Message(role="system", content=self.system_prompt)

    def prepare(self, messages: list[Message]) -> tuple[list[Message], dict]:
        """返回（可用消息列表, 统计信息）。不修改传入的消息。"""
        stats = {"dropped_groups": 0, "truncated": 0, "summarized": False}
        msgs = list(messages)
        if messages_tokens(msgs) <= self.budget_tokens:
            return msgs, stats

        if self.budget_tokens >= 2000:
            msgs, stats["truncated"] = self._truncate_oversized(msgs)
            if messages_tokens(msgs) <= self.budget_tokens:
                return msgs, stats

        msgs, stats["dropped_groups"] = self._drop_old_exchanges(msgs)
        if messages_tokens(msgs) <= self.budget_tokens:
            return msgs, stats

        msgs = self._summarize(msgs)
        stats["summarized"] = True
        if messages_tokens(msgs) > self.budget_tokens:
            raise ContextError(
                "上下文超出预算且无法压缩，请清空会话或增大 AGENT_CONTEXT_BUDGET"
            )
        return msgs, stats

    def _truncate_oversized(self, messages: list[Message]) -> tuple[list[Message], int]:
        msgs = list(messages)
        truncated = 0
        guard = 0
        while messages_tokens(msgs) > self.budget_tokens and guard < 50:
            guard += 1
            big = [
                (i, m)
                for i, m in enumerate(msgs)
                if m.role == "tool" and m.content and estimate_tokens(m.content) > 4000
            ]
            if not big:
                break
            i, m = max(big, key=lambda t: estimate_tokens(t[1].content))
            msgs[i] = replace(m, content=truncate_text(m.content, 1500))
            truncated += 1
        return msgs, truncated

    def _group_exchanges(self, messages: list[Message]) -> list[list[Message]]:
        groups: list[list[Message]] = []
        current: list[Message] = []
        for m in messages[1:]:  # messages[0] 假定为 system
            if m.role == "user":
                if current:
                    groups.append(current)
                current = [m]
            else:
                current.append(m)
        if current:
            groups.append(current)
        return groups

    def _drop_old_exchanges(self, messages: list[Message]) -> tuple[list[Message], int]:
        if len(messages) <= 2:
            return messages, 0
        groups = self._group_exchanges(messages)
        if len(groups) <= self.keep_recent_exchanges:
            return messages, 0
        # 保留第一组（原始任务）与最近 keep_recent_exchanges 组
        keep_idx = set(range(len(groups)))
        for i in range(1, len(groups) - self.keep_recent_exchanges):
            keep_idx.discard(i)
        kept: list[Message] = [messages[0]]
        for i, group in enumerate(groups):
            if i in keep_idx:
                kept.extend(group)
        return kept, len(groups) - len(keep_idx)

    def _plain_summary(self, text: str) -> str:
        text = text.strip()
        return text[:500] + (" ..." if len(text) > 500 else "")

    def _summarize(self, messages: list[Message]) -> list[Message]:
        if len(messages) <= 4:
            return messages
        prefix = messages[:2]  # system + 初始用户任务
        tail = messages[-4:]
        middle = messages[2:-4]
        if not middle:
            return messages
        text = "\n".join(m.to_dict().get("content") or "" for m in middle)
        if self.summarize_fn:
            try:
                summary = self.summarize_fn(text)
            except Exception:
                summary = self._plain_summary(text)
        else:
            summary = self._plain_summary(text)
        note = Message(role="system", content=f"（以下是对先前对话的摘要）{summary}")
        return prefix + [note] + tail

