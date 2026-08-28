import json
import tempfile
import unittest
from pathlib import Path

from agent.config import Config
from agent.context import ContextManager
from agent.core import Agent, build_system_prompt
from agent.llm.types import LLMReply, Message, ToolCall
from agent.policy import LoopPolicy
from agent.safety import SafetyManager
from agent.tools import default_registry


class ScriptedLLM:
    """按脚本顺序返回回复；脚本项可以是 callable（接收 messages）。"""

    def __init__(self, script):
        self.script = list(script)
        self.calls = 0
        self.model = "scripted"

    def chat(self, messages, tools=None):
        item = self.script[min(self.calls, len(self.script) - 1)]
        self.calls += 1
        return item(messages) if callable(item) else item


def _tool_call(name, args, call_id="call_x"):
    return LLMReply(
        content=None,
        tool_calls=[ToolCall(id=call_id, name=name, arguments=json.dumps(args))],
        finish_reason="tool_calls",
    )


def _final(text):
    return LLMReply(content=text, tool_calls=[], finish_reason="stop")


class TestAgentLoop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmp.name)
        self.config = Config(workspace=self.workspace, mock=True, approval="auto")
        self.config.validate()

    def tearDown(self):
        self.tmp.cleanup()

    def _agent(self, llm, approval="auto"):
        registry = default_registry(self.workspace)
        context = ContextManager(build_system_prompt(self.config), budget_tokens=5000)
        safety = SafetyManager(mode=approval, interactive=False)
        policy = LoopPolicy(max_steps=10)
        events = []
        agent = Agent(
            config=self.config,
            llm=llm,
            registry=registry,
            context=context,
            safety=safety,
            policy=policy,
            on_event=events.append,
        )
        return agent, events

    def test_completes_task_with_tools(self):
        script = [
            _tool_call("write_file", {"path": "hello.txt", "content": "hi"}),
            _tool_call("read_file", {"path": "hello.txt"}),
            _final("任务完成，文件已写入"),
        ]
        agent, events = self._agent(ScriptedLLM(script))
        final = agent.run("写一个 hello.txt")
        self.assertEqual(final, "任务完成，文件已写入")
        self.assertEqual((self.workspace / "hello.txt").read_text(encoding="utf-8"), "hi")
        roles = [m.role for m in agent.history]
        self.assertIn("tool", roles)
        types = [e.get("type") for e in events]
        self.assertIn("tool", types)
        self.assertIn("final", types)

    def test_stops_at_max_steps(self):
        script = [_tool_call("list_dir", {"path": "."})]
        agent, _ = self._agent(ScriptedLLM(script))
        final = agent.run("一直列目录")
        self.assertIn("最大步数", final)

    def test_safety_deny_stops_after_consecutive_failures(self):
        script = [_tool_call("run_command", {"command": "rm -rf /tmp/x"})]
        agent, _ = self._agent(ScriptedLLM(script), approval="deny")
        final = agent.run("删除文件")
        self.assertIn("连续失败", final)
        last_tool = [m for m in agent.history if m.role == "tool"][-1]
        self.assertIn("危险命令", last_tool.content)

    def test_parse_error_recovery(self):
        def bad(messages):
            return LLMReply(
                content=None,
                tool_calls=[ToolCall(id="c1", name="read_file", arguments="garbage {{{")],
                finish_reason="tool_calls",
            )

        script = [bad, _final("已恢复并完成")]
        agent, events = self._agent(ScriptedLLM(script))
        final = agent.run("测试解析恢复")
        self.assertEqual(final, "已恢复并完成")
        contents = [m.content for m in agent.history]
        self.assertTrue(any("解析错误" in (c or "") for c in contents))
        self.assertTrue(any(e.get("type") == "parse_error" for e in events))


if __name__ == "__main__":
    unittest.main()

