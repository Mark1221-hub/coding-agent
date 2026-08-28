"""终止条件与循环策略。题目点名的自写逻辑。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class LoopState:
    step: int = 0
    consecutive_tool_failures: int = 0
    last_usage_total: int = 0


class LoopPolicy:
    def __init__(self, max_steps: int = 30, max_consecutive_failures: int = 3):
        self.max_steps = max_steps
        self.max_consecutive_failures = max_consecutive_failures

    def check(
        self,
        state: LoopState,
        *,
        has_tool_calls: bool,
        all_failed: bool,
        budget_exceeded: bool = False,
    ) -> tuple[bool, str]:
        if state.step >= self.max_steps:
            return True, f"达到最大步数 {self.max_steps}"
        if budget_exceeded:
            return True, "上下文预算超限"
        if not has_tool_calls:
            return True, "模型未调用工具（任务完成）"
        if all_failed:
            state.consecutive_tool_failures += 1
            if state.consecutive_tool_failures >= self.max_consecutive_failures:
                return True, f"工具连续失败 {self.max_consecutive_failures} 次"
        else:
            state.consecutive_tool_failures = 0
        return False, ""

