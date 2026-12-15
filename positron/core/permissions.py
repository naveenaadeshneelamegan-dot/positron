"""Permission boundaries between Listener, Brain, and external integrations."""

from __future__ import annotations

from enum import Enum


class Permission(str, Enum):
    READ_NOTIFICATIONS = "read_notifications"
    QUERY_BRAIN = "query_brain"
    RECORD_VOICE = "record_voice"
    SPEAK_TTS = "speak_tts"
    INSPECT_WHATSAPP = "inspect_whatsapp"
    CREATE_WHATSAPP_DRAFT = "create_whatsapp_draft"
    SEND_WHATSAPP_MESSAGE = "send_whatsapp_message"


# Permissions the Brain may never hold or grant itself.
BRAIN_FORBIDDEN_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        Permission.SEND_WHATSAPP_MESSAGE,
        Permission.INSPECT_WHATSAPP,
    }
)


def is_brain_allowed(permission: Permission) -> bool:
    """Return False for any privileged external execution permission."""
    return permission not in BRAIN_FORBIDDEN_PERMISSIONS
