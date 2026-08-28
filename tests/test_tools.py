import tempfile
import unittest
from pathlib import Path

from agent.safety import SafetyManager
from agent.tools import default_registry
from agent.tools.files import EditFileTool, ReadFileTool, WriteFileTool
from agent.utils.errors import SafetyError


class TestFileTools(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_write_read_edit(self):
        writer = WriteFileTool(self.workspace)
        reader = ReadFileTool(self.workspace)
        editor = EditFileTool(self.workspace)

        res = writer.execute({"path": "src/a.py", "content": "print('hello')\nprint('world')\n"})
        self.assertTrue(res.ok)
        self.assertTrue((self.workspace / "src" / "a.py").exists())

        res = reader.execute({"path": "src/a.py"})
        self.assertTrue(res.ok)
        self.assertIn("print('hello')", res.output)

        res = editor.execute(
            {"path": "src/a.py", "old_string": "hello", "new_string": "你好"}
        )
        self.assertTrue(res.ok)
        content = (self.workspace / "src" / "a.py").read_text(encoding="utf-8")
        self.assertIn("你好", content)

    def test_edit_ambiguous_requires_replace(self):
        editor = EditFileTool(self.workspace)
        (self.workspace / "b.py").write_text("x = 1\nx = 1\n", encoding="utf-8")
        res = editor.execute(
            {"path": "b.py", "old_string": "x = 1", "new_string": "y = 2"}
        )
        self.assertFalse(res.ok)
        self.assertIn("2 次", res.error)
        res = editor.execute(
            {"path": "b.py", "old_string": "x = 1", "new_string": "y = 2", "replace": True}
        )
        self.assertTrue(res.ok)
        self.assertEqual((self.workspace / "b.py").read_text(encoding="utf-8"), "y = 2\ny = 2\n")

    def test_path_escape_rejected(self):
        writer = WriteFileTool(self.workspace)
        res = writer.execute({"path": "../escape.txt", "content": "x"})
        self.assertFalse(res.ok)
        self.assertIn("越界", res.error)

    def test_read_missing_file(self):
        reader = ReadFileTool(self.workspace)
        res = reader.execute({"path": "nope.txt"})
        self.assertFalse(res.ok)
        self.assertIn("不存在", res.error)


class TestRegistry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.registry = default_registry(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_specs_and_unknown_tool(self):
        specs = self.registry.specs()
        names = {s["function"]["name"] for s in specs}
        self.assertIn("run_command", names)
        self.assertIn("write_file", names)
        res = self.registry.execute("no_such_tool", {})
        self.assertFalse(res.ok)
        self.assertIn("未知工具", res.error)

    def test_schema_validation_before_execution(self):
        res = self.registry.execute("write_file", {"path": "a.txt"})  # 缺 content
        self.assertFalse(res.ok)
        self.assertIn("参数校验失败", res.error)

    def test_run_command(self):
        res = self.registry.execute("run_command", {"command": "echo hello"})
        self.assertTrue(res.ok)
        self.assertIn("hello", res.output)

    def test_list_and_search(self):
        ws = Path(self.tmp.name)
        (ws / "demo.py").write_text("def needle():\n    pass\n", encoding="utf-8")
        res = self.registry.execute("list_dir", {"path": "."})
        self.assertTrue(res.ok)
        self.assertIn("demo.py", res.output)
        res = self.registry.execute("search_code", {"pattern": "needle"})
        self.assertTrue(res.ok)
        self.assertIn("needle", res.output)
        res = self.registry.execute("glob_files", {"pattern": "**/*.py"})
        self.assertTrue(res.ok)
        self.assertIn("demo.py", res.output)


class TestSafety(unittest.TestCase):
    def test_deny_mode_blocks_dangerous(self):
        mgr = SafetyManager(mode="deny")
        with self.assertRaises(SafetyError):
            mgr.check("run_command", {"command": "rm -rf /tmp/x"})
        with self.assertRaises(SafetyError):
            mgr.check("run_command", {"command": "git push origin main --force"})

    def test_auto_mode_allows(self):
        mgr = SafetyManager(mode="auto")
        mgr.check("run_command", {"command": "rm -rf /tmp/x"})  # 不抛异常

    def test_non_command_tools_not_checked(self):
        mgr = SafetyManager(mode="deny")
        mgr.check("write_file", {"command": "rm -rf /tmp/x"})

    def test_safe_command_allowed_in_ask(self):
        mgr = SafetyManager(mode="ask", interactive=False)
        mgr.check("run_command", {"command": "echo safe"})  # 不抛异常


if __name__ == "__main__":
    unittest.main()

