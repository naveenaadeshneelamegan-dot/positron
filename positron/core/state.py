"""Operational state and ephemeral RAM-only session memory."""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field

from positron.core.events import NotificationEvent, ServiceStatus


@dataclass
class ActivityEntry:
    timestamp: float
    category: str
    summary: str  # Must never contain sensitive message bodies


class EphemeralSessionStore:
    """RAM-only store for transient notifications and chat turns.

    Cleared explicitly on session end or Brain shutdown.
    """

    def __init__(self, max_notifications: int = 50, max_turns: int = 20) -> None:
        self._lock = threading.RLock()
        self._notifications: deque[NotificationEvent] = deque(maxlen=max_notifications)
        self._conversation_turns: deque[dict[str, str]] = deque(maxlen=max_turns)

    def add_notification(self, event: NotificationEvent) -> None:
        with self._lock:
            self._notifications.append(event)

    def list_notifications(self) -> list[NotificationEvent]:
        with self._lock:
            return list(self._notifications)

    def add_turn(self, role: str, content: str) -> None:
        with self._lock:
            self._conversation_turns.append({"role": role, "content": content})

    def get_turns(self) -> list[dict[str, str]]:
        with self._lock:
            return list(self._conversation_turns)

    def clear(self) -> None:
        with self._lock:
            self._notifications.clear()
            self._conversation_turns.clear()


@dataclass
class SystemState:
    listener_status: ServiceStatus = ServiceStatus.STOPPED
    brain_status: ServiceStatus = ServiceStatus.STOPPED  # OFF by default
    voice_status: ServiceStatus = ServiceStatus.STOPPED
    ollama_connected: bool = False
    loaded_model: str | None = None
    notification_provider: str = "uninitialized"
    notification_capture_verified: bool = False
    whatsapp_mode: str = "mode_a_notifications"
    last_error: str | None = None
    started_at: float = field(default_factory=time.time)
    recent_activity: deque[ActivityEntry] = field(default_factory=lambda: deque(maxlen=100))

    def record_activity(self, category: str, summary: str) -> None:
        self.recent_activity.append(
            ActivityEntry(timestamp=time.time(), category=category, summary=summary)
        )
