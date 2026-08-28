"""批量任务并行：多个独立任务、独立子目录、独立会话，线程池限制并发。"""

from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from agent.config import Config
from agent.context import ContextManager
from agent.core import Agent, build_system_prompt
from agent.policy import LoopPolicy
from agent.safety import SafetyManager
from agent.session import SessionStore
from agent.tools import default_registry
from agent.utils.errors import AgentError


@dataclass
class BatchTask:
    name: str
    task: str
    subdir: str = "."


@dataclass
class BatchResult:
    name: str
    ok: bool
    final: str
    duration: float
    events: list[dict] = field(default_factory=list)


def load_tasks(path: Path) -> list[BatchTask]:
    """读取任务文件：支持 JSON 数组或 JSONL（每行一个任务对象）。"""
    if not path.exists():
        raise AgentError(f"任务文件不存在: {path}")
    text = path.read_text(encoding="utf-8")
    raw_items: list
    if text.lstrip().startswith("["):
        try:
            raw_items = json.loads(text)
        except json.JSONDecodeError as e:
            raise AgentError(f"任务文件 JSON 解析失败: {e}")
    else:
        raw_items = []
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                raw_items.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise AgentError(f"任务文件 JSONL 解析失败（第 {len(raw_items) + 1} 行）: {e}")
    if not isinstance(raw_items, list) or not raw_items:
        raise AgentError("任务文件为空或格式不正确（应为 JSON 数组或 JSONL）")

    tasks: list[BatchTask] = []
    for i, item in enumerate(raw_items, 1):
        if not isinstance(item, dict) or not item.get("task"):
            raise AgentError(f"第 {i} 个任务缺少 task 字段")
        tasks.append(
            BatchTask(
                name=str(item.get("name") or f"task-{i}"),
                task=str(item["task"]),
                subdir=str(item.get("subdir", ".")),
            )
        )
    seen: set[str] = set()
    for t in tasks:
        if t.name in seen:
            raise AgentError(f"任务名重复: {t.name}")
        seen.add(t.name)
    return tasks


def run_batch(
    config: Config,
    tasks: list[BatchTask],
    llm_factory: Callable[[Config], object],
    max_workers: int = 3,
    on_event: Callable[[str, dict], None] | None = None,
) -> list[BatchResult]:
    """并行执行任务。每个任务使用独立子目录、独立会话与独立 Agent 实例。"""
    results: list[BatchResult] = []
    lock = threading.Lock()

    def worker(task: BatchTask) -> BatchResult:
        t0 = time.time()
        events: list[dict] = []

        def emit(event: dict) -> None:
            events.append(event)
            if on_event:
                on_event(task.name, event)

        try:
            sub_workspace = _resolve_subdir(config.workspace, task.subdir)
            sub_workspace.mkdir(parents=True, exist_ok=True)
            task_config = _task_config(config, sub_workspace, task.name)
            registry = default_registry(
                sub_workspace,
                timeout=task_config.timeout,
                max_output_chars=task_config.max_output_chars,
                cache_enabled=task_config.tool_cache,
            )
            context = ContextManager(
                build_system_prompt(task_config), budget_tokens=task_config.context_budget
            )
            safety = SafetyManager(task_config.approval, interactive=False)
            policy = LoopPolicy(max_steps=task_config.max_steps)
            session = SessionStore(task_config.session_path) if task_config.session_path else None
            llm = llm_factory(task_config)
            agent = Agent(
                config=task_config,
                llm=llm,
                registry=registry,
                context=context,
                safety=safety,
                policy=policy,
                session=session,
                on_event=emit,
            )
            final = agent.run(task.task)
            ok = True
        except Exception as e:  # 单任务失败不影响其它任务
            final = f"任务异常：{type(e).__name__}: {e}"
            ok = False
        return BatchResult(
            name=task.name, ok=ok, final=final,
            duration=round(time.time() - t0, 3), events=events,
        )

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(worker, t) for t in tasks]
        for future in as_completed(futures):
            with lock:
                results.append(future.result())
    results.sort(key=lambda r: r.name)
    return results


def _resolve_subdir(workspace: Path, subdir: str) -> Path:
    """把子目录解析到工作区内，越界报错。"""
    p = Path(subdir)
    if not p.is_absolute():
        p = workspace / p
    p = p.resolve()
    base = workspace.resolve()
    try:
        p.relative_to(base)
    except ValueError:
        raise AgentError(f"任务子目录越界（仅允许工作区内）: {subdir}")
    return p


def _task_config(config: Config, workspace: Path, name: str) -> Config:
    session_path = None
    if config.session_path is not None:
        session_path = config.workspace / ".agent_sessions" / f"{name}.jsonl"
    task_config = Config(
        api_key=config.api_key,
        base_url=config.base_url,
        model=config.model,
        max_steps=config.max_steps,
        context_budget=config.context_budget,
        approval=config.approval,
        timeout=config.timeout,
        max_retries=config.max_retries,
        stream=config.stream,
        max_output_chars=config.max_output_chars,
        verbose=config.verbose,
        workspace=workspace,
        session_path=session_path,
        log_file=config.log_file,
        mock=config.mock,
        tokenizer=config.tokenizer,
        tool_cache=config.tool_cache,
        max_workers=config.max_workers,
        price_input=config.price_input,
        price_output=config.price_output,
        price_cache_hit=config.price_cache_hit,
    )
    task_config.validate(require_api_key=False)
    return task_config
