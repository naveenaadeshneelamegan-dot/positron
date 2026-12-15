"""Voice & WhatsApp unit tests (TEST 018-021)."""

from __future__ import annotations

import numpy as np
import pytest

from positron.core.config import VoiceConfig
from positron.core.events import DeliveryStatus
from positron.listener.action_gate import ActionGate
from positron.voice.recorder import MicrophoneUnavailableError, VoiceRecorder
from positron.voice.synthesis import SpeechSynthesizer
from positron.voice.transcription import WhisperTranscriber
from positron.whatsapp.drafts import WhatsAppDraft


def test_018_microphone_unavailable_handled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(VoiceRecorder, "list_input_devices", staticmethod(lambda: []))
    rec = VoiceRecorder()
    with pytest.raises(MicrophoneUnavailableError):
        rec.start()


def test_019_audio_transcription_pipeline_with_fixture() -> None:
    class _Seg:
        def __init__(self, text: str) -> None:
            self.text = text

    class _FakeModel:
        def transcribe(self, audio, vad_filter=True):
            assert isinstance(audio, np.ndarray)
            return [_Seg("Hello"), _Seg("Positron")], None

    transcriber = WhisperTranscriber(model_factory=lambda *a, **kw: _FakeModel())
    audio = np.ones((1600,), dtype=np.float32) * 0.1
    assert transcriber.transcribe(audio) == "Hello Positron"


def test_020_tts_failure_does_not_crash() -> None:
    synth = SpeechSynthesizer(VoiceConfig(tts_backend="piper", piper_exe="nonexistent_piper_bin"))
    assert synth.active_backend() == "unavailable"
    assert synth.speak("Hello") is False


def test_021_whatsapp_draft_creation_and_edit() -> None:
    draft = WhatsAppDraft.create("Alice", "On my way")
    assert draft.status == DeliveryStatus.DRAFT_CREATED
    assert draft.approval_id is None
    draft.edit(message_text="Be there in 5")
    assert draft.message_text == "Be there in 5"
    assert draft.approval_id is None
    assert ActionGate() is not None
