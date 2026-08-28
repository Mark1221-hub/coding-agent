import unittest

from agent.context import ContextManager
from agent.llm.tokens import configure_tokenizer, estimate_tokens, messages_tokens, truncate_text
from agent.llm.types import Message
from agent.utils.errors import ContextError


def _messages(contents: list[tuple[str, str]]) -> list[Message]:
    """contents: [(role, content)]，第一条为 system。"""
    return [Message(role=role, content=content) for role, content in contents]


class TestTokens(unittest.TestCase):
    def test_estimate(self):
        self.assertGreater(estimate_tokens("你好世界"), 0)
        self.assertGreater(estimate_tokens("a" * 400), 0)
        self.assertGreater(messages_tokens([Message(role="user", content="hi")]), 0)

    def test_heuristic_strategy(self):
        configure_tokenizer("heuristic")
        try:
            self.assertGreater(estimate_tokens("a" * 400), 80)
        finally:
            configure_tokenizer("auto")

    def test_truncate(self):
        text = "x" * 10000
        out = truncate_text(text, 100)
        self.assertIn("已截断", out)
        self.assertLess(len(out), len(text))
        self.assertEqual(truncate_text("short", 1000), "short")


class TestContextManager(unittest.TestCase):
    def test_no_op_when_under_budget(self):
        ctx = ContextManager("system", budget_tokens=10000)
        msgs = _messages([("system", "s"), ("user", "任务一"), ("assistant", "好的")])
        prepared, stats = ctx.prepare(msgs)
        self.assertEqual(len(prepared), 3)
        self.assertEqual(stats["dropped_groups"], 0)
        self.assertEqual(stats["truncated"], 0)

    def test_drop_old_exchanges(self):
        ctx = ContextManager("system", keep_recent_exchanges=2)
        msgs = _messages(
            [
                ("system", "s"),
                ("user", "任务一"), ("assistant", "回答一"),
                ("user", "任务二"), ("assistant", "回答二"),
                ("user", "任务三"), ("assistant", "回答三"),
                ("user", "任务四"), ("assistant", "回答四"),
            ]
        )
        kept, dropped = ctx._drop_old_exchanges(msgs)
        self.assertEqual(dropped, 1)
        contents = [m.content for m in kept]
        self.assertIn("任务一", contents)  # 保留原始任务
        self.assertNotIn("任务二", contents)  # 丢弃中间组
        self.assertIn("任务三", contents)
        self.assertIn("任务四", contents)

    def test_truncate_oversized_tool_output(self):
        ctx = ContextManager("system", budget_tokens=2000)
        big_tool = Message(role="tool", tool_call_id="c1", content="y" * 20000)
        msgs = _messages([("system", "s"), ("user", "任务")]) + [big_tool]
        truncated_msgs, count = ctx._truncate_oversized(msgs)
        self.assertEqual(count, 1)
        self.assertIn("已截断", truncated_msgs[-1].content)
        self.assertLess(messages_tokens(truncated_msgs), messages_tokens(msgs))

    def test_prepare_raises_when_uncompressible(self):
        ctx = ContextManager("system", budget_tokens=100, keep_recent_exchanges=1)
        msgs = _messages([("system", "s"), ("user", "任务"), ("assistant", "a" * 5000)])
        with self.assertRaises(ContextError):
            ctx.prepare(msgs)

    def test_prepare_drops_and_summarizes(self):
        ctx = ContextManager("system", budget_tokens=600, keep_recent_exchanges=2)
        msgs = _messages(
            [
                ("system", "s"),
                ("user", "任务一"), ("assistant", "b" * 800),
                ("user", "任务二"), ("assistant", "c" * 800),
                ("user", "任务三"), ("assistant", "d" * 800),
                ("user", "任务四"), ("assistant", "e" * 800),
            ]
        )
        prepared, stats = ctx.prepare(msgs)
        self.assertGreater(stats["dropped_groups"], 0)
        self.assertTrue(stats["summarized"])
        self.assertLessEqual(messages_tokens(prepared), 600)


if __name__ == "__main__":
    unittest.main()
