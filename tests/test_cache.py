import tempfile
import unittest
from pathlib import Path

from agent.tools import default_registry


class TestToolCache(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_read_hits_cache(self):
        registry = default_registry(self.ws)
        (self.ws / "a.txt").write_text("hello\n", encoding="utf-8")
        r1 = registry.execute("read_file", {"path": "a.txt"})
        r2 = registry.execute("read_file", {"path": "a.txt"})
        self.assertTrue(r1.ok)
        self.assertTrue(r2.ok)
        self.assertIn("缓存命中", r2.output)

    def test_write_invalidates_cache(self):
        registry = default_registry(self.ws)
        (self.ws / "a.txt").write_text("v1\n", encoding="utf-8")
        registry.execute("read_file", {"path": "a.txt"})
        registry.execute("write_file", {"path": "a.txt", "content": "v2\n"})
        r = registry.execute("read_file", {"path": "a.txt"})
        self.assertNotIn("缓存命中", r.output)
        self.assertIn("v2", r.output)

    def test_cache_disabled(self):
        registry = default_registry(self.ws, cache_enabled=False)
        (self.ws / "a.txt").write_text("hello\n", encoding="utf-8")
        registry.execute("read_file", {"path": "a.txt"})
        r = registry.execute("read_file", {"path": "a.txt"})
        self.assertNotIn("缓存命中", r.output)

    def test_command_never_cached(self):
        registry = default_registry(self.ws)
        registry.execute("run_command", {"command": "echo hi"})
        r = registry.execute("run_command", {"command": "echo hi"})
        self.assertNotIn("缓存命中", r.output)


if __name__ == "__main__":
    unittest.main()

