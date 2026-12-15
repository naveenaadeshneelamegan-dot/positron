"""Local speech-to-text transcription using Faster-Whisper (CPU)."""

from __future__ import annotations

import threading
from typing import Any

import numpy as np


class TranscriptionError(RuntimeError):
    """Raised when local transcription fails."""


class WhisperTranscriber:
    """Lazy-loading Faster-Whisper CPU transcriber."""

    def __init__(
        self,
        model_size: str = "base",
        compute_type: str = "int8",
        model_factory: Any = None,
    ) -> None:
        self._model_size = model_size
        self._compute_type = compute_type
        self._model_factory = model_factory
        self._model: Any = None
        self._lock = threading.RLock()

    def _ensure_model(self) -> Any:
        with self._lock:
            if self._model is not None:
                return self._model
            if self._model_factory is not None:
                self._model = self._model_factory(
                    self._model_size, device="cpu", compute_type=self._compute_type
                )
                return self._model
            try:
                from faster_whisper import WhisperModel

                self._model = WhisperModel(
                    self._model_size,
                    device="cpu",
                    compute_type=self._compute_type,
                )
                return self._model
            except Exception as exc:
                raise TranscriptionError(f"Failed to load Faster-Whisper: {exc}") from exc

    def transcribe(
        self,
        audio: np.ndarray,
        *,
        cancel_event: threading.Event | None = None,
    ) -> str:
        if audio.size == 0:
            return ""
        if cancel_event is not None and cancel_event.is_set():
            return ""
        model = self._ensure_model()
        try:
            segments, _info = model.transcribe(audio, vad_filter=True)
            parts: list[str] = []
            for seg in segments:
                if cancel_event is not None and cancel_event.is_set():
                    break
                text = getattr(seg, "text", "").strip()
                if text:
                    parts.append(text)
            return " ".join(parts).strip()
        except Exception as exc:
            raise TranscriptionError(f"Transcription failed: {exc}") from exc
