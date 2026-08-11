from __future__ import annotations

import argparse
import json
import mimetypes
import os
import queue
import signal
import sys
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .audio import AudioRecorder
from .codex import CodexProbe
from .config import ConfigStore
from .controller import DualSenseController
from .events import EventBus
from .keyboard import MacKeyboard
from .mouse import MacPointer
from .stats import StatsStore
from . import __version__


PROJECT_ROOT = Path(__file__).resolve().parents[1]
STATIC_ROOT = PROJECT_ROOT / "static"
DATA_ROOT = PROJECT_ROOT / "data"


class Application:
    def __init__(self, config_path: Path):
        self.config = ConfigStore(config_path)
        self.events = EventBus()
        self.keyboard = MacKeyboard()
        self.pointer = MacPointer()
        self.stats = StatsStore(DATA_ROOT / "events.jsonl")
        self.audio = AudioRecorder(self.config, self.events, DATA_ROOT / "recordings")
        self.codex = CodexProbe(self.config, self.events)
        self.controller = DualSenseController(
            self.config,
            self.events,
            self.keyboard,
            self.pointer,
            self.stats,
        )

    def start(self) -> None:
        self.controller.start()

    def stop(self) -> None:
        self.audio.stop()
        self.controller.stop()
        self.pointer.release_all()

    def snapshot(self) -> dict[str, Any]:
        return {
            "service": {"version": __version__, "timestamp": time.time()},
            "controller": self.controller.snapshot(),
            "audio": self.audio.snapshot(),
            "keyboard": {
                "available": self.keyboard.available,
                "accessibility_granted": self.keyboard.has_access(),
            },
            "pointer": self.pointer.snapshot(),
            "codex": self.codex.snapshot(),
            "config": self.config.get(),
            "stats": self.stats.snapshot(),
            "events": self.events.history()[-30:],
        }


class VibeRequestHandler(BaseHTTPRequestHandler):
    server_version = f"DualSenseVibe/{__version__}"

    @property
    def app(self) -> Application:
        return self.server.app  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: Any) -> None:
        if getattr(self.server, "verbose", False):  # type: ignore[attr-defined]
            super().log_message(fmt, *args)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/state":
            self._json(self.app.snapshot())
        elif path == "/api/config":
            self._json(self.app.config.get())
        elif path == "/api/recordings":
            self._json({"recordings": self.app.audio.recordings()})
        elif path == "/api/events":
            self._sse()
        elif path.startswith("/recordings/"):
            self._recording(path.removeprefix("/recordings/"))
        elif path == "/" or path == "/index.html":
            self._file(STATIC_ROOT / "index.html")
        elif path.startswith("/static/"):
            self._static(path.removeprefix("/static/"))
        else:
            self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            payload = self._body()
            if path == "/api/config":
                config = self.app.config.update(payload)
                self.app.audio.refresh_devices()
                self.app.codex.refresh()
                self.app.events.publish("config", config)
                self._json(config)
            elif path == "/api/audio/refresh":
                self._json({"devices": self.app.audio.refresh_devices(), "audio": self.app.audio.snapshot()})
            elif path == "/api/audio/default":
                self._json(self.app.audio.set_default_input())
            elif path == "/api/microphone/mute":
                muted = payload.get("muted")
                if muted is not None and not isinstance(muted, bool):
                    raise ValueError("muted must be a boolean or omitted for toggle")
                self._json(self.app.controller.set_microphone_muted(muted, reason="dashboard"))
            elif path == "/api/record/start":
                self._json(self.app.audio.start(), HTTPStatus.CREATED)
            elif path == "/api/record/stop":
                self._json(self.app.audio.stop())
            elif path == "/api/accessibility/request":
                granted = self.app.keyboard.request_access()
                self.app.events.publish("accessibility", {"granted": granted})
                self._json({"granted": granted})
            elif path == "/api/action/test":
                shortcut = str(payload.get("shortcut", "")).strip()
                if not shortcut:
                    raise ValueError("shortcut is required")
                self.app.keyboard.tap(shortcut)
                self.app.events.publish("action_test", {"shortcut": shortcut})
                self._json({"ok": True, "shortcut": shortcut})
            elif path == "/api/codex/test":
                prompt = str(payload.get("prompt", ""))
                self._json(self.app.codex.run(prompt), HTTPStatus.ACCEPTED)
            else:
                self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
        except ValueError as exc:
            self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except RuntimeError as exc:
            self._json({"error": str(exc)}, HTTPStatus.CONFLICT)
        except Exception as exc:
            self._json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length > 1_000_000:
            raise ValueError("request body is too large")
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("request body must be a JSON object")
        return data

    def _json(self, data: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _static(self, relative: str) -> None:
        candidate = (STATIC_ROOT / relative).resolve()
        if STATIC_ROOT.resolve() not in candidate.parents:
            self._json({"error": "invalid path"}, HTTPStatus.BAD_REQUEST)
            return
        self._file(candidate)

    def _recording(self, name: str) -> None:
        if Path(name).name != name or not name.endswith(".wav"):
            self._json({"error": "invalid recording"}, HTTPStatus.BAD_REQUEST)
            return
        self._file(DATA_ROOT / "recordings" / name, "audio/wav")

    def _file(self, path: Path, content_type: str | None = None) -> None:
        if not path.is_file():
            self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
            return
        body = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        mime = content_type or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self.send_header("Content-Type", f"{mime}; charset=utf-8" if mime.startswith("text/") else mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _sse(self) -> None:
        subscriber = self.app.events.subscribe()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        try:
            initial = {"id": 0, "type": "snapshot", "timestamp": time.time(), "payload": self.app.snapshot()}
            self._write_sse(initial)
            while True:
                try:
                    event = subscriber.get(timeout=15)
                    self._write_sse(event)
                except queue.Empty:
                    self.wfile.write(b": heartbeat\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            self.app.events.unsubscribe(subscriber)

    def _write_sse(self, event: dict[str, Any]) -> None:
        data = json.dumps(event["payload"], ensure_ascii=False, separators=(",", ":"))
        message = f"id: {event['id']}\nevent: {event['type']}\ndata: {data}\n\n".encode("utf-8")
        self.wfile.write(message)
        self.wfile.flush()


class VibeServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], app: Application, verbose: bool = False):
        self.app = app
        self.verbose = verbose
        super().__init__(address, VibeRequestHandler)

    def handle_error(self, request: object, client_address: object) -> None:
        error = sys.exc_info()[1]
        if isinstance(error, (BrokenPipeError, ConnectionResetError)):
            return
        super().handle_error(request, client_address)


def main() -> None:
    parser = argparse.ArgumentParser(description="DualSense Vibe Controller")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--config", type=Path, default=PROJECT_ROOT / "config.yaml")
    parser.add_argument("--open", action="store_true", help="open the dashboard in the default browser")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    app = Application(args.config)
    server = VibeServer((args.host, args.port), app, args.verbose)
    app.start()
    url = f"http://{args.host}:{args.port}"
    print(f"DualSense Vibe Controller running at {url}")
    print("Press Ctrl+C to stop")

    if args.open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    stopping = threading.Event()

    def stop_server(signum: int, frame: object) -> None:
        del signum, frame
        if stopping.is_set():
            os._exit(1)
        stopping.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, stop_server)
    signal.signal(signal.SIGTERM, stop_server)
    try:
        server.serve_forever(poll_interval=0.25)
    finally:
        app.stop()
        server.server_close()


if __name__ == "__main__":
    main()
