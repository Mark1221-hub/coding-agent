"""本地 Web UI：零第三方依赖，SSE 实时推送 Agent 事件，核心逻辑复用 Agent。"""

from __future__ import annotations

import json
import os
import queue
import re
import string
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlparse

from agent.config import Config
from agent.context import ContextManager
from agent.core import Agent, build_system_prompt
from agent.llm.client import LLMClient
from agent.llm.fake import FakeLLM
from agent.policy import LoopPolicy
from agent.safety import SafetyManager
from agent.session import SessionStore
from agent.tools import default_registry
from agent.utils.errors import AgentError


UI_DIR = Path(__file__).parent / "ui"
DIST_DIR = Path(__file__).resolve().parent.parent / "web" / "dist"


def _resolve_ws(base: Path, rel: str) -> Path:
    """把前端传来的工作区相对路径（posix 分隔符）解析到工作区内。"""
    rel = (rel or "").strip()
    if rel in ("", "/", "."):
        return base.resolve()
    p = (base / rel.lstrip("/").replace("/", os.sep)).resolve()
    try:
        p.relative_to(base.resolve())
    except ValueError:
        raise ValueError("路径越界（仅允许工作区内）")
    return p

_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".json": "application/json; charset=utf-8",
}


class RunState:
    def __init__(self, session: str):
        self.session = session
        self.events: queue.Queue = queue.Queue(maxsize=500)
        self.done = threading.Event()
        self.stop_event = threading.Event()
        self.final = ""


class WebUI:
    def __init__(
        self,
        config: Config,
        host: str = "127.0.0.1",
        port: int = 8000,
        llm_factory: Callable[[Config], object] | None = None,
        history_file: Path | None = None,
    ):
        self.config = config
        self.host = host
        self.port = port
        self.llm_factory = llm_factory
        self.workspace = config.workspace
        self.history_file = history_file or (Path.home() / ".coding-agent" / "workspaces.json")
        self.runs: dict[str, RunState] = {}
        self.active_sessions: dict[str, str] = {}
        self.subscribers: dict[str, queue.Queue] = {}
        self.lock = threading.Lock()

    # ---------- 工作区历史 ----------

    def _load_history(self) -> dict:
        try:
            return json.loads(self.history_file.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_history(self, data: dict) -> None:
        try:
            self.history_file.parent.mkdir(parents=True, exist_ok=True)
            self.history_file.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception:
            pass

    def _add_history(self, path: Path) -> None:
        data = self._load_history()
        data[str(path)] = {"lastOpened": time.time()}
        self._save_history(data)

    def _remove_history(self, path: Path) -> None:
        data = self._load_history()
        data.pop(str(path), None)
        self._save_history(data)

    def _history_items(self) -> list[dict]:
        items = []
        for path_str, meta in self._load_history().items():
            p = Path(path_str)
            if not p.is_dir():
                continue
            items.append(
                {
                    "path": path_str,
                    "name": p.name or path_str,
                    "lastOpened": meta.get("lastOpened", 0) if isinstance(meta, dict) else 0,
                }
            )
        items.sort(key=lambda x: x["lastOpened"], reverse=True)
        return items

    def create_server(self) -> ThreadingHTTPServer:
        handler = type("WebHandler", (_Handler,), {"webui": self})
        return ThreadingHTTPServer((self.host, self.port), handler)

    def start(self, open_browser: bool = True) -> None:
        server = self.create_server()
        url = f"http://{self.host}:{server.server_port}/"
        print(f"coding-agent Web UI: {url}（Ctrl+C 退出）")
        if open_browser:
            threading.Timer(0.5, lambda: webbrowser.open(url)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\n已退出 Web UI")
        finally:
            server.server_close()

    # ---------- 内部逻辑 ----------

    def _start_run(self, task: str, session: str) -> str:
        with self.lock:
            if session in self.active_sessions:
                raise AgentError(f"会话 {session!r} 正在运行中，请先停止或等待完成")
            run_id = uuid.uuid4().hex
            run = RunState(session)
            self.runs[run_id] = run
            self.active_sessions[session] = run_id
        thread = threading.Thread(target=self._run_agent, args=(run, task, session, run_id), daemon=True)
        thread.start()
        return run_id

    def _run_agent(self, run: RunState, task: str, session: str, run_id: str) -> None:
        def push(event: dict) -> None:
            try:
                run.events.put_nowait(event)
            except queue.Full:
                pass  # 客户端已断开或消费过慢，丢弃事件，不阻塞 agent
            self._broadcast({"session": session, **event})

        try:
            cfg = self._session_config(session)
            registry = default_registry(
                cfg.workspace,
                timeout=cfg.timeout,
                max_output_chars=cfg.max_output_chars,
                cache_enabled=cfg.tool_cache,
            )
            context = ContextManager(build_system_prompt(cfg), budget_tokens=cfg.context_budget)
            safety = SafetyManager(cfg.approval, interactive=False)
            policy = LoopPolicy(max_steps=cfg.max_steps)
            store = SessionStore(cfg.session_path) if cfg.session_path else None
            llm = (self.llm_factory or self._default_factory())(cfg)
            agent = Agent(
                config=cfg,
                llm=llm,
                registry=registry,
                context=context,
                safety=safety,
                policy=policy,
                session=store,
                on_event=push,
                stop_event=run.stop_event,
            )
            run.final = agent.run(task)
        except Exception as e:
            run.final = f"服务器异常：{type(e).__name__}: {e}"
            push({"type": "error", "message": run.final})
        finally:
            push({"type": "done", "final": run.final})
            run.done.set()
            with self.lock:
                if self.active_sessions.get(session) == run_id:
                    self.active_sessions.pop(session, None)

    def _broadcast(self, event: dict) -> None:
        """把原始事件广播给所有 /api/stream 订阅者。"""
        payload = json.dumps(event, ensure_ascii=False).encode("utf-8")
        with self.lock:
            subscribers = list(self.subscribers.values())
        for q in subscribers:
            try:
                q.put_nowait(payload)
            except queue.Full:
                pass

    # ---------- 会话元数据（标题等） ----------

    def _index_file(self) -> Path:
        return self.workspace / ".agent_sessions" / "sessions.json"

    def _sessions_index(self) -> dict:
        p = self._index_file()
        if not p.exists():
            return {}
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_sessions_index(self, index: dict) -> None:
        self._index_file().write_text(
            json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def _session_title(self, name: str) -> str:
        return str(self._sessions_index().get(name, name))

    def _ensure_session(self, name: str) -> None:
        p = self.workspace / ".agent_sessions" / f"{name}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            p.write_text("", encoding="utf-8")

    def _default_factory(self) -> Callable[[Config], object]:
        if self.config.mock:
            return lambda cfg: FakeLLM()

        def factory(cfg: Config):
            return LLMClient(
                api_key=cfg.api_key,
                base_url=cfg.base_url,
                model=cfg.model,
                timeout=cfg.timeout,
                max_retries=cfg.max_retries,
                stream=cfg.stream,
            )

        return factory

    def _session_config(self, session: str) -> Config:
        cfg = Config(
            api_key=self.config.api_key,
            base_url=self.config.base_url,
            model=self.config.model,
            max_steps=self.config.max_steps,
            context_budget=self.config.context_budget,
            approval=self.config.approval,
            timeout=self.config.timeout,
            max_retries=self.config.max_retries,
            stream=self.config.stream,
            max_output_chars=self.config.max_output_chars,
            verbose=self.config.verbose,
            workspace=self.workspace,
            session_path=None,
            log_file=self.config.log_file,
            mock=self.config.mock,
            tokenizer=self.config.tokenizer,
            tool_cache=self.config.tool_cache,
            max_workers=self.config.max_workers,
            price_input=self.config.price_input,
            price_output=self.config.price_output,
            price_cache_hit=self.config.price_cache_hit,
            web_port=self.config.web_port,
        )
        if self.config.session_path is not None:
            cfg.session_path = self.workspace / ".agent_sessions" / f"{session}.jsonl"
        cfg.validate(require_api_key=False)
        return cfg


class _Handler(BaseHTTPRequestHandler):
    webui: WebUI = None  # type: ignore[assignment]

    def log_message(self, fmt, *args):
        pass  # 安静模式，事件由前端展示

    # ---------- GET ----------

    def do_GET(self):
        path = self.path.split("?")[0]
        try:
            if path.startswith("/api/"):
                self._api_get(path)
            else:
                self._serve_static(path)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _api_get(self, path: str):
        try:
            if path == "/api/health":
                self._json({"ok": True})
            elif path == "/api/tools":
                self._json(self._tools())
            elif path.startswith("/api/events/"):
                run_id = path.rsplit("/", 1)[-1]
                self._sse(run_id)
            elif path == "/api/sessions":
                self._api_sessions()
            elif path.startswith("/api/session/"):
                self._api_session_messages(path.rsplit("/", 1)[-1])
            elif path == "/api/config":
                self._api_config()
            elif path == "/api/projects":
                self._api_projects()
            elif path == "/api/stream":
                self._stream()
            elif path == "/api/fs/list":
                self._api_fs_list()
            elif path == "/api/fs/read":
                self._api_fs_read()
            elif path == "/api/fs/browse":
                self._api_fs_browse()
            elif path == "/api/fs/quick":
                self._api_fs_quick()
            elif path == "/api/workspaces":
                self._api_workspaces()
            else:
                self._json({"error": "not found"}, status=404)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _tools(self):
        registry = default_registry(
            self.webui.workspace,
            timeout=self.webui.config.timeout,
            max_output_chars=self.webui.config.max_output_chars,
            cache_enabled=self.webui.config.tool_cache,
        )
        return [s["function"] for s in registry.specs()]

    def _serve_static(self, path: str):
        root = DIST_DIR if DIST_DIR.is_dir() else UI_DIR
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (root / rel).resolve()
        try:
            target.relative_to(root.resolve())
        except ValueError:
            self._json({"error": "forbidden"}, status=403)
            return
        if not target.is_file():
            self._json({"error": "not found"}, status=404)
            return
        body = target.read_bytes()
        ctype = _CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _api_sessions(self):
        sessions_dir = self.webui.workspace / ".agent_sessions"
        items = []
        if sessions_dir.exists():
            for f in sorted(sessions_dir.glob("*.jsonl")):
                try:
                    with f.open("r", encoding="utf-8") as fh:
                        count = sum(1 for _ in fh)
                except OSError:
                    count = 0
                items.append(
                    {
                        "name": f.stem,
                        "title": self.webui._session_title(f.stem),
                        "updated": f.stat().st_mtime,
                        "entries": count,
                    }
                )
        self._json(items)

    def _api_projects(self):
        now = time.time()
        self._json(
            [
                {
                    "id": "default",
                    "worktree": str(self.webui.workspace),
                    "vcs": "git",
                    "time": {"created": now, "initialized": now},
                }
            ]
        )

    def _stream(self):
        q: queue.Queue = queue.Queue(maxsize=200)
        sub_id = uuid.uuid4().hex
        with self.webui.lock:
            self.webui.subscribers[sub_id] = q
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        try:
            while True:
                try:
                    payload = q.get(timeout=1.0)
                except queue.Empty:
                    self._write_sse(b": ping\n\n")
                    continue
                self._write_sse(b"data: " + payload + b"\n\n")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        finally:
            with self.webui.lock:
                self.webui.subscribers.pop(sub_id, None)
            self.close_connection = True

    def _api_fs_list(self):
        query = parse_qs(urlparse(self.path).query)
        rel = (query.get("path") or ["/"])[0]
        try:
            target = _resolve_ws(self.webui.workspace, rel)
        except ValueError as e:
            self._json({"error": str(e)}, status=400)
            return
        if not target.is_dir():
            self._json({"error": "不是目录"}, status=400)
            return
        skip = {".git", ".agent_sessions", "__pycache__", "node_modules", ".codex", ".agents", "dist", ".vscode"}
        items = []
        for child in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if child.name in skip:
                continue
            rel_child = str(child.relative_to(self.webui.workspace)).replace(os.sep, "/")
            items.append(
                {
                    "name": child.name,
                    "type": "directory" if child.is_dir() else "file",
                    "path": rel_child,
                    "absolute": str(child),
                }
            )
        self._json(items)

    def _api_fs_read(self):
        query = parse_qs(urlparse(self.path).query)
        rel = (query.get("path") or [""])[0]
        try:
            target = _resolve_ws(self.webui.workspace, rel)
        except ValueError as e:
            self._json({"error": str(e)}, status=400)
            return
        if not target.is_file():
            self._json({"error": "不是文件"}, status=400)
            return
        data = target.read_bytes()
        if b"\x00" in data[:4096]:
            content = "[二进制文件，不预览]"
        else:
            content = data.decode("utf-8", errors="replace")
        self._json({"content": content})

    def _api_session_messages(self, name: str):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            self._json({"error": "非法会话名"}, status=400)
            return
        session_file = self.webui.workspace / ".agent_sessions" / f"{name}.jsonl"
        if not session_file.exists():
            self._json({"error": "会话不存在"}, status=404)
            return
        entries = []
        for line in session_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        self._json(entries)

    def _api_config(self):
        cfg = self.webui.config
        self._json(
            {
                "model": cfg.model,
                "base_url": cfg.base_url,
                "approval": cfg.approval,
                "workspace": str(self.webui.workspace),
                "tokenizer": cfg.tokenizer,
                "max_steps": cfg.max_steps,
                "mock": cfg.mock,
            }
        )

    def _api_workspaces(self):
        self._json(
            {
                "current": str(self.webui.workspace),
                "history": self.webui._history_items(),
            }
        )

    def _api_workspace_open(self):
        body = self._read_json()
        raw = str(body.get("path") or "").strip()
        if not raw:
            self._json({"error": "路径不能为空"}, status=400)
            return
        target = Path(raw).expanduser().resolve()
        if not target.is_dir():
            self._json({"error": f"目录不存在: {target}"}, status=400)
            return
        with self.webui.lock:
            if self.webui.active_sessions:
                self._json(
                    {"error": "有运行中的任务，请先停止或等待完成后再切换工作区"},
                    status=409,
                )
                return
        self.webui.workspace = target
        self.webui._add_history(target)
        self._json({"ok": True, "path": str(target), "name": target.name or str(target)})

    def _api_workspace_remove(self):
        body = self._read_json()
        raw = str(body.get("path") or "").strip()
        if not raw:
            self._json({"error": "路径不能为空"}, status=400)
            return
        self.webui._remove_history(Path(raw))
        self._json({"ok": True})

    def _api_fs_browse(self):
        query = parse_qs(urlparse(self.path).query)
        raw = (query.get("path") or [""])[0].strip()
        base = Path(raw).expanduser() if raw else Path.home()
        if not base.is_dir():
            self._json({"error": f"目录不存在: {base}"}, status=400)
            return
        try:
            children = sorted(base.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except OSError as e:
            self._json({"error": str(e)}, status=400)
            return
        items = []
        for child in children:
            items.append(
                {
                    "name": child.name,
                    "type": "directory" if child.is_dir() else "file",
                    "path": str(child),
                }
            )
        self._json(
            {
                "path": str(base),
                "parent": str(base.parent) if base.parent != base else None,
                "items": items,
            }
        )

    def _api_fs_quick(self):
        home = Path.home()

        def _known(name: str):
            p = home / name
            return str(p) if p.is_dir() else None

        drives: list[str] = []
        if os.name == "nt":
            for letter in string.ascii_uppercase:
                if os.path.exists(f"{letter}:\\"):
                    drives.append(f"{letter}:\\")
        else:
            drives = ["/"]
        self._json(
            {
                "home": str(home),
                "desktop": _known("Desktop") or _known("桌面"),
                "documents": _known("Documents") or _known("文档"),
                "downloads": _known("Downloads") or _known("下载"),
                "drives": drives,
            }
        )

    def _sse(self, run_id: str):
        run = self.webui.runs.get(run_id)
        if run is None:
            self._json({"error": "run not found"}, status=404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        while not run.done.is_set() or not run.events.empty():
            try:
                event = run.events.get(timeout=1.0)
            except queue.Empty:
                self._write_sse(b": ping\n\n")
                continue
            self._write_sse(b"data: " + json.dumps(event, ensure_ascii=False).encode("utf-8") + b"\n\n")
            if event.get("type") == "done":
                break
        self.close_connection = True  # 流结束后显式关闭连接，浏览器 EOF 判定完成

    def _write_sse(self, data: bytes):
        self.wfile.write(data)
        self.wfile.flush()

    # ---------- POST ----------

    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            if path == "/api/chat":
                self._api_chat()
            elif path.startswith("/api/stop/"):
                self._api_stop(path.rsplit("/", 1)[-1])
            elif path == "/api/session/delete":
                self._api_session_delete()
            elif path == "/api/session":
                self._api_session_create()
            elif path == "/api/workspace":
                self._api_workspace_open()
            elif path == "/api/workspace/remove":
                self._api_workspace_remove()
            else:
                self._json({"error": "not found"}, status=404)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def do_PATCH(self):
        path = self.path.split("?")[0]
        try:
            if path == "/api/session":
                self._api_session_rename()
            else:
                self._json({"error": "not found"}, status=404)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        if length <= 0:
            return {}
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return {}

    def _api_chat(self):
        body = self._read_json()
        task = str(body.get("task", "")).strip()
        session = str(body.get("session", "default")).strip() or "default"
        if not task:
            self._json({"error": "task 不能为空"}, status=400)
            return
        try:
            run_id = self.webui._start_run(task, session)
        except AgentError as e:
            self._json({"error": str(e)}, status=409)
            return
        self._json({"run_id": run_id, "session": session})

    def _api_stop(self, run_id: str):
        run = self.webui.runs.get(run_id)
        if run is None:
            self._json({"error": "run not found"}, status=404)
            return
        run.stop_event.set()
        self._json({"ok": True})

    def _api_session_delete(self):
        body = self._read_json()
        name = str(body.get("name", ""))
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            self._json({"error": "非法会话名"}, status=400)
            return
        session_file = self.webui.workspace / ".agent_sessions" / f"{name}.jsonl"
        if session_file.exists():
            session_file.unlink()
        self._json({"ok": True})

    def _api_session_create(self):
        body = self._read_json()
        name = str(body.get("id") or "").strip()
        title = str(body.get("title") or "").strip() or name
        if name and not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            self._json({"error": "非法会话名"}, status=400)
            return
        if not name:
            name = "session-" + uuid.uuid4().hex[:8]
        self.webui._ensure_session(name)
        index = self.webui._sessions_index()
        index[name] = title
        self.webui._save_sessions_index(index)
        self._json({"name": name, "title": title, "updated": time.time(), "entries": 0})

    def _api_session_rename(self):
        body = self._read_json()
        name = str(body.get("id") or "").strip()
        title = str(body.get("title") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name) or not title:
            self._json({"error": "参数不合法"}, status=400)
            return
        index = self.webui._sessions_index()
        index[name] = title
        self.webui._save_sessions_index(index)
        self._json({"ok": True})

    def _json(self, data: dict | list, status: int = 200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
