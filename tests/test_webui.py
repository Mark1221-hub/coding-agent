import json
import re
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from agent.config import Config
from agent.webui import WebUI


class TestWebUI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)
        self.config = Config(workspace=self.ws, mock=True, approval="auto")
        self.config.session_path = self.ws / ".agent_sessions" / "default.jsonl"
        self.config.validate()
        self.webui = WebUI(
            self.config,
            port=0,
            history_file=self.ws / "workspaces.json",
        )
        self.server = self.webui.create_server()
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def test_index_and_health(self):
        with urllib.request.urlopen(f"{self.base}/") as resp:
            body = resp.read().decode("utf-8")
            self.assertIn("coding-agent", body)
            self.assertIn("text/html", resp.headers["Content-Type"])
            self.assertIn("/assets/", body)
        with urllib.request.urlopen(f"{self.base}/api/health") as resp:
            self.assertEqual(json.loads(resp.read()), {"ok": True})

    def test_static_assets(self):
        with urllib.request.urlopen(f"{self.base}/") as resp:
            html = resp.read().decode("utf-8")
        asset = re.search(r'src="(/assets/[^"]+\.js)"', html)
        self.assertIsNotNone(asset, "index.html 未引用构建产物")
        with urllib.request.urlopen(f"{self.base}{asset.group(1)}") as resp:
            self.assertIn("javascript", resp.headers["Content-Type"])
            self.assertGreater(len(resp.read()), 100_000)
        # 用原始 socket 发送未规范化的路径，验证越界防护
        sock = socket.create_connection(("127.0.0.1", self.port))
        sock.sendall(b"GET /../secret HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
        raw = b""
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            raw += chunk
        sock.close()
        self.assertIn(b"403", raw.split(b"\r\n", 1)[0])

    def test_projects_api(self):
        with urllib.request.urlopen(f"{self.base}/api/projects") as resp:
            projects = json.loads(resp.read())
        self.assertEqual(len(projects), 1)
        self.assertEqual(projects[0]["id"], "default")
        self.assertTrue(projects[0]["worktree"])

    def test_session_create_and_rename(self):
        payload = json.dumps({"id": "alpha", "title": "测试会话"}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base}/api/session", data=payload,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(json.loads(resp.read())["name"], "alpha")
        with urllib.request.urlopen(f"{self.base}/api/sessions") as resp:
            sessions = {s["name"]: s for s in json.loads(resp.read())}
        self.assertEqual(sessions["alpha"]["title"], "测试会话")

        req = urllib.request.Request(
            f"{self.base}/api/session", data=json.dumps({"id": "alpha", "title": "改名后"}).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="PATCH",
        )
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(json.loads(resp.read()), {"ok": True})
        with urllib.request.urlopen(f"{self.base}/api/sessions") as resp:
            sessions = {s["name"]: s for s in json.loads(resp.read())}
        self.assertEqual(sessions["alpha"]["title"], "改名后")

    def test_fs_api(self):
        (self.ws / "hello.txt").write_bytes("你好\n".encode("utf-8"))
        with urllib.request.urlopen(f"{self.base}/api/fs/list?path=/") as resp:
            items = json.loads(resp.read())
        names = {i["name"]: i for i in items}
        self.assertIn("hello.txt", names)
        self.assertEqual(names["hello.txt"]["type"], "file")
        with urllib.request.urlopen(
            f"{self.base}/api/fs/read?path={urllib.parse.quote('hello.txt')}"
        ) as resp:
            self.assertEqual(json.loads(resp.read())["content"], "你好\n")
        try:
            with urllib.request.urlopen(f"{self.base}/api/fs/list?path=..%2F..") as resp:
                resp.read()
            self.fail("越界路径应返回 400")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 400)

    def test_stream_broadcast(self):
        sock = socket.create_connection(("127.0.0.1", self.port))
        sock.settimeout(15)
        sock.sendall(b"GET /api/stream HTTP/1.1\r\nHost: x\r\n\r\n")
        sock.recv(4096)  # 响应头
        payload = json.dumps({"task": "写一句话", "session": "alpha"}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base}/api/chat", data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req) as resp:
            resp.read()
        data = b""
        deadline = time.time() + 10
        while b'"type": "user"' not in data and time.time() < deadline:
            try:
                chunk = sock.recv(4096)
            except socket.timeout:
                break
            if not chunk:
                break
            data += chunk
        sock.close()
        self.assertIn(b'"type": "user"', data)
        self.assertIn(b'"session": "alpha"', data)

    def test_workspace_switch_and_history(self):
        # 初始工作区
        with urllib.request.urlopen(f"{self.base}/api/workspaces") as resp:
            data = json.loads(resp.read())
        self.assertEqual(data["current"], str(self.ws))

        # 打开新工作区
        other = self.ws / "other-project"
        other.mkdir()
        payload = json.dumps({"path": str(other)}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base}/api/workspace", data=payload,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            self.assertTrue(json.loads(resp.read())["ok"])

        with urllib.request.urlopen(f"{self.base}/api/workspaces") as resp:
            data = json.loads(resp.read())
        self.assertEqual(data["current"], str(other.resolve()))
        self.assertTrue(any(w["path"] == str(other.resolve()) for w in data["history"]))

        # 新工作区的会话落在自己的 .agent_sessions 下
        with urllib.request.urlopen(f"{self.base}/api/config") as resp:
            self.assertEqual(json.loads(resp.read())["workspace"], str(other.resolve()))
        payload = json.dumps({"id": "ws-session", "title": "新工作区会话"}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base}/api/session", data=payload,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            resp.read()
        self.assertTrue((other.resolve() / ".agent_sessions" / "ws-session.jsonl").exists())

        # 移除历史
        payload = json.dumps({"path": str(other.resolve())}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base}/api/workspace/remove", data=payload,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            self.assertTrue(json.loads(resp.read())["ok"])
        with urllib.request.urlopen(f"{self.base}/api/workspaces") as resp:
            data = json.loads(resp.read())
        self.assertFalse(any(w["path"] == str(other.resolve()) for w in data["history"]))

    def test_workspace_open_invalid_path(self):
        payload = json.dumps({"path": str(self.ws / "nope")}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base}/api/workspace", data=payload,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            with urllib.request.urlopen(req) as resp:
                resp.read()
            self.fail("不存在的目录应返回 400")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 400)

    def test_fs_browse(self):
        (self.ws / "hello.txt").write_bytes(b"hi")
        with urllib.request.urlopen(f"{self.base}/api/fs/browse?path={urllib.parse.quote(str(self.ws))}") as resp:
            data = json.loads(resp.read())
        self.assertEqual(data["path"], str(self.ws.resolve()))
        names = {i["name"] for i in data["items"]}
        self.assertIn("hello.txt", names)

    def test_fs_quick(self):
        with urllib.request.urlopen(f"{self.base}/api/fs/quick") as resp:
            data = json.loads(resp.read())
        self.assertTrue(data["home"])
        self.assertIsInstance(data["drives"], list)
        self.assertGreater(len(data["drives"]), 0)

    def test_config_api(self):
        with urllib.request.urlopen(f"{self.base}/api/config") as resp:
            cfg = json.loads(resp.read())
        self.assertEqual(cfg["model"], "deepseek-chat")
        self.assertEqual(cfg["approval"], "auto")
        self.assertTrue(cfg["workspace"])

    def test_sessions_lifecycle(self):
        payload = json.dumps({"task": "写一句话", "session": "alpha"}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base}/api/chat", data=payload, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req) as resp:
            run_id = json.loads(resp.read())["run_id"]
        with urllib.request.urlopen(f"{self.base}/api/events/{run_id}") as resp:
            resp.read()

        with urllib.request.urlopen(f"{self.base}/api/sessions") as resp:
            sessions = json.loads(resp.read())
        names = {s["name"] for s in sessions}
        self.assertIn("alpha", names)

        with urllib.request.urlopen(f"{self.base}/api/session/alpha") as resp:
            entries = json.loads(resp.read())
        self.assertTrue(any(e.get("type") == "event" for e in entries))

        # 删除会话
        del_req = urllib.request.Request(
            f"{self.base}/api/session/delete",
            data=json.dumps({"name": "alpha"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(del_req) as resp:
            self.assertEqual(json.loads(resp.read()), {"ok": True})
        try:
            with urllib.request.urlopen(f"{self.base}/api/session/alpha") as resp:
                resp.read()
            self.fail("删除后应返回 404")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 404)

    def test_tools_api(self):
        with urllib.request.urlopen(f"{self.base}/api/tools") as resp:
            tools = json.loads(resp.read())
        names = {t["name"] for t in tools}
        self.assertIn("run_command", names)
        self.assertIn("edit_file", names)

    def test_chat_sse_flow(self):
        payload = json.dumps({"task": "列出当前目录", "session": "default"}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base}/api/chat", data=payload, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req) as resp:
            body = json.loads(resp.read())
        run_id = body["run_id"]
        self.assertTrue(run_id)
        with urllib.request.urlopen(f"{self.base}/api/events/{run_id}") as resp:
            content = resp.read().decode("utf-8")
        events = [
            json.loads(line[5:])
            for line in content.splitlines()
            if line.startswith("data: ")
        ]
        types = {e["type"] for e in events}
        self.assertIn("done", types)
        self.assertIn("final", types)
        self.assertTrue(any(e["type"] == "tool" for e in events))


if __name__ == "__main__":
    unittest.main()
