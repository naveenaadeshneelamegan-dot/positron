"""Independent Listener service: notifications, IPC, and ActionGate."""

from __future__ import annotations

import logging
import threading
from typing import Callable

from positron.core.config import PositronConfig
from positron.core.events import NotificationEvent, ProposedAction, ServiceStatus
from positron.core.state import EphemeralSessionStore, SystemState
from positron.ipc.protocol import IPCRequest, IPCResponse, generate_session_token
from positron.ipc.transport import LocalIPCServer
from positron.listener.action_gate import ActionGate
from positron.listener.notifications import NotificationBuffer
from positron.listener.providers.base import NotificationProvider, ProviderCapabilities
from positron.listener.providers.windows_wpn import WindowsWpnNotificationProvider
from positron.security.privacy import sanitize_notification_for_activity

logger = logging.getLogger("positron.listener")


class ListenerService:
    """Lightweight background service that operates independently of the Brain."""

    def __init__(
        self,
        config: PositronConfig,
        state: SystemState,
        session_store: EphemeralSessionStore,
        provider: NotificationProvider | None = None,
        on_notification: Callable[[NotificationEvent], None] | None = None,
    ) -> None:
        self._config = config
        self._state = state
        self._session_store = session_store
        self._provider: NotificationProvider = provider or WindowsWpnNotificationProvider()
        self._on_notification = on_notification
        self._buffer = NotificationBuffer(max_size=config.max_queue_size)
        self.action_gate = ActionGate(ttl_seconds=config.approval_ttl_seconds)

        self._token = generate_session_token()
        self._ipc_server = LocalIPCServer(token=self._token, dispatcher=self._handle_ipc)
        self._stop_event = threading.Event()
        self._poll_thread: threading.Thread | None = None
        self._lock = threading.RLock()

    @property
    def ipc_port(self) -> int:
        return self._ipc_server.port

    @property
    def ipc_token(self) -> str:
        return self._token

    @property
    def is_running(self) -> bool:
        return self._state.listener_status == ServiceStatus.RUNNING

    def provider_capabilities(self) -> ProviderCapabilities:
        return self._provider.capabilities()

    def start(self) -> None:
        with self._lock:
            if self._state.listener_status == ServiceStatus.RUNNING:
                return
            self._state.listener_status = ServiceStatus.STARTING
            self._stop_event.clear()
            try:
                self._provider.initialize()
            except Exception as exc:
                # Isolate provider failure; Listener still starts safely
                self._state.last_error = f"Notification provider init failed: {exc}"
                logger.warning("Notification provider init error: %s", exc)

            caps = self._provider.capabilities()
            self._state.notification_provider = caps.name
            self._state.notification_capture_verified = (
                caps.is_real_windows_backend and caps.supports_third_party_body
            )
            self._ipc_server.start()
            self._poll_thread = threading.Thread(target=self._poll_loop, daemon=True)
            self._poll_thread.start()
            self._state.listener_status = ServiceStatus.RUNNING
            self._state.record_activity("listener", f"Listener started (provider: {caps.name})")

    def stop(self) -> None:
        with self._lock:
            if self._state.listener_status == ServiceStatus.STOPPED:
                return
            self._stop_event.set()
            if self._poll_thread is not None:
                self._poll_thread.join(timeout=3.0)
                self._poll_thread = None
            self._ipc_server.stop()
            try:
                self._provider.close()
            except Exception as exc:
                logger.warning("Notification provider close error: %s", exc)
            self._state.listener_status = ServiceStatus.STOPPED
            self._state.record_activity("listener", "Listener stopped")

    def restart(self) -> None:
        self.stop()
        self.start()

    def poll_once(self) -> list[NotificationEvent]:
        """Run a single safe notification poll cycle."""
        try:
            raw_events = self._provider.poll()
        except Exception as exc:
            self._state.last_error = f"Notification poll failed: {exc}"
            logger.warning("Provider poll error isolated: %s", exc)
            return []

        accepted: list[NotificationEvent] = []
        for ev in raw_events:
            try:
                stored = self._buffer.ingest(ev)
            except ValueError as exc:
                logger.warning("Rejected malformed notification: %s", exc)
                continue
            if stored is not None:
                self._session_store.add_notification(stored)
                self._state.record_activity(
                    "notification", sanitize_notification_for_activity(stored)
                )
                accepted.append(stored)
                if self._on_notification is not None:
                    self._on_notification(stored)
        return accepted

    def _poll_loop(self) -> None:
        while not self._stop_event.is_set():
            self.poll_once()
            self._stop_event.wait(self._config.notification_poll_interval)

    def _handle_ipc(self, req: IPCRequest) -> IPCResponse:
        if req.command == "ping":
            return IPCResponse(ok=True, data={"status": self._state.listener_status.value})
        if req.command == "get_status":
            return IPCResponse(
                ok=True,
                data={
                    "listener": self._state.listener_status.value,
                    "brain": self._state.brain_status.value,
                    "provider": self._state.notification_provider,
                },
            )
        if req.command == "submit_proposal":
            try:
                proposal = ProposedAction.model_validate(req.payload)
            except Exception as exc:
                return IPCResponse(ok=False, error=f"Invalid proposal: {exc}")
            self.action_gate.submit_proposal(proposal)
            self._state.record_activity(
                "proposal",
                f"Proposal {proposal.proposal_id} queued for explicit user approval",
            )
            return IPCResponse(ok=True, data={"proposal_id": proposal.proposal_id})
        if req.command == "brain_heartbeat":
            return IPCResponse(ok=True, data={"ack": True})
        if req.command == "shutdown":
            threading.Thread(target=self.stop, daemon=True).start()
            return IPCResponse(ok=True, data={"shutting_down": True})
        return IPCResponse(ok=False, error=f"Unknown command: {req.command}")
