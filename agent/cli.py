"""命令行入口：单条任务模式与交互式 REPL。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from agent.batch import load_tasks, run_batch
from agent.config import Config
from agent.context import ContextManager
from agent.core import Agent, build_system_prompt
from agent.llm.client import LLMClient
from agent.llm.tokens import configure_tokenizer
from agent.llm.fake import FakeLLM
from agent.policy import LoopPolicy
from agent.safety import SafetyManager
from agent.session import SessionStore
from agent.tools import default_registry
from agent.utils.errors import AgentError
from agent.utils.logging import Logger


_RESET = "\033[0m"
_GREEN = "\033[32m"
_CYAN = "\033[36m"
_YELLOW = "\033[33m"
_RED = "\033[31m"


def _c(text: str, color: str) -> str:
    return f"{color}{text}{_RESET}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="coding-agent",
        description="一个通过 LLM 自主读写文件、执行命令的编程智能体。",
    )
    parser.add_argument("task", nargs="?", help="单条任务（一次性模式，不进入交互）")
    parser.add_argument("--model", default=None, help="模型名（默认 deepseek-chat）")
    parser.add_argument("--base-url", default=None, help="OpenAI 兼容 API 地址")
    parser.add_argument("--workspace", default=None, help="工作区目录（默认当前目录）")
    parser.add_argument("--max-steps", type=int, default=None, help="最大工具循环步数")
    parser.add_argument("--context-budget", type=int, default=None, help="上下文 token 预算")
    parser.add_argument("--approval", choices=["auto", "ask", "deny"], default=None, help="审批模式")
    parser.add_argument("--timeout", type=int, default=None, help="单条命令超时（秒）")
    parser.add_argument("--no-stream", action="store_true", help="关闭流式输出")
    parser.add_argument("--session", default=None, help="会话名（存于 .agent_sessions/）")
    parser.add_argument("--no-session", action="store_true", help="不持久化会话")
    parser.add_argument("--log-file", default=None, help="结构化日志文件路径")
    parser.add_argument("--verbose", action="store_true", help="输出调试日志")
    parser.add_argument("--mock", action="store_true", help="使用模拟 LLM，无需 API key")
    parser.add_argument("--list-tools", action="store_true", help="列出可用工具后退出")
    parser.add_argument("--tasks", default=None, help="批量任务文件（JSON 数组或 JSONL）")
    parser.add_argument("--max-workers", type=int, default=None, help="批量任务并发数（默认 3）")
    parser.add_argument("--no-tool-cache", action="store_true", help="关闭工具结果缓存")
    parser.add_argument(
        "--tokenizer", choices=["auto", "tiktoken", "heuristic"], default=None,
        help="token 计数策略（默认 auto：优先 tiktoken）",
    )
    parser.add_argument("--web", action="store_true", help="启动本地 Web UI 界面")
    parser.add_argument("--port", type=int, default=None, help="Web UI 端口（默认 8000）")
    return parser


def build_config(args) -> Config:
    config = Config.from_env()
    if args.model:
        config.model = args.model
    if args.base_url:
        config.base_url = args.base_url
    if args.workspace:
        config.workspace = Path(args.workspace)
    if args.max_steps:
        config.max_steps = args.max_steps
    if args.context_budget:
        config.context_budget = args.context_budget
    if args.approval:
        config.approval = args.approval
    if args.timeout:
        config.timeout = args.timeout
    if args.no_stream:
        config.stream = False
    if args.verbose:
        config.verbose = True
    if args.max_workers:
        config.max_workers = args.max_workers
    if args.no_tool_cache:
        config.tool_cache = False
    if args.tokenizer:
        config.tokenizer = args.tokenizer
    if args.port:
        config.web_port = args.port
    config.mock = args.mock
    if args.log_file:
        config.log_file = Path(args.log_file)
    config.validate(require_api_key=not args.list_tools)
    if not args.no_session:
        session_name = args.session or "default"
        config.session_path = config.workspace / ".agent_sessions" / f"{session_name}.jsonl"
    return config


def _print_diff(diff: str, prefix: str = "") -> None:
    lines = diff.splitlines()
    shown = lines[:300]
    for line in shown:
        if line.startswith(("+++", "---", "@@", "diff")):
            print(prefix + _c(line, _CYAN))
        elif line.startswith("+"):
            print(prefix + _c(line, _GREEN))
        elif line.startswith("-"):
            print(prefix + _c(line, _RED))
        else:
            print(prefix + line)
    if len(lines) > 300:
        print(prefix + _c("...(diff 过长已截断)", _YELLOW))


def _print_event(event: dict, prefix: str = "") -> None:
    etype = event.get("type")
    if etype == "llm":
        usage = event.get("usage") or {}
        total = usage.get("total_tokens", "")
        print(f"{prefix}{_c('[LLM]', _CYAN)} {event.get('model', '')} 耗时 {event.get('elapsed', '')}s tokens {total}")
    elif etype == "tool":
        status = "[OK]" if event.get("ok") else "[FAIL]"
        color = _GREEN if event.get("ok") else _RED
        args = event.get("arguments") or {}
        tool_name = event.get("name", "")
        summary = _compact_args(args)
        print(f"{prefix}{_c(f'{status} 工具 {tool_name}', color)} {summary} 耗时 {event.get('elapsed', '')}s")
        if not event.get("ok") and event.get("output"):
            print(f"{prefix}    {_c(event['output'], _RED)}")
        if event.get("diff"):
            print(f"{prefix}    diff:")
            _print_diff(event["diff"], prefix + "      ")
    elif etype == "context":
        parts = [f"{k}={v}" for k, v in event.items() if k != "type" and v]
        if parts:
            print(f"{prefix}{_c('[CTX] 上下文压缩', _YELLOW)} {' '.join(parts)}")
    elif etype == "parse_error":
        print(f"{prefix}{_c('[PARSE] 解析失败，已要求模型重试', _YELLOW)} {event.get('message', '')}")
    elif etype == "error":
        print(f"{prefix}{_c('[ERROR] ' + str(event.get('message', '')), _RED)}")
    elif etype == "stop":
        print(f"{prefix}{_c('[STOP] ' + str(event.get('reason', '')), _YELLOW)}")
    elif etype == "usage":
        print(
            f"{prefix}{_c('[USAGE]', _YELLOW)} 调用 {event.get('calls')} 次 "
            f"输入 {event.get('prompt_tokens')} 输出 {event.get('completion_tokens')} "
            f"缓存命中 {event.get('cache_hit_tokens')} 合计 {event.get('total_tokens')} tokens "
            f"成本 ${event.get('cost_usd')}"
        )


def _compact_args(args: dict) -> str:
    parts = []
    for key in ("command", "path", "pattern"):
        if key in args:
            parts.append(f"{key}={str(args[key])[:80]}")
    return " ".join(parts)


def _print_tools(registry) -> None:
    for spec in registry.specs():
        fn = spec["function"]
        print(f"- {_c(fn['name'], _GREEN)}: {fn['description']}")


def _repl(agent: Agent, config: Config, registry) -> int:
    print(_c("coding-agent 交互模式（> 输入任务）", _CYAN))
    print("输入任务开始；/help 查看命令；/exit 退出。")
    while True:
        try:
            line = input(_c("> ", _CYAN))
        except (EOFError, KeyboardInterrupt):
            print()
            break
        line = line.strip()
        if not line:
            continue
        if line in ("/exit", "/quit"):
            break
        if line == "/clear":
            agent.clear_history()
            print(_c("已清空上下文历史", _YELLOW))
            continue
        if line == "/help":
            print("/help 帮助  /clear 清空历史  /tools 列出工具  /exit 退出")
            continue
        if line == "/tools":
            _print_tools(registry)
            continue
        if line.startswith("/"):
            print(_c("未知命令", _YELLOW))
            continue
        final = agent.run(line)
        print(f"\n{_c('[ANSWER]', _GREEN)} {final}\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        config = build_config(args)
    except AgentError as e:
        print(_c(f"配置错误：{e}", _RED), file=sys.stderr)
        return 2

    logger = Logger("agent", verbose=config.verbose, log_file=config.log_file)
    configure_tokenizer(config.tokenizer)
    if args.web:
        from agent.webui import WebUI

        webui = WebUI(config, port=config.web_port)
        webui.start(open_browser=True)
        return 0
    registry = default_registry(
        config.workspace,
        timeout=config.timeout,
        max_output_chars=config.max_output_chars,
        cache_enabled=config.tool_cache,
    )

    if args.list_tools:
        _print_tools(registry)
        return 0

    if config.mock:
        llm = FakeLLM()
    else:
        llm = LLMClient(
            api_key=config.api_key,
            base_url=config.base_url,
            model=config.model,
            timeout=config.timeout,
            max_retries=config.max_retries,
            stream=config.stream,
        )

    safety = SafetyManager(config.approval, interactive=sys.stdin.isatty())
    policy = LoopPolicy(max_steps=config.max_steps)
    context = ContextManager(build_system_prompt(config), budget_tokens=config.context_budget)
    session = SessionStore(config.session_path) if config.session_path else None
    agent = Agent(
        config=config,
        llm=llm,
        registry=registry,
        context=context,
        safety=safety,
        policy=policy,
        session=session,
        logger=logger,
        on_event=_print_event,
    )

    try:
        if args.tasks:
            tasks = load_tasks(Path(args.tasks))
            if config.mock:
                llm_factory = lambda cfg: FakeLLM()  # noqa: E731
            else:
                def llm_factory(cfg: Config):
                    return LLMClient(
                        api_key=cfg.api_key,
                        base_url=cfg.base_url,
                        model=cfg.model,
                        timeout=cfg.timeout,
                        max_retries=cfg.max_retries,
                        stream=cfg.stream,
                    )
            results = run_batch(
                config,
                tasks,
                llm_factory,
                max_workers=config.max_workers,
                on_event=lambda name, ev: _print_event(ev, prefix=f"[{name}] "),
            )
            print(f"\n{_c('=== 批量任务结果 ===', _CYAN)}")
            all_ok = True
            for r in results:
                status = "OK  " if r.ok else "FAIL"
                color = _GREEN if r.ok else _RED
                print(
                    f"{_c(f'[{status}]', color)} {r.name} 耗时 {r.duration}s: {r.final[:160]}"
                )
                all_ok = all_ok and r.ok
            return 0 if all_ok else 1
        if args.task:
            final = agent.run(args.task)
            print(f"\n{_c('[ANSWER]', _GREEN)} {final}")
            return 0
        return _repl(agent, config, registry)
    finally:
        logger.close()


if __name__ == "__main__":
    raise SystemExit(main())
