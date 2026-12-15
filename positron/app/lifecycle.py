"""Coordinated lifecycle for Listener, Brain, Voice, WhatsApp, and cleanup."""

from __future__ import annotations

import logging

from positron.brain.service import BrainService
from positron.core.config import PositronConfig, load_config
from positron.core.state import EphemeralSessionStore, SystemState
from positron.ipc.transport import LocalIPCClient
from positron.listener.providers.base import NotificationProvider
from positron.listener.service import ListenerService
from positron.voice.recorder import VoiceRecorder
from positron.voice.synthesis import SpeechSynthesizer
from positron.voice.transcription import WhisperTranscriber
from positron.whatsapp.integration import WhatsAppIntegration

logger = logging.getLogger("positron.lifecycle")


class PositronRuntime:
    """Owns all Positron subsystems with explicit start/stop and clean shutdown."""

    def __init__(
        self,
        config: PositronConfig | None = None,
        notification_provider: NotificationProvider | None = None,
    ) -> None:
        self.config = config or load_config()
        self.state = SystemState()
        self.session_store = EphemeralSessionStore()

        self.listener = ListenerService(
            config=self.config,
            state=self.state,
            session_store=self.session_store,
            provider=notification_provider,
        )
        self.brain = BrainService(
            config=self.config,
            state=self.state,
            session_store=self.session_store,
            ipc_client_factory=self._make_ipc_client,
        )
        self.recorder = VoiceRecorder(
            sample_rate=self.config.voice.sample_rate,
            device_index=self.config.voice.input_device,
        )
        self.transcriber = WhisperTranscriber(
            model_size=self.config.voice.whisper_model,
            compute_type=self.config.voice.compute_type,
        )
        self.synthesizer = SpeechSynthesizer(self.config.voice)
        self.whatsapp = WhatsAppIntegration(action_gate=self.listener.action_gate)

    def _make_ipc_client(self) -> LocalIPCClient | None:
        if not self.listener.is_running:
            return None
        return LocalIPCClient(port=self.listener.ipc_port, token=self.listener.ipc_token)

    def start_core(self) -> None:
        """Start Listener (Brain stays OFF by default)."""
        self.listener.start()

    def shutdown(self) -> None:
        """Cleanly stop Brain, Voice, Listener, and wipe ephemeral memory."""
        logger.info("Shutting down Positron runtime...")
        try:
            self.recorder.cancel()
        except Exception:
            pass
        try:
            self.brain.deactivate()
        except Exception as exc:
            logger.warning("Brain deactivation error during shutdown: %s", exc)
        try:
            self.listener.stop()
        except Exception as exc:
            logger.warning("Listener stop error during shutdown: %s", exc)
        self.session_store.clear()
