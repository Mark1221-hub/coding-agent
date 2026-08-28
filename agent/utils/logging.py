"""结构化日志：控制台（带颜色）+ JSONL 文件。"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path


_RESET = "\033[0m"
_COLORS = {
    "DEBUG": "\033[90m",
    "INFO": "\033[36m",
    "WARN": "\033[33m",
    "ERROR": "\033[31m",
}


class Logger:
    def __init__(self, name: str = "agent", verbose: bool = False, log_file: Path | None = None):
        self.name = name
        self.verbose = verbose
        self._file = None
        if log_file:
            p = Path(log_file)
            p.parent.mkdir(parents=True, exist_ok=True)
            self._file = open(p, "a", encoding="utf-8")

    def close(self) -> None:
        if self._file:
            self._file.close()
            self._file = None

    def _emit(self, level: str, msg: str, fields: dict) -> None:
        record = {
            "ts": round(time.time(), 3),
            "level": level,
            "logger": self.name,
            "msg": msg,
            **fields,
        }
        if self._file:
            self._file.write(json.dumps(record, ensure_ascii=False) + "\n")
            self._file.flush()
        if self.verbose or level in ("WARN", "ERROR"):
            color = _COLORS.get(level, "")
            print(f"{color}{level:<5}{_RESET} {msg}", file=sys.stderr)

    def debug(self, msg: str, **fields) -> None:
        self._emit("DEBUG", msg, fields)

    def info(self, msg: str, **fields) -> None:
        self._emit("INFO", msg, fields)

    def warn(self, msg: str, **fields) -> None:
        self._emit("WARN", msg, fields)

    def error(self, msg: str, **fields) -> None:
        self._emit("ERROR", msg, fields)

