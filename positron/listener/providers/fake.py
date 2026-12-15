"""Deterministic fake notification provider for automated testing ONLY."""

from __future__ import annotations

from collections import deque

from positron.core.events import NotificationEvent
from positron.listener.providers.base import NotificationProvider, ProviderCapabilities


class FakeNotificationProvider(NotificationProvider):
    """Test-only provider. Never presented as a production Windows backend."""

    def __init__(self) -> None:
        self._queue: deque[NotificationEvent] = deque()
        self._initialized = False

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            name="fake_test_provider",
            is_real_windows_backend=False,
            supports_third_party_body=True,
            detail="Deterministic test double (NOT a Windows notification backend).",
        )

    def initialize(self) -> None:
        self._initialized = True

    def push(self, event: NotificationEvent) -> None:
        self._queue.append(event)

    def poll(self) -> list[NotificationEvent]:
        if not self._initialized:
            return []
        items: list[NotificationEvent] = []
        while self._queue:
            items.append(self._queue.popleft())
        return items

    def close(self) -> None:
        self._initialized = False
        self._queue.clear()
