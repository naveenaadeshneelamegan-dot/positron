"""Abstract base class for notification providers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from positron.core.events import NotificationEvent


@dataclass
class ProviderCapabilities:
    name: str
    is_real_windows_backend: bool
    supports_third_party_body: bool
    detail: str


class NotificationProvider(ABC):
    @abstractmethod
    def capabilities(self) -> ProviderCapabilities:
        """Describe provider capabilities honestly."""

    @abstractmethod
    def initialize(self) -> None:
        """Prepare provider resources."""

    @abstractmethod
    def poll(self) -> list[NotificationEvent]:
        """Return newly observed notification events."""

    @abstractmethod
    def close(self) -> None:
        """Release provider resources."""
