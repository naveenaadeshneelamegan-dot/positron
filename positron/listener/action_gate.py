"""Mandatory confirmation gate for all outbound actions.

Security invariants:
- The Brain can only submit ProposedAction objects; it cannot approve them.
- Every ApprovalRecord is cryptographically bound (SHA-256) to the exact
  action_type, recipient, and message_text.
- Any modification to recipient or message_text invalidates the approval.
- Approvals are single-use and expire after ttl_seconds.
"""

from __future__ import annotations

import hashlib
import threading
import time
import uuid
from dataclasses import dataclass

from positron.core.events import ProposedAction


def compute_binding_digest(action_type: str, recipient: str, message_text: str) -> str:
    payload = f"{action_type}\x00{recipient}\x00{message_text}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


@dataclass
class ApprovalRecord:
    approval_id: str
    proposal_id: str
    binding_digest: str
    expires_at: float
    used: bool = False


class ActionGate:
    """Trusted gate owned by the Listener outside the Brain."""

    def __init__(self, ttl_seconds: float = 120.0) -> None:
        self._ttl_seconds = ttl_seconds
        self._lock = threading.RLock()
        self._pending: dict[str, ProposedAction] = {}
        self._approvals: dict[str, ApprovalRecord] = {}

    def submit_proposal(self, proposal: ProposedAction) -> ProposedAction:
        with self._lock:
            self._pending[proposal.proposal_id] = proposal
            return proposal

    def list_pending(self) -> list[ProposedAction]:
        with self._lock:
            return list(self._pending.values())

    def reject_proposal(self, proposal_id: str) -> bool:
        with self._lock:
            return self._pending.pop(proposal_id, None) is not None

    def approve_proposal(
        self,
        proposal_id: str,
        *,
        approved_by_user: bool = True,
        now: float | None = None,
    ) -> ApprovalRecord:
        if not approved_by_user:
            raise PermissionError("Explicit user approval is required.")
        with self._lock:
            proposal = self._pending.get(proposal_id)
            if proposal is None:
                raise KeyError(f"Unknown or already handled proposal: {proposal_id}")
            current_time = now if now is not None else time.time()
            digest = compute_binding_digest(
                proposal.action_type,
                proposal.recipient,
                proposal.message_text,
            )
            record = ApprovalRecord(
                approval_id=uuid.uuid4().hex[:16],
                proposal_id=proposal_id,
                binding_digest=digest,
                expires_at=current_time + self._ttl_seconds,
            )
            self._approvals[record.approval_id] = record
            self._pending.pop(proposal_id, None)
            return record

    def consume_approval(
        self,
        approval_id: str,
        *,
        action_type: str,
        recipient: str,
        message_text: str,
        now: float | None = None,
    ) -> bool:
        """Verify and consume a single-use approval bound to exact parameters.

        Raises PermissionError on mismatch, expiration, or reuse.
        """
        with self._lock:
            record = self._approvals.get(approval_id)
            if record is None:
                raise PermissionError("Missing or unknown approval.")
            if record.used:
                raise PermissionError("Approval has already been used.")
            current_time = now if now is not None else time.time()
            if current_time > record.expires_at:
                raise PermissionError("Approval has expired.")
            expected_digest = compute_binding_digest(action_type, recipient, message_text)
            if record.binding_digest != expected_digest:
                raise PermissionError(
                    "Approval invalidated: action, recipient, or message content changed."
                )
            record.used = True
            return True
