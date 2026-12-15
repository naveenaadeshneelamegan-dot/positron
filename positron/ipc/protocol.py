"""IPC message protocol with per-session token authentication."""

from __future__ import annotations

import hmac
import secrets
from typing import Any, Literal

from pydantic import BaseModel, Field


def generate_session_token() -> str:
    """Generate a fresh 32-byte hex token for local IPC authentication."""
    return secrets.token_hex(32)


def verify_token(expected: str, provided: str) -> bool:
    """Constant-time token comparison."""
    if not expected or not provided:
        return False
    return hmac.compare_digest(expected, provided)


class IPCRequest(BaseModel):
    token: str = Field(min_length=16, max_length=128)
    command: Literal[
        "ping",
        "get_status",
        "submit_proposal",
        "brain_heartbeat",
        "shutdown",
    ]
    payload: dict[str, Any] = Field(default_factory=dict)


class IPCResponse(BaseModel):
    ok: bool
    error: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
