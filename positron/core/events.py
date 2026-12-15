"""Typed domain events and action proposals."""

from __future__ import annotations

import hashlib
import time
import uuid
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class ServiceStatus(str, Enum):
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    ERROR = "error"
    UNAVAILABLE = "unavailable"


class NotificationEvent(BaseModel):
    event_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    source_app: str = Field(min_length=1, max_length=128)
    sender: str = Field(default="Unknown", max_length=128)
    title: str = Field(default="", max_length=256)
    body_preview: str = Field(default="", max_length=1024)
    timestamp: float = Field(default_factory=time.time)
    is_whatsapp: bool = False
    raw_id: str | None = None

    def dedup_key(self) -> str:
        payload = f"{self.source_app}|{self.sender}|{self.title}|{self.body_preview}"
        return hashlib.sha256(payload.encode("utf-8", errors="replace")).hexdigest()


class ProposedAction(BaseModel):
    """Action proposed by the Brain. Never self-authorizing."""

    proposal_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:16])
    action_type: Literal["whatsapp_send", "whatsapp_draft", "open_app", "summarize"]
    recipient: str = Field(default="", max_length=128)
    message_text: str = Field(default="", max_length=4096)
    rationale: str = Field(default="", max_length=512)
    source: Literal["brain", "user"] = "brain"
    created_at: float = Field(default_factory=time.time)


class DeliveryStatus(str, Enum):
    DRAFT_CREATED = "DRAFT_CREATED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    APPROVED = "APPROVED"
    SEND_ATTEMPTED = "SEND_ATTEMPTED"
    SEND_CONFIRMED = "SEND_CONFIRMED"
    SEND_FAILED = "SEND_FAILED"
    UNKNOWN_DELIVERY_STATUS = "UNKNOWN_DELIVERY_STATUS"
