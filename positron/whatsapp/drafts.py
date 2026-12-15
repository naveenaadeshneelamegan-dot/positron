"""WhatsApp draft state machine."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field

from positron.core.events import DeliveryStatus
from positron.security.validation import validate_message_text, validate_recipient


@dataclass
class WhatsAppDraft:
    draft_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    recipient: str = ""
    message_text: str = ""
    status: DeliveryStatus = DeliveryStatus.DRAFT_CREATED
    approval_id: str | None = None
    status_detail: str = ""
    created_at: float = field(default_factory=time.time)

    @classmethod
    def create(cls, recipient: str, message_text: str) -> "WhatsAppDraft":
        return cls(
            recipient=validate_recipient(recipient),
            message_text=validate_message_text(message_text),
            status=DeliveryStatus.DRAFT_CREATED,
        )

    def edit(self, *, recipient: str | None = None, message_text: str | None = None) -> None:
        if recipient is not None:
            self.recipient = validate_recipient(recipient)
        if message_text is not None:
            self.message_text = validate_message_text(message_text)
        # Any edit invalidates prior approval
        self.approval_id = None
        self.status = DeliveryStatus.DRAFT_CREATED
