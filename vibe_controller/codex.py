from __future__ import annotations

import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from .config import ConfigStore
from .events import EventBus


class CodexProbe:
    def __init__(self, config: ConfigStore, events: EventBus):
        self.config = config
        self.events = events
        self._lock = threading.Lock()
        self._state: dict[str, Any] = {
            "installed": False,
            "path": None,
            "version": None,
            "running": False,
            "last_prompt": None,
            "last_output": None,
            "last_error": None,
            "duration": None,
        }
        self.refresh()

    def refresh(self) -> dict[str, Any]:
        command = str(self.config.get()["codex"].get("command", "codex"))
        path = shutil.which(command)
        version = None
        error = None
        if path:
            try:
                result = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=8, check=False)
                version = (result.stdout or result.stderr).strip()
            except Exception as exc:
                error = str(exc)
        with self._lock:
            self._state.update(
                {"installed": path is not None, "path": path, "version": version, "last_error": error}
            )
        return self.snapshot()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._state)

    def run(self, prompt: str) -> dict[str, Any]:
        prompt = prompt.strip()
        if not prompt:
            raise ValueError("prompt cannot be empty")
        with self._lock:
            if self._state["running"]:
                raise RuntimeError("a Codex test is already running")
            if not self._state["installed"]:
                raise RuntimeError("Codex CLI is not installed")
            self._state.update(
                {
                    "running": True,
                    "last_prompt": prompt,
                    "last_output": None,
                    "last_error": None,
                    "duration": None,
                }
            )
        threading.Thread(target=self._worker, args=(prompt,), name="codex-probe", daemon=True).start()
        self.events.publish("codex", self.snapshot())
        return self.snapshot()

    def _worker(self, prompt: str) -> None:
        started_at = time.time()
        cfg = self.config.get()["codex"]
        path = self.snapshot()["path"]
        cwd = Path(str(cfg.get("cwd", Path.cwd()))).expanduser()
        if not cwd.is_dir():
            output, error = "", f"Codex working directory does not exist: {cwd}"
        else:
            command = [
                str(path),
                "exec",
                "--ephemeral",
                "--sandbox",
                str(cfg.get("sandbox", "read-only")),
                "--skip-git-repo-check",
                "--color",
                "never",
                "-C",
                str(cwd),
                prompt,
            ]
            try:
                result = subprocess.run(command, capture_output=True, text=True, timeout=180, check=False)
                output = result.stdout.strip()
                error = result.stderr.strip() if result.returncode else None
                if result.returncode and not error:
                    error = f"Codex exited with status {result.returncode}"
            except subprocess.TimeoutExpired:
                output, error = "", "Codex test timed out after 180 seconds"
            except Exception as exc:
                output, error = "", str(exc)
        with self._lock:
            self._state.update(
                {
                    "running": False,
                    "last_output": output[-12000:] if output else None,
                    "last_error": error[-4000:] if error else None,
                    "duration": round(time.time() - started_at, 2),
                }
            )
        self.events.publish("codex", self.snapshot())
