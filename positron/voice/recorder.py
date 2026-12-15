"""In-memory microphone recorder using sounddevice (no permanent audio retention)."""

from __future__ import annotations

import threading
from dataclasses import dataclass

import numpy as np


class MicrophoneUnavailableError(RuntimeError):
    """Raised when no audio input device is available or accessible."""


@dataclass
class AudioDeviceInfo:
    index: int
    name: str
    channels: int


class VoiceRecorder:
    """Captures microphone audio into RAM only; discards on cancel or reset."""

    def __init__(self, sample_rate: int = 16000, device_index: int | None = None) -> None:
        self.sample_rate = sample_rate
        self.device_index = device_index
        self._lock = threading.RLock()
        self._chunks: list[np.ndarray] = []
        self._stream = None
        self._recording = False

    @staticmethod
    def list_input_devices() -> list[AudioDeviceInfo]:
        try:
            import sounddevice as sd

            devices = sd.query_devices()
        except Exception:
            return []
        result: list[AudioDeviceInfo] = []
        for idx, dev in enumerate(devices):
            if dev.get("max_input_channels", 0) > 0:
                result.append(
                    AudioDeviceInfo(
                        index=idx,
                        name=str(dev.get("name", f"Device {idx}")),
                        channels=int(dev.get("max_input_channels", 1)),
                    )
                )
        return result

    @property
    def is_recording(self) -> bool:
        return self._recording

    def start(self) -> None:
        with self._lock:
            if self._recording:
                return
            devices = self.list_input_devices()
            if not devices:
                raise MicrophoneUnavailableError("No microphone input devices available.")
            try:
                import sounddevice as sd

                self._chunks.clear()

                def callback(indata, frames, time_info, status) -> None:  # type: ignore[no-untyped-def]
                    if self._recording:
                        self._chunks.append(indata.copy())

                self._stream = sd.InputStream(
                    samplerate=self.sample_rate,
                    channels=1,
                    dtype="float32",
                    device=self.device_index,
                    callback=callback,
                )
                self._recording = True
                self._stream.start()
            except Exception as exc:
                self._recording = False
                self._chunks.clear()
                raise MicrophoneUnavailableError(f"Failed to start microphone: {exc}") from exc

    def stop(self) -> np.ndarray:
        with self._lock:
            self._recording = False
            if self._stream is not None:
                try:
                    self._stream.stop()
                    self._stream.close()
                finally:
                    self._stream = None
            if not self._chunks:
                return np.zeros((0,), dtype=np.float32)
            audio = np.concatenate(self._chunks, axis=0).reshape(-1)
            self._chunks.clear()
            return audio

    def cancel(self) -> None:
        with self._lock:
            self._recording = False
            if self._stream is not None:
                try:
                    self._stream.stop()
                    self._stream.close()
                finally:
                    self._stream = None
            self._chunks.clear()
