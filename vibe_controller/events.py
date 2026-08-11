from __future__ import annotations

import queue
import threading
import time
from collections import deque
from typing import Any


class EventBus:
    def __init__(self, history_size: int = 100):
        self._lock = threading.Lock()
        self._subscribers: set[queue.Queue] = set()
        self._history: deque[dict[str, Any]] = deque(maxlen=history_size)
        self._sequence = 0

    def publish(self, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._sequence += 1
            event = {
                "id": self._sequence,
                "type": event_type,
                "timestamp": time.time(),
                "payload": payload,
            }
            # High-rate telemetry is delivered live but should not evict the
            # meaningful button/config/audio events used to rebuild the log.
            if event_type not in {"controller", "audio_level"}:
                self._history.append(event)
            dead: list[queue.Queue] = []
            for subscriber in self._subscribers:
                try:
                    subscriber.put_nowait(event)
                except queue.Full:
                    try:
                        subscriber.get_nowait()
                        subscriber.put_nowait(event)
                    except (queue.Empty, queue.Full):
                        dead.append(subscriber)
            for subscriber in dead:
                self._subscribers.discard(subscriber)
            return event

    def subscribe(self) -> queue.Queue:
        subscriber: queue.Queue = queue.Queue(maxsize=128)
        with self._lock:
            self._subscribers.add(subscriber)
        return subscriber

    def unsubscribe(self, subscriber: queue.Queue) -> None:
        with self._lock:
            self._subscribers.discard(subscriber)

    def history(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._history)
