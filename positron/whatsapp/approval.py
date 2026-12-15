"""Bridge between WhatsApp drafts and the Listener's ActionGate."""

from __future__ import annotations

from positron.core.events import DeliveryStatus, ProposedAction
from positron.listener.action_gate import ActionGate, ApprovalRecord
from positron.whatsapp.drafts import WhatsAppDraft


def submit_draft_for_approval(gate: ActionGate, draft: WhatsAppDraft) -> ProposedAction:
    proposal = ProposedAction(
        action_type="whatsapp_send",
        recipient=draft.recipient,
        message_text=draft.message_text,
        rationale="User-initiated WhatsApp reply draft",
        source="user",
    )
    gate.submit_proposal(proposal)
    draft.status = DeliveryStatus.AWAITING_APPROVAL
    return proposal


def approve_draft(
    gate: ActionGate,
    draft: WhatsAppDraft,
    proposal_id: str,
    *,
    now: float | None = None,
) -> ApprovalRecord:
    record = gate.approve_proposal(proposal_id, approved_by_user=True, now=now)
    draft.approval_id = record.approval_id
    draft.status = DeliveryStatus.APPROVED
    return record
