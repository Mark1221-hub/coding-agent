"""会话持久化：JSONL 追加写入，可恢复。"""

from __future__ import annotations

import json
import time
from pathlib import Path


class SessionStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> list[dict]:
        if not self.path.exists():
            return []
        entries: list[dict] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return entries

    def append(self, entries: list[dict]) -> None:
        with open(self.path, "a", encoding="utf-8") as f:
            for entry in entries:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    @staticmethod
    def message_entry(message) -> dict:
        d = message.to_dict() if hasattr(message, "to_dict") else dict(message)
        return {"ts": time.time(), "type": "message", "message": d}

    @staticmethod
    def event_entry(event: dict) -> dict:
        return {"ts": time.time(), "type": "event", "event": event}

