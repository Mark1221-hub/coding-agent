"""Agent 主循环：调用 LLM、解析输出、执行工具、管理上下文与终止条件。"""

from __future__ import annotations

import threading
import time
from typing import Callable, Optional

from agent.config import Config
from agent.context import ContextManager
from agent.llm.client import LLMClient
from agent.llm.costing import CostTracker
from agent.llm.types import Message
from agent.policy import LoopPolicy, LoopState
from agent.parser.output import ToolInvocation, parse_reply
from agent.safety import SafetyManager
from agent.session import SessionStore
from agent.tools.base import ToolResult
from agent.tools.registry import ToolRegistry
from agent.utils.errors import AgentError, ContextError, LLMError, ParseError, SafetyError
from agent.utils.logging import Logger


def build_system_prompt(config: Config) -> str:
    return f"""你是 coding-agent，一个通过命令行工具自主完成编程任务的智能体。

工作区：{config.workspace}

使用规则：
1. 把任务拆成小步骤，通过工具逐步推进；每轮可以调用多个工具。
2. 工具调用参数必须是合法 JSON；路径相对于工作区。
3. 观察每个工具的结果（尤其是退出码与报错）后再决定下一步。
4. 工具失败时，分析原因并修正，但不要无意义地重复同样的调用。
5. 任务完成后，用最终回答总结你做了什么、结果如何，并且不要再调用工具。
6. 不要编造工具结果；所有信息必须来自工具输出。
7. 谨慎使用危险命令（删除、强制推送等），避免破坏性操作。
8. 如果无法完成任务，明确说明原因与建议。"""


def _tool_calls_to_api(reply) -> list[dict]:
    return [
        {
            "id": tc.id,
            "type": "function",
            "function": {"name": tc.name, "arguments": tc.arguments},
        }
        for tc in reply.tool_calls
    ]


def _short(text: str, limit: int = 300) -> str:
    if not text:
        return ""
    text = text.strip().replace("\n", " ")
    return text if len(text) <= limit else text[:limit] + "..."


class Agent:
    def __init__(
        self,
        config: Config,
        llm: LLMClient,
        registry: ToolRegistry,
        context: ContextManager,
        safety: SafetyManager,
        policy: LoopPolicy,
        session: Optional[SessionStore] = None,
        logger: Optional[Logger] = None,
        on_event: Optional[Callable[[dict], None]] = None,
        stop_event: Optional[threading.Event] = None,
    ):
        self.config = config
        self.llm = llm
        self.registry = registry
        self.context = context
        self.safety = safety
        self.policy = policy
        self.session = session
        self.logger = logger
        self.on_event = on_event
        self.stop_event = stop_event or threading.Event()
        self.history: list[Message] = []
        self.system_prompt = build_system_prompt(config)
        self.cost_tracker = CostTracker(
            price_input=config.price_input,
            price_output=config.price_output,
            price_cache_hit=config.price_cache_hit,
        )
        if session and session.path.exists():
            self._restore_session(session)

    # ---------- 事件与日志 ----------

    def _emit(self, event: dict) -> None:
        if self.on_event:
            self.on_event(event)
        if self.logger:
            level = "error" if event.get("type") == "error" else "info"
            getattr(self.logger, level)(event.get("type", "event"), **event)
        if self.session:
            self.session.append([SessionStore.event_entry(event)])

    # ---------- 会话 ----------

    def _restore_session(self, session: SessionStore) -> None:
        for entry in session.load():
            if entry.get("type") != "message":
                continue
            data = entry.get("message", {})
            if not isinstance(data, dict) or "role" not in data:
                continue
            self.history.append(
                Message(
                    role=data.get("role", "user"),
                    content=data.get("content"),
                    tool_call_id=data.get("tool_call_id"),
                    tool_calls=data.get("tool_calls"),
                    name=data.get("name"),
                )
            )

    def clear_history(self) -> None:
        self.history = []

    # ---------- 主循环 ----------

    def run(self, task: str) -> str:
        self.history.append(Message(role="user", content=task))
        self._emit({"type": "user", "content": task})
        state = LoopState()
        final_text = ""

        for step in range(1, self.config.max_steps + 1):
            if self.stop_event.is_set():
                final_text = "已停止（用户中断）"
                self._emit({"type": "stop", "reason": final_text})
                break
            state.step = step
            try:
                msgs, ctx_stats = self.context.prepare([self.context.system_message()] + self.history)
            except ContextError as e:
                final_text = f"上下文错误：{e}"
                self._emit({"type": "error", "message": final_text})
                break
            if ctx_stats["dropped_groups"] or ctx_stats["truncated"] or ctx_stats["summarized"]:
                self._emit({"type": "context", **ctx_stats})

            t0 = time.time()
            try:
                reply = self.llm.chat(msgs, tools=self.registry.specs())
            except LLMError as e:
                final_text = f"LLM 调用失败：{e}"
                self._emit({"type": "error", "message": final_text})
                break
            elapsed = round(time.time() - t0, 3)
            self._emit(
                {
                    "type": "llm",
                    "model": getattr(self.llm, "model", ""),
                    "usage": reply.usage,
                    "elapsed": elapsed,
                    "reasoning": reply.reasoning,
                }
            )
            if reply.usage:
                state.last_usage_total = reply.usage.get("total_tokens", 0)
                self.cost_tracker.add(reply.usage)

            try:
                invocations = parse_reply(reply)
            except ParseError as e:
                self.history.append(Message(role="assistant", content=reply.content))
                self.history.append(
                    Message(role="system", content=f"解析错误：{e}。请重新输出合法的工具调用。")
                )
                self._emit({"type": "parse_error", "message": str(e)})
                continue

            if not invocations:
                final_text = reply.content or "（模型没有给出最终回答）"
                self.history.append(Message(role="assistant", content=reply.content))
                self._emit({"type": "final", "content": final_text})
                break

            assistant_msg = Message(
                role="assistant", content=reply.content, tool_calls=_tool_calls_to_api(reply)
            )
            self.history.append(assistant_msg)
            entries = [SessionStore.message_entry(assistant_msg)]
            all_failed = True

            for inv in invocations:
                t1 = time.time()
                result = self._execute_safely(inv)
                elapsed_tool = round(time.time() - t1, 3)
                self._emit(
                    {
                        "type": "tool",
                        "name": inv.name,
                        "arguments": inv.arguments,
                        "ok": result.ok,
                        "elapsed": elapsed_tool,
                        "output": _short(result.output),
                        "diff": (result.diff or "")[:4000],
                    }
                )
                tool_msg = Message(
                    role="tool",
                    tool_call_id=inv.tool_call_id,
                    content=result.to_message_content(),
                )
                self.history.append(tool_msg)
                entries.append(SessionStore.message_entry(tool_msg))
                if result.ok:
                    all_failed = False

            if self.session:
                self.session.append(entries)

            stopped, reason = self.policy.check(
                state, has_tool_calls=True, all_failed=all_failed
            )
            if stopped:
                final_text = f"停止：{reason}"
                self._emit({"type": "stop", "reason": reason})
                break
        else:
            final_text = f"达到最大步数 {self.config.max_steps}，任务未完成。"
            self._emit({"type": "stop", "reason": final_text})

        self._emit({"type": "usage", **self.cost_tracker.summary()})
        self._emit({"type": "done", "final": final_text})
        return final_text

    def _execute_safely(self, inv: ToolInvocation) -> ToolResult:
        try:
            self.safety.check(inv.name, inv.arguments)
            return self.registry.execute(inv.name, inv.arguments)
        except (SafetyError, AgentError) as e:
            return ToolResult(ok=False, error=str(e))
