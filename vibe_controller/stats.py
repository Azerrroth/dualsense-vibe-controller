from __future__ import annotations

import json
import threading
import time
from collections import Counter, deque
from pathlib import Path
from typing import Any


class StatsStore:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._counts: Counter[str] = Counter()
        self._recent: deque[dict[str, Any]] = deque(maxlen=60)
        self._session_started = time.time()
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                event = json.loads(line)
                action = event.get("action")
                if action:
                    self._counts[action] += 1
            except (json.JSONDecodeError, TypeError):
                continue

    def record(self, action: str, button: str, detail: dict[str, Any] | None = None) -> None:
        event = {
            "timestamp": time.time(),
            "action": action,
            "button": button,
            "detail": detail or {},
        }
        with self._lock:
            self._counts[action] += 1
            self._recent.append(event)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(event, ensure_ascii=False) + "\n")

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "counts": dict(self._counts),
                "recent": list(self._recent),
                "session_started": self._session_started,
            }
