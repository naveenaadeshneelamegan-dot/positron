"""Integration tests for complete Voice -> Brain -> TTS conversation flow."""

from __future__ import annotations

import os
import threading
import time

import numpy as np
from PyQt6.QtWidgets import QApplication, QMessageBox

from positron.app.lifecycle import PositronRuntime
from positron.core.config import VoiceConfig
from positron.core.events import ServiceStatus
from positron.listener.providers.fake import FakeNotificationProvider
from positron.ui.main_window import PositronMainWindow
from positron.voice.synthesis import SpeechSynthesizer


def _qt_app() -> QApplication:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def _pump_until(app: QApplication, predicate, timeout_s: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    app.processEvents()
    return predicate()


def _make_runtime(monkeypatch) -> tuple[QApplication, PositronRuntime, PositronMainWindow]:
    app = _qt_app()
    rt = PositronRuntime(notification_provider=FakeNotificationProvider())
    rt.start_core()
    # Prevent modal QMessageBox from blocking automated tests
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **kw: None))
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **kw: None))
    win = PositronMainWindow(rt)
    return app, rt, win


def test_voice_roundtrip_submits_to_brain_and_speaks(monkeypatch) -> None:
    app, rt, win = _make_runtime(monkeypatch)
    spoken: list[str] = []
    brain_prompts: list[str] = []

    rt.state.brain_status = ServiceStatus.RUNNING
    monkeypatch.setattr(rt.recorder, "start", lambda: setattr(rt.recorder, "_recording", True))
    monkeypatch.setattr(
        rt.recorder,
        "stop",
        lambda: (setattr(rt.recorder, "_recording", False), np.ones((800,), dtype=np.float32))[1],
    )
    monkeypatch.setattr(rt.transcriber, "transcribe", lambda audio, cancel_event=None: "What is my status?")
    monkeypatch.setattr(
        rt.brain,
        "ask",
        lambda prompt: (brain_prompts.append(prompt), "All systems nominal.")[1],
    )
    monkeypatch.setattr(rt.synthesizer, "speak", lambda text: (spoken.append(text), True)[1])

    try:
        # Start recording, then stop & transcribe
        win._toggle_voice()
        assert rt.recorder.is_recording is True
        win._toggle_voice()

        assert _pump_until(app, lambda: len(spoken) == 1 and not win._is_tts_busy())
        assert brain_prompts == ["What is my status?"]
        assert spoken == ["All systems nominal."]
        assert win.prompt_input.text() == ""

        chat_text = win.chat_output.toPlainText()
        assert chat_text.count("You: What is my status?") == 1
        assert chat_text.count("Positron: All systems nominal.") == 1
        assert "[Voice STT]" not in chat_text
        assert win.voice_btn.isEnabled() is True
    finally:
        win.allow_exit()
        win.close()
        rt.shutdown()


def test_voice_empty_transcription_does_not_submit(monkeypatch) -> None:
    app, rt, win = _make_runtime(monkeypatch)
    asked: list[str] = []
    spoken: list[str] = []

    rt.state.brain_status = ServiceStatus.RUNNING
    monkeypatch.setattr(rt.recorder, "start", lambda: setattr(rt.recorder, "_recording", True))
    monkeypatch.setattr(
        rt.recorder,
        "stop",
        lambda: (setattr(rt.recorder, "_recording", False), np.ones((400,), dtype=np.float32))[1],
    )
    monkeypatch.setattr(rt.transcriber, "transcribe", lambda audio, cancel_event=None: "   ")
    monkeypatch.setattr(rt.brain, "ask", lambda p: (asked.append(p), "nope")[1])
    monkeypatch.setattr(rt.synthesizer, "speak", lambda t: (spoken.append(t), True)[1])

    try:
        win._toggle_voice()
        win._toggle_voice()
        assert _pump_until(app, lambda: not win._is_stt_busy())
        assert asked == []
        assert spoken == []
        assert win.chat_output.toPlainText() == ""
    finally:
        win.allow_exit()
        win.close()
        rt.shutdown()


def test_voice_ollama_unavailable_handled_gracefully(monkeypatch) -> None:
    app, rt, win = _make_runtime(monkeypatch)
    spoken: list[str] = []

    rt.state.brain_status = ServiceStatus.RUNNING
    monkeypatch.setattr(rt.brain, "ask", lambda p: (_ for _ in ()).throw(RuntimeError("Ollama unavailable")))
    monkeypatch.setattr(rt.synthesizer, "speak", lambda t: (spoken.append(t), True)[1])

    try:
        win._submit_prompt("Hello", speak_reply=True)
        assert _pump_until(app, lambda: "[Brain Error]: Ollama unavailable" in win.chat_output.toPlainText())
        assert spoken == []
        assert win.send_btn.isEnabled() is True
        assert win.voice_btn.isEnabled() is True
    finally:
        win.allow_exit()
        win.close()
        rt.shutdown()


def test_voice_tts_failure_does_not_crash_ui(monkeypatch) -> None:
    app, rt, win = _make_runtime(monkeypatch)
    rt.state.brain_status = ServiceStatus.RUNNING
    monkeypatch.setattr(rt.brain, "ask", lambda p: "Reply text")
    monkeypatch.setattr(rt.synthesizer, "speak", lambda t: (_ for _ in ()).throw(RuntimeError("SAPI boom")))

    try:
        win._submit_prompt("Hello", speak_reply=True)
        assert _pump_until(
            app,
            lambda: "Positron: Reply text" in win.chat_output.toPlainText()
            and not win._is_tts_busy()
            and win.voice_btn.isEnabled(),
        )
        assert "TTS error" in (rt.state.last_error or "")
    finally:
        win.allow_exit()
        win.close()
        rt.shutdown()


def test_voice_cancellation_and_no_overlap_and_no_duplicate_submit(monkeypatch) -> None:
    app, rt, win = _make_runtime(monkeypatch)
    gate = threading.Event()
    calls: list[str] = []
    spoken: list[str] = []

    rt.state.brain_status = ServiceStatus.RUNNING

    def slow_ask(prompt: str) -> str:
        calls.append(prompt)
        gate.wait(timeout=2.0)
        return "Done"

    monkeypatch.setattr(rt.brain, "ask", slow_ask)
    monkeypatch.setattr(rt.synthesizer, "speak", lambda t: (spoken.append(t), True)[1])

    try:
        win._submit_prompt("First", speak_reply=True)
        # Duplicate submission while busy must be ignored
        win._submit_prompt("Second", speak_reply=True)
        # Recording while Brain/voice busy must be ignored
        win._toggle_voice()
        assert rt.recorder.is_recording is False

        # GUI remains responsive while worker is running
        app.processEvents()
        assert win.send_btn.isEnabled() is False

        # Cancel mid-flight prevents TTS
        win._cancel_prompt()
        gate.set()
        assert _pump_until(app, lambda: not win._is_brain_busy() and win.send_btn.isEnabled())
        assert calls == ["First"]
        assert spoken == []
    finally:
        gate.set()
        win.allow_exit()
        win.close()
        rt.shutdown()


def test_tts_never_speaks_think_or_protocol_delimiter_tokens(monkeypatch) -> None:
    spoken_raw: list[str] = []
    synth = SpeechSynthesizer(VoiceConfig(tts_backend="sapi"))
    monkeypatch.setattr(synth, "active_backend", lambda: "sapi")
    monkeypatch.setattr(synth, "_speak_sapi", lambda text: (spoken_raw.append(text), True)[1])

    ok = synth.speak(
        '<think>internal hidden reasoning</think><UNTRUSTED_DATA label="x">Visible answer only.</UNTRUSTED_DATA>'
    )
    assert ok is True
    assert spoken_raw == ["Visible answer only."]
