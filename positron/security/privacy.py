"""Privacy helpers: redaction and ephemeral data hygiene."""

from __future__ import annotations

from positron.core.events import NotificationEvent


def sanitize_notification_for_activity(event: NotificationEvent) -> str:
    """Return a non-sensitive summary suitable for activity logs (no message body)."""
    channel = "WhatsApp" if event.is_whatsapp else event.source_app
    return f"Notification received from {channel} (sender: {event.sender})"
