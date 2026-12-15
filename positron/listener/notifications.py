"""Bounded notification queue with deduplication and validation."""

from __future__ import annotations

import threading
from collections import deque

from positron.core.events import NotificationEvent
from positron.security.validation import sanitize_untrusted_text


class NotificationBuffer:
    """Thread-safe bounded queue with duplicate suppression."""

    def __init__(self, max_size: int = 100, dedup_window: int = 200) -> None:
        self._lock = threading.RLock()
        self._queue: deque[NotificationEvent] = deque(maxlen=max_size)
        self._seen_keys: deque[str] = deque(maxlen=dedup_window)

    def ingest(self, raw_event: NotificationEvent) -> NotificationEvent | None:
        """Validate, sanitize, and enqueue an event if not a duplicate."""
        clean_source = sanitize_untrusted_text(raw_event.source_app, max_length=128)
        if not clean_source:
            raise ValueError("Notification source_app cannot be empty.")

        sanitized = NotificationEvent(
            event_id=raw_event.event_id,
            source_app=clean_source,
            sender=sanitize_untrusted_text(raw_event.sender, max_length=128) or "Unknown",
            title=sanitize_untrusted_text(raw_event.title, max_length=256),
            body_preview=sanitize_untrusted_text(raw_event.body_preview, max_length=1024),
            timestamp=raw_event.timestamp,
            is_whatsapp=raw_event.is_whatsapp or ("whatsapp" in clean_source.lower()),
            raw_id=raw_event.raw_id,
        )
        key = sanitized.dedup_key()
        with self._lock:
            if key in self._seen_keys:
                return None
            self._seen_keys.append(key)
            self._queue.append(sanitized)
            return sanitized

    def drain(self) -> list[NotificationEvent]:
        with self._lock:
            items = list(self._queue)
            self._queue.clear()
            return items

    def __len__(self) -> int:
        with self._lock:
            return len(self._queue)
