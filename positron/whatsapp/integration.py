"""WhatsApp integration supporting Modes A, B, and C with safe clipboard fallback."""

from __future__ import annotations

import logging
import platform
from dataclasses import dataclass
from typing import Callable

from positron.core.events import DeliveryStatus, NotificationEvent
from positron.listener.action_gate import ActionGate
from positron.whatsapp.drafts import WhatsAppDraft

logger = logging.getLogger("positron.whatsapp")


@dataclass
class InspectionResult:
    supported: bool
    detail: str
    visible_messages: list[str]


def copy_to_clipboard(text: str) -> bool:
    """Copy text to Windows clipboard cleanly, returning False if unavailable."""
    if platform.system() != "Windows":
        return False
    try:
        import win32clipboard  # type: ignore[import-untyped]

        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
        finally:
            win32clipboard.CloseClipboard()
        return True
    except Exception as exc:
        logger.warning("Clipboard copy failed: %s", exc)
        return False


class WhatsAppIntegration:
    """Staged WhatsApp assistant:
    - Mode A: Notification assistance
    - Mode B: User-initiated inspection (honest failure if UIA unavailable)
    - Mode C: Draft, confirm via ActionGate, send or copy-to-clipboard fallback
    """

    def __init__(
        self,
        action_gate: ActionGate,
        sender_backend: Callable[[str, str], bool] | None = None,
    ) -> None:
        self._gate = action_gate
        self._sender_backend = sender_backend

    def handle_notification_mode_a(self, event: NotificationEvent) -> dict[str, str]:
        if not event.is_whatsapp:
            return {"mode": "ignored", "summary": "Not a WhatsApp notification."}
        return {
            "mode": "mode_a_notification",
            "sender": event.sender,
            "preview": event.body_preview or event.title,
            "suggestion": f"WhatsApp message from {event.sender}. Open WhatsApp or request a draft.",
        }

    def inspect_conversation_mode_b(self, *, user_initiated: bool) -> InspectionResult:
        if not user_initiated:
            raise PermissionError("Mode B inspection requires explicit user initiation.")
        # WhatsApp Desktop UI Automation is fragile and not assumed stable.
        return InspectionResult(
            supported=False,
            detail=(
                "Direct WhatsApp Desktop UI Automation inspection is not verified on this "
                "build; use Mode A notifications or paste context manually."
            ),
            visible_messages=[],
        )

    def execute_send_mode_c(
        self,
        draft: WhatsAppDraft,
        *,
        now: float | None = None,
    ) -> DeliveryStatus:
        """Consume single-use ActionGate approval and send or fall back to clipboard."""
        if not draft.approval_id:
            draft.status = DeliveryStatus.SEND_FAILED
            draft.status_detail = "Blocked: missing user approval."
            raise PermissionError("Cannot send WhatsApp draft without explicit approval.")

        # Enforce exact recipient + message binding via ActionGate
        self._gate.consume_approval(
            draft.approval_id,
            action_type="whatsapp_send",
            recipient=draft.recipient,
            message_text=draft.message_text,
            now=now,
        )
        draft.status = DeliveryStatus.SEND_ATTEMPTED

        if self._sender_backend is not None:
            try:
                ok = self._sender_backend(draft.recipient, draft.message_text)
                if ok:
                    draft.status = DeliveryStatus.SEND_CONFIRMED
                    draft.status_detail = "Sent via verified integration."
                else:
                    draft.status = DeliveryStatus.SEND_FAILED
                    draft.status_detail = "Sender integration returned failure."
                return draft.status
            except Exception as exc:
                draft.status = DeliveryStatus.SEND_FAILED
                draft.status_detail = f"Sender integration error: {exc}"
                return draft.status

        # Safe fallback: copy approved message to clipboard for manual sending
        copied = copy_to_clipboard(draft.message_text)
        draft.status = DeliveryStatus.UNKNOWN_DELIVERY_STATUS
        draft.status_detail = (
            "Approved message copied to clipboard for manual send in WhatsApp."
            if copied
            else "Approved, but direct WhatsApp sending and clipboard are unavailable."
        )
        return draft.status
