"""Input validation and prompt-injection boundary helpers."""

from __future__ import annotations

import re

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_PROTOCOL_DELIM_RE = re.compile(r"</?UNTRUSTED_DATA(?:\s+[^>]*)?>", re.IGNORECASE)


def sanitize_untrusted_text(text: str, max_length: int = 2048) -> str:
    """Strip control characters and bound length of untrusted external text."""
    cleaned = _CONTROL_CHARS.sub("", text or "")
    return cleaned[:max_length].strip()


def wrap_untrusted_context(label: str, content: str) -> str:
    """Wrap untrusted external content with explicit data-only delimiters."""
    safe = _PROTOCOL_DELIM_RE.sub("", sanitize_untrusted_text(content)).strip()
    return (
        f"<UNTRUSTED_DATA label=\"{label}\">\n"
        f"{safe}\n"
        f"</UNTRUSTED_DATA>"
    )


def validate_recipient(recipient: str) -> str:
    """Validate and normalize a message recipient."""
    cleaned = sanitize_untrusted_text(recipient, max_length=128)
    if not cleaned:
        raise ValueError("Recipient cannot be empty.")
    return cleaned


def validate_message_text(text: str) -> str:
    """Validate outbound message text."""
    cleaned = sanitize_untrusted_text(text, max_length=4096)
    if not cleaned:
        raise ValueError("Message text cannot be empty.")
    return cleaned
