from __future__ import annotations

from array import array
import json
import math
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import wave
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import ConfigStore
from .events import EventBus


AUDIO_DEVICE_RE = re.compile(r"\[(\d+)\]\s+(.+)$")


class AudioRecorder:
    def __init__(self, config: ConfigStore, events: EventBus, recordings_dir: Path):
        self.config = config
        self.events = events
        self.recordings_dir = recordings_dir
        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._devices: list[dict[str, Any]] = []
        self._state: dict[str, Any] = {
            "available": False,
            "device_name": config.get()["audio"]["device_name"],
            "device_index": None,
            "default_input_name": None,
            "is_default": False,
            "recording": False,
            "level_db": -90.0,
            "peak_db": -90.0,
            "duration": 0.0,
            "current_file": None,
            "last_file": None,
            "error": None,
        }
        self.refresh_devices()

    @staticmethod
    def _default_audio_helper() -> str | None:
        project_root = Path(__file__).resolve().parents[1]
        source = project_root / "tools" / "audio_default.c"
        runtime_dir = project_root / ".runtime"
        binary = runtime_dir / "audio-default"
        if not source.exists():
            return None
        if binary.exists() and binary.stat().st_mtime >= source.stat().st_mtime:
            return str(binary)
        compiler = shutil.which("clang")
        if not compiler:
            return None
        runtime_dir.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(
            [
                compiler,
                "-Wall",
                "-Wextra",
                str(source),
                "-framework",
                "CoreAudio",
                "-framework",
                "CoreFoundation",
                "-o",
                str(binary),
            ],
            capture_output=True,
            timeout=20,
            check=False,
        )
        return str(binary) if result.returncode == 0 else None

    def _default_input_info(self) -> dict[str, Any]:
        helper = self._default_audio_helper()
        if not helper:
            return {"name": None, "devices": []}
        try:
            result = subprocess.run([helper], capture_output=True, text=True, timeout=8, check=False)
            payload = json.loads(result.stdout) if result.stdout else {}
            selected = next((item for item in payload.get("devices", []) if item.get("default")), None)
            return {"name": selected.get("name") if selected else None, "devices": payload.get("devices", [])}
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
            return {"name": None, "devices": []}

    @staticmethod
    def ffmpeg_path() -> str | None:
        candidates = [str(Path.home() / ".local/bin/ffmpeg"), shutil.which("ffmpeg")]
        for candidate in candidates:
            if not candidate or not Path(candidate).exists():
                continue
            try:
                result = subprocess.run(
                    [candidate, "-version"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=4,
                    check=False,
                )
                if result.returncode == 0:
                    return candidate
            except (OSError, subprocess.TimeoutExpired):
                continue
        return None

    def refresh_devices(self) -> list[dict[str, Any]]:
        ffmpeg = self.ffmpeg_path()
        devices: list[dict[str, Any]] = []
        if ffmpeg and Path(ffmpeg).exists():
            result = subprocess.run(
                [ffmpeg, "-hide_banner", "-f", "avfoundation", "-list_devices", "true", "-i", ""],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            in_audio_section = False
            for line in (result.stderr + result.stdout).splitlines():
                if "AVFoundation audio devices:" in line:
                    in_audio_section = True
                    continue
                if not in_audio_section:
                    continue
                match = AUDIO_DEVICE_RE.search(line)
                if match:
                    devices.append({"index": int(match.group(1)), "name": match.group(2).strip()})

        wanted = self.config.get()["audio"]["device_name"]
        selected = next((item for item in devices if item["name"] == wanted), None)
        default_info = self._default_input_info()
        with self._lock:
            self._devices = devices
            self._state.update(
                {
                    "available": selected is not None,
                    "device_name": wanted,
                    "device_index": selected["index"] if selected else None,
                    "default_input_name": default_info["name"],
                    "is_default": default_info["name"] == wanted,
                    "error": None if selected else f"Audio input not found: {wanted}",
                }
            )
        return devices

    def set_default_input(self) -> dict[str, Any]:
        helper = self._default_audio_helper()
        if not helper:
            raise RuntimeError("CoreAudio default-input helper could not be built")
        wanted = str(self.config.get()["audio"]["device_name"])
        result = subprocess.run(
            [helper, "--set", wanted],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if result.returncode != 0:
            try:
                payload = json.loads(result.stdout)
                message = payload.get("error")
            except json.JSONDecodeError:
                message = None
            raise RuntimeError(message or result.stderr.strip() or "failed to set default audio input")
        self.refresh_devices()
        self.events.publish("audio", self.snapshot())
        return self.snapshot()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            state = dict(self._state)
            state["devices"] = list(self._devices)
            return state

    def recordings(self) -> list[dict[str, Any]]:
        if not self.recordings_dir.exists():
            return []
        items = []
        for path in sorted(self.recordings_dir.glob("*.wav"), key=lambda value: value.stat().st_mtime, reverse=True):
            items.append(
                {
                    "name": path.name,
                    "url": f"/recordings/{path.name}",
                    "size": path.stat().st_size,
                    "created_at": path.stat().st_mtime,
                }
            )
        return items[:24]

    def start(self) -> dict[str, Any]:
        with self._lock:
            if self._state["recording"]:
                raise RuntimeError("recording is already active")
        self.refresh_devices()
        state = self.snapshot()
        if not state["available"]:
            raise RuntimeError(state["error"] or "audio device unavailable")

        cfg = self.config.get()["audio"]
        sample_rate = int(cfg.get("sample_rate", 16000))
        channels = int(cfg.get("channels", 1))
        ffmpeg = self.ffmpeg_path()
        if not ffmpeg:
            raise RuntimeError("ffmpeg is not installed")

        self.recordings_dir.mkdir(parents=True, exist_ok=True)
        filename = datetime.now().strftime("dualsense-%Y%m%d-%H%M%S.wav")
        output_path = self.recordings_dir / filename
        command = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "avfoundation",
            "-i",
            f":{state['device_index']}",
            "-ac",
            str(channels),
            "-ar",
            str(sample_rate),
            "-f",
            "s16le",
            "pipe:1",
        ]
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self._stop.clear()
        started_at = time.time()
        with self._lock:
            self._process = process
            self._state.update(
                {
                    "recording": True,
                    "level_db": -90.0,
                    "peak_db": -90.0,
                    "duration": 0.0,
                    "current_file": filename,
                    "error": None,
                }
            )
        self._thread = threading.Thread(
            target=self._capture,
            args=(process, output_path, sample_rate, channels, started_at),
            name="dualsense-audio",
            daemon=True,
        )
        self._thread.start()
        self.events.publish("audio", self.snapshot())
        return self.snapshot()

    def _capture(
        self,
        process: subprocess.Popen,
        output_path: Path,
        sample_rate: int,
        channels: int,
        started_at: float,
    ) -> None:
        error: str | None = None
        chunk_bytes = max(1024, int(sample_rate * channels * 2 * 0.08))
        try:
            with wave.open(str(output_path), "wb") as wav:
                wav.setnchannels(channels)
                wav.setsampwidth(2)
                wav.setframerate(sample_rate)
                assert process.stdout is not None
                # Read until ffmpeg closes stdout. On a user stop we send SIGINT and
                # still drain the final buffered PCM before closing the WAV header.
                while True:
                    chunk = process.stdout.read(chunk_bytes)
                    if not chunk:
                        break
                    wav.writeframesraw(chunk)
                    samples = array("h")
                    samples.frombytes(chunk)
                    if sys.byteorder != "little":
                        samples.byteswap()
                    if not samples:
                        continue
                    peak = max(abs(sample) for sample in samples)
                    rms = math.sqrt(sum(sample * sample for sample in samples) / len(samples))
                    level_db = 20 * math.log10(max(rms, 1) / 32768)
                    peak_db = 20 * math.log10(max(peak, 1) / 32768)
                    with self._lock:
                        self._state["level_db"] = round(max(-90.0, level_db), 1)
                        self._state["peak_db"] = max(self._state["peak_db"], round(peak_db, 1))
                        self._state["duration"] = round(time.time() - started_at, 2)
                    self.events.publish("audio_level", self.snapshot())
        except Exception as exc:
            error = str(exc)
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
            if (
                error is None
                and not self._stop.is_set()
                and process.returncode not in {0, -signal.SIGINT, -signal.SIGTERM}
            ):
                stderr = b""
                if process.stderr:
                    stderr = process.stderr.read()[-2000:]
                error = stderr.decode("utf-8", errors="replace").strip() or f"ffmpeg exited {process.returncode}"
            with self._lock:
                self._process = None
                self._state.update(
                    {
                        "recording": False,
                        "current_file": None,
                        "last_file": output_path.name if output_path.exists() else None,
                        "error": error,
                        "level_db": -90.0,
                    }
                )
            self.events.publish("audio", self.snapshot())

    def stop(self) -> dict[str, Any]:
        with self._lock:
            process = self._process
        if not process:
            return self.snapshot()
        self._stop.set()
        if process.poll() is None:
            process.send_signal(signal.SIGINT)
        if self._thread:
            self._thread.join(timeout=4)
            if self._thread.is_alive() and process.poll() is None:
                process.terminate()
                self._thread.join(timeout=2)
        return self.snapshot()
