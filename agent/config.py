"""配置与凭据加载：环境变量 + .env（.env 不入库）。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from agent.utils.errors import ConfigError


DEFAULTS = {
    "AGENT_BASE_URL": "https://api.deepseek.com",
    "AGENT_MODEL": "deepseek-chat",
    "AGENT_MAX_STEPS": "30",
    "AGENT_CONTEXT_BUDGET": "56000",
    "AGENT_APPROVAL": "ask",
    "AGENT_TIMEOUT": "120",
    "AGENT_MAX_RETRIES": "3",
    "AGENT_STREAM": "1",
    "AGENT_MAX_OUTPUT_CHARS": "20000",
    "AGENT_VERBOSE": "0",
    "AGENT_TOKENIZER": "auto",
    "AGENT_TOOL_CACHE": "1",
    "AGENT_MAX_WORKERS": "3",
    "AGENT_PRICE_INPUT": "0.27",
    "AGENT_PRICE_OUTPUT": "1.10",
    "AGENT_PRICE_CACHE_HIT": "0.07",
    "AGENT_WEB_PORT": "8000",
}


def load_dotenv(path: Path | None) -> None:
    """极简 .env 解析：KEY=VALUE，支持 # 注释与引号，不覆盖已有环境变量。"""
    if not path or not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


@dataclass
class Config:
    api_key: str = ""
    base_url: str = DEFAULTS["AGENT_BASE_URL"]
    model: str = DEFAULTS["AGENT_MODEL"]
    max_steps: int = 30
    context_budget: int = 56000
    approval: str = "ask"
    timeout: int = 120
    max_retries: int = 3
    stream: bool = True
    max_output_chars: int = 20000
    verbose: bool = False
    workspace: Path = field(default_factory=Path.cwd)
    session_path: Path | None = None
    log_file: Path | None = None
    mock: bool = False
    tokenizer: str = "auto"
    tool_cache: bool = True
    max_workers: int = 3
    price_input: float = 0.27
    price_output: float = 1.10
    price_cache_hit: float = 0.07
    web_port: int = 8000

    @classmethod
    def from_env(cls, env: dict | None = None, dotenv_path: Path | None = None) -> "Config":
        if dotenv_path is None:
            dotenv_path = Path.cwd() / ".env"
        load_dotenv(dotenv_path)
        env = os.environ if env is None else env

        def _get(name: str) -> str:
            return env.get(name, DEFAULTS[name])

        api_key = env.get("AGENT_API_KEY") or env.get("DEEPSEEK_API_KEY", "")
        workspace = Path(env.get("AGENT_WORKSPACE", Path.cwd()))
        return cls(
            api_key=api_key,
            base_url=_get("AGENT_BASE_URL"),
            model=_get("AGENT_MODEL"),
            max_steps=int(_get("AGENT_MAX_STEPS")),
            context_budget=int(_get("AGENT_CONTEXT_BUDGET")),
            approval=_get("AGENT_APPROVAL"),
            timeout=int(_get("AGENT_TIMEOUT")),
            max_retries=int(_get("AGENT_MAX_RETRIES")),
            stream=_get("AGENT_STREAM").lower() in ("1", "true", "yes", "on"),
            max_output_chars=int(_get("AGENT_MAX_OUTPUT_CHARS")),
            verbose=_get("AGENT_VERBOSE").lower() in ("1", "true", "yes", "on"),
            workspace=workspace,
            tokenizer=_get("AGENT_TOKENIZER"),
            tool_cache=_get("AGENT_TOOL_CACHE").lower() in ("1", "true", "yes", "on"),
            max_workers=int(_get("AGENT_MAX_WORKERS")),
            price_input=float(_get("AGENT_PRICE_INPUT")),
            price_output=float(_get("AGENT_PRICE_OUTPUT")),
            price_cache_hit=float(_get("AGENT_PRICE_CACHE_HIT")),
            web_port=int(_get("AGENT_WEB_PORT")),
        )

    def validate(self, require_api_key: bool = True) -> None:
        if require_api_key and not self.mock and not self.api_key:
            raise ConfigError(
                "未找到 API key：请设置环境变量 AGENT_API_KEY 或 DEEPSEEK_API_KEY，"
                "或在项目目录创建 .env（参考 .env.example）"
            )
        if self.approval not in ("auto", "ask", "deny"):
            raise ConfigError(f"非法的审批模式: {self.approval!r}（可选 auto/ask/deny）")
        if self.context_budget < 2000:
            raise ConfigError("AGENT_CONTEXT_BUDGET 过小（至少 2000）")
        if self.max_steps < 1:
            raise ConfigError("AGENT_MAX_STEPS 必须 >= 1")
        if self.timeout < 1:
            raise ConfigError("AGENT_TIMEOUT 必须 >= 1")
        if self.tokenizer not in ("auto", "tiktoken", "heuristic"):
            raise ConfigError(f"非法的 tokenizer 策略: {self.tokenizer!r}（可选 auto/tiktoken/heuristic）")
        if self.max_workers < 1:
            raise ConfigError("AGENT_MAX_WORKERS 必须 >= 1")
        if min(self.price_input, self.price_output, self.price_cache_hit) < 0:
            raise ConfigError("价格配置不能为负数")
        self.workspace = self.workspace.expanduser().resolve()
        if not self.workspace.exists():
            self.workspace.mkdir(parents=True, exist_ok=True)
