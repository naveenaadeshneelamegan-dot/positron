"""Local text-to-speech synthesis (Piper CLI or Windows SAPI fallback)."""

from __future__ import annotations

import logging
import platform
import re
import shutil
import subprocess
import threading
from pathlib import Path

from positron.core.config import VoiceConfig

logger = logging.getLogger("positron.voice.tts")

_THINK_TAG_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_UNTRUSTED_TAG_RE = re.compile(r"</?UNTRUSTED_DATA(?:\s+[^>]*)?>", re.IGNORECASE)


class SpeechSynthesizer:
    """Best-effort local TTS. Failures are isolated and never crash the app."""

    def __init__(self, config: VoiceConfig) -> None:
        self._config = config
        self._lock = threading.RLock()
        self._cancel_event = threading.Event()

    def active_backend(self) -> str:
        if self._config.tts_backend == "disabled":
            return "disabled"
        if self._config.tts_backend in ("auto", "piper"):
            if self._piper_available():
                return "piper"
            if self._config.tts_backend == "piper":
                return "unavailable"
        if self._config.tts_backend in ("auto", "sapi") and platform.system() == "Windows":
            return "sapi"
        return "unavailable"

    def _piper_available(self) -> bool:
        exe = self._config.piper_exe or shutil.which("piper")
        model = self._config.piper_model
        return bool(exe and model and Path(model).exists())

    def cancel(self) -> None:
        """Signal any in-progress TTS playback to stop."""
        self._cancel_event.set()
        if platform.system() == "Windows":
            try:
                import sounddevice as sd

                sd.stop()
            except Exception:
                pass

    def speak(self, text: str) -> bool:
        cleaned = _THINK_TAG_RE.sub("", text or "")
        cleaned = _UNTRUSTED_TAG_RE.sub("", cleaned).strip()
        if not cleaned:
            return False
        backend = self.active_backend()
        if backend in ("disabled", "unavailable"):
            return False
        self._cancel_event.clear()
        with self._lock:
            if self._cancel_event.is_set():
                return False
            try:
                if backend == "piper":
                    return self._speak_piper(cleaned)
                if backend == "sapi":
                    return self._speak_sapi(cleaned)
            except Exception as exc:
                logger.warning("TTS synthesis failed (%s): %s", backend, exc)
                return False
        return False

    def _speak_piper(self, text: str) -> bool:
        exe = self._config.piper_exe or shutil.which("piper")
        if not exe or not self._config.piper_model:
            return False
        proc = subprocess.run(
            [exe, "--model", self._config.piper_model, "--output-raw"],
            input=text.encode("utf-8"),
            capture_output=True,
            timeout=20,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout:
            return False
        import numpy as np
        import sounddevice as sd

        samples = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
        sd.play(samples, samplerate=22050)
        sd.wait()
        return True

    def _speak_sapi(self, text: str) -> bool:
        import pythoncom  # type: ignore[import-untyped]
        import win32com.client  # type: ignore[import-untyped]

        pythoncom.CoInitialize()
        try:
            voice = win32com.client.Dispatch("SAPI.SpVoice")
            voice.Speak(text)
            return True
        finally:
            pythoncom.CoUninitialize()
