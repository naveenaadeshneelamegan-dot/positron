"""Brain subsystem service: OFF by default, bounded concurrency, IPC proposals only."""

from __future__ import annotations

import logging
import threading
from typing import Callable

from positron.brain.ollama_client import (
    OllamaCancelledError,
    OllamaClient,
    OllamaError,
    OllamaStatus,
)
from positron.brain.prompts import (
    build_draft_reply_prompt,
    build_notification_summary_prompt,
    build_system_prompt,
    clean_model_response,
)
from positron.brain.session import BrainSession
from positron.core.config import PositronConfig
from positron.core.events import NotificationEvent, ProposedAction, ServiceStatus
from positron.core.state import EphemeralSessionStore, SystemState
from positron.ipc.transport import LocalIPCClient

logger = logging.getLogger("positron.brain")


class BrainService:
    """Isolated reasoning subsystem. Must be explicitly activated by the user."""

    def __init__(
        self,
        config: PositronConfig,
        state: SystemState,
        session_store: EphemeralSessionStore,
        ipc_client_factory: Callable[[], LocalIPCClient | None] | None = None,
        ollama_client: OllamaClient | None = None,
    ) -> None:
        self._config = config
        self._state = state
        self._session = BrainSession(session_store)
        self._ipc_client_factory = ipc_client_factory
        self._ollama = ollama_client or OllamaClient(config.ollama)
        self._concurrency_sem = threading.Semaphore(config.ollama.max_concurrency)
        self._cancel_event = threading.Event()
        self._lock = threading.RLock()

        # Guarantee Brain starts OFF
        self._state.brain_status = ServiceStatus.STOPPED
        self._state.loaded_model = None

    @property
    def is_active(self) -> bool:
        return self._state.brain_status == ServiceStatus.RUNNING

    def activate(self) -> OllamaStatus:
        with self._lock:
            self._state.brain_status = ServiceStatus.STARTING
            status = self._ollama.check_status()
            self._state.ollama_connected = status.connected
            self._state.loaded_model = self._config.ollama.model if status.model_available else None
            if not status.connected:
                self._state.brain_status = ServiceStatus.UNAVAILABLE
                self._state.last_error = status.detail
                self._state.record_activity("brain", "Brain activation failed: Ollama unavailable")
                return status
            if not status.model_available:
                self._state.brain_status = ServiceStatus.ERROR
                self._state.last_error = status.detail
                self._state.record_activity("brain", f"Brain missing model: {self._config.ollama.model}")
                return status
            self._state.brain_status = ServiceStatus.RUNNING
            self._state.last_error = None
            self._state.record_activity("brain", f"Brain activated ({self._config.ollama.model})")
            return status

    def deactivate(self) -> None:
        with self._lock:
            self._cancel_event.set()
            if self._config.ollama.unload_on_disable and self._state.ollama_connected:
                self._ollama.unload_model()
            self._session.clear()
            self._state.brain_status = ServiceStatus.STOPPED
            self._state.loaded_model = None
            self._state.record_activity("brain", "Brain deactivated and session cleared")

    def cancel_current_request(self) -> None:
        self._cancel_event.set()

    def ask(
        self,
        user_prompt: str,
        *,
        on_chunk: Callable[[str], None] | None = None,
    ) -> str:
        if not self.is_active:
            raise OllamaError("Brain is OFF. Activate Brain before sending requests.")
        if not self._concurrency_sem.acquire(blocking=False):
            raise OllamaError("Brain is busy with another request (concurrency=1).")

        self._cancel_event.clear()
        try:
            sys_prompt = build_system_prompt(self._config.personality)
            messages = self._session.build_messages(sys_prompt, user_prompt)
            raw = self._ollama.chat(
                messages,
                cancel_event=self._cancel_event,
                on_chunk=on_chunk,
            )
            cleaned = clean_model_response(raw)
            self._session.add_user_message(user_prompt)
            self._session.add_assistant_message(cleaned)
            return cleaned
        except OllamaCancelledError:
            self._state.record_activity("brain", "Inference cancelled by user")
            raise
        except Exception as exc:
            self._state.last_error = str(exc)
            raise
        finally:
            self._concurrency_sem.release()

    def summarize_notification(self, event: NotificationEvent) -> str:
        prompt = build_notification_summary_prompt(
            sender=event.sender,
            app="WhatsApp" if event.is_whatsapp else event.source_app,
            body=event.body_preview or event.title,
        )
        return self.ask(prompt)

    def propose_whatsapp_reply(
        self,
        recipient: str,
        context_text: str,
        user_goal: str,
    ) -> ProposedAction:
        """Generate a draft reply and submit it as a ProposedAction to Listener."""
        prompt = build_draft_reply_prompt(recipient, context_text, user_goal)
        draft_text = self.ask(prompt)
        proposal = ProposedAction(
            action_type="whatsapp_send",
            recipient=recipient,
            message_text=draft_text,
            rationale=f"Drafted reply for {recipient}",
            source="brain",
        )
        if self._ipc_client_factory is not None:
            client = self._ipc_client_factory()
            if client is not None:
                resp = client.send("submit_proposal", proposal.model_dump(mode="json"))
                if not resp.ok:
                    raise RuntimeError(f"Listener rejected proposal: {resp.error}")
        return proposal
