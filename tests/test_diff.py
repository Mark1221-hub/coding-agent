import tempfile
import unittest
from pathlib import Path

from agent.tools.files import EditFileTool, WriteFileTool


class TestDiff(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_edit_produces_diff(self):
        (self.ws / "a.txt").write_text("aaa\nbbb\nccc\n", encoding="utf-8")
        result = EditFileTool(self.ws).execute(
            {"path": "a.txt", "old_string": "bbb", "new_string": "BBB"}
        )
        self.assertTrue(result.ok)
        self.assertIn("---", result.diff)
        self.assertIn("+++", result.diff)
        self.assertIn("-bbb", result.diff)
        self.assertIn("+BBB", result.diff)

    def test_write_new_file_produces_diff(self):
        result = WriteFileTool(self.ws).execute(
            {"path": "new.txt", "content": "line1\nline2\n"}
        )
        self.assertTrue(result.ok)
        self.assertIn("+line1", result.diff)
        self.assertIn("+line2", result.diff)

    def test_identical_write_has_empty_diff(self):
        path = self.ws / "a.txt"
        path.write_text("same\n", encoding="utf-8")
        result = WriteFileTool(self.ws).execute({"path": "a.txt", "content": "same\n"})
        self.assertTrue(result.ok)
        self.assertEqual(result.diff, "")


if __name__ == "__main__":
    unittest.main()

