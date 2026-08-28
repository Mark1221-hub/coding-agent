import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from agent.batch import BatchTask, load_tasks, run_batch
from agent.config import Config
from agent.llm.types import LLMReply, ToolCall
from agent.utils.errors import AgentError


_active = 0
_max_active = 0
_lock = threading.Lock()


class BatchLLM:
    def __init__(self, fail: bool = False):
        self.calls = 0
        self.fail = fail

    def chat(self, messages, tools=None):
        global _active, _max_active
        with _lock:
            _active += 1
            _max_active = max(_max_active, _active)
        try:
            time.sleep(0.2)
            self.calls += 1
            if self.fail:
                raise RuntimeError("故意失败")
            last_user = next((m.content for m in reversed(messages) if m.role == "user"), "?")
            if self.calls == 1:
                return LLMReply(
                    content=None,
                    tool_calls=[
                        ToolCall(
                            id="c1",
                            name="write_file",
                            arguments=json.dumps({"path": "result.txt", "content": last_user}),
                        )
                    ],
                    finish_reason="tool_calls",
                )
            return LLMReply(content="完成", tool_calls=[], finish_reason="stop")
        finally:
            with _lock:
                _active -= 1


class TestBatch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)
        self.config = Config(workspace=self.ws, mock=True, approval="auto", max_workers=2)
        self.config.session_path = self.ws / ".agent_sessions" / "default.jsonl"
        self.config.validate()

    def tearDown(self):
        self.tmp.cleanup()

    def test_load_tasks_json(self):
        p = self.ws / "tasks.json"
        p.write_text(
            json.dumps([{"name": "a", "task": "t1", "subdir": "s1"}, {"name": "b", "task": "t2"}]),
            encoding="utf-8",
        )
        tasks = load_tasks(p)
        self.assertEqual(len(tasks), 2)
        self.assertEqual(tasks[0].subdir, "s1")
        self.assertEqual(tasks[1].subdir, ".")

    def test_load_tasks_jsonl(self):
        p = self.ws / "tasks.jsonl"
        p.write_text('{"name": "a", "task": "t1"}\n{"name": "b", "task": "t2"}\n', encoding="utf-8")
        tasks = load_tasks(p)
        self.assertEqual(len(tasks), 2)

    def test_duplicate_names_rejected(self):
        p = self.ws / "tasks.json"
        p.write_text(json.dumps([{"name": "a", "task": "t1"}, {"name": "a", "task": "t2"}]), encoding="utf-8")
        with self.assertRaises(AgentError):
            load_tasks(p)

    def test_parallel_isolation_and_concurrency(self):
        global _max_active
        _max_active = 0
        tasks = [
            BatchTask(name="a", task="任务A", subdir="a"),
            BatchTask(name="b", task="任务B", subdir="b"),
        ]
        results = run_batch(self.config, tasks, lambda cfg: BatchLLM(), max_workers=2)
        self.assertEqual(len(results), 2)
        for r in results:
            self.assertTrue(r.ok, r.final)
            self.assertEqual(r.final, "完成")
        self.assertEqual((self.ws / "a" / "result.txt").read_text(encoding="utf-8"), "任务A")
        self.assertEqual((self.ws / "b" / "result.txt").read_text(encoding="utf-8"), "任务B")
        self.assertGreaterEqual(_max_active, 2)
        self.assertTrue((self.ws / ".agent_sessions" / "a.jsonl").exists())
        self.assertTrue((self.ws / ".agent_sessions" / "b.jsonl").exists())

    def test_failure_isolation(self):
        tasks = [
            BatchTask(name="ok", task="正常", subdir="ok"),
            BatchTask(name="bad", task="失败", subdir="bad"),
        ]

        def factory(cfg):
            return BatchLLM(fail=cfg.workspace.name == "bad")

        results = run_batch(self.config, tasks, factory, max_workers=2)
        by_name = {r.name: r for r in results}
        self.assertTrue(by_name["ok"].ok)
        self.assertFalse(by_name["bad"].ok)
        self.assertIn("任务异常", by_name["bad"].final)

    def test_subdir_escape_rejected(self):
        tasks = [BatchTask(name="x", task="t", subdir="../outside")]
        results = run_batch(self.config, tasks, lambda cfg: BatchLLM(), max_workers=1)
        self.assertFalse(results[0].ok)
        self.assertIn("越界", results[0].final)


if __name__ == "__main__":
    unittest.main()

