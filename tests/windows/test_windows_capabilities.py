"""Windows-specific smoke tests (marked @pytest.mark.windows)."""

from __future__ import annotations

import platform

import pytest

from positron.core.config import VoiceConfig
from positron.listener.providers.windows_wpn import WindowsWpnNotificationProvider
from positron.voice.recorder import VoiceRecorder
from positron.voice.synthesis import SpeechSynthesizer


@pytest.mark.windows
def test_windows_notification_provider_honest_init() -> None:
    if platform.system() != "Windows":
        pytest.skip("Windows-only test")
    provider = WindowsWpnNotificationProvider()
    provider.initialize()
    caps = provider.capabilities()
    assert caps.is_real_windows_backend is True
    assert caps.name == "windows_wpn_db"
    provider.close()


@pytest.mark.windows
def test_windows_audio_and_sapi_backend_detection() -> None:
    if platform.system() != "Windows":
        pytest.skip("Windows-only test")
    devices = VoiceRecorder.list_input_devices()
    assert isinstance(devices, list)
    synth = SpeechSynthesizer(VoiceConfig(tts_backend="sapi"))
    assert synth.active_backend() == "sapi"
