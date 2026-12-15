"""Main PyQt6 desktop dashboard for Positron V2.5."""

from __future__ import annotations

import datetime
import threading

import numpy as np
from PyQt6.QtCore import QObject, QThread, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from positron.app.lifecycle import PositronRuntime
from positron.core.events import ServiceStatus
from positron.ui.dialogs import ApprovalDialog
from positron.ui.settings import SettingsDialog
from positron.whatsapp.approval import approve_draft, submit_draft_for_approval
from positron.whatsapp.drafts import WhatsAppDraft


class _BrainWorker(QObject):
    finished = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, runtime: PositronRuntime, prompt: str) -> None:
        super().__init__()
        self._runtime = runtime
        self._prompt = prompt

    def run(self) -> None:
        try:
            reply = self._runtime.brain.ask(self._prompt)
            self.finished.emit(reply)
        except Exception as exc:
            self.failed.emit(str(exc))


class _TranscribeWorker(QObject):
    finished = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(
        self,
        runtime: PositronRuntime,
        audio: np.ndarray,
        cancel_event: threading.Event,
    ) -> None:
        super().__init__()
        self._runtime = runtime
        self._audio = audio
        self._cancel_event = cancel_event

    def run(self) -> None:
        try:
            text = self._runtime.transcriber.transcribe(
                self._audio, cancel_event=self._cancel_event
            )
            self.finished.emit(text)
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            self._audio = np.zeros((0,), dtype=np.float32)


class _TtsWorker(QObject):
    finished = pyqtSignal(bool)
    failed = pyqtSignal(str)

    def __init__(self, runtime: PositronRuntime, text: str) -> None:
        super().__init__()
        self._runtime = runtime
        self._text = text

    def run(self) -> None:
        try:
            ok = self._runtime.synthesizer.speak(self._text)
            self.finished.emit(bool(ok))
        except Exception as exc:
            self.failed.emit(str(exc))


class PositronMainWindow(QMainWindow):
    def __init__(self, runtime: PositronRuntime) -> None:
        super().__init__()
        self.runtime = runtime
        self._tray = None
        self._force_exit = False
        self._worker_thread: QThread | None = None
        self._worker: _BrainWorker | None = None
        self._stt_thread: QThread | None = None
        self._stt_worker: _TranscribeWorker | None = None
        self._tts_thread: QThread | None = None
        self._tts_worker: _TtsWorker | None = None
        self._voice_cancel_event = threading.Event()
        self._pending_speak_reply = False
        self._stt_active = False
        self._brain_active = False
        self._tts_active = False
        self._voice_phase = "idle"  # idle | recording | transcribing | speaking

        self.setWindowTitle("Positron V2.5 — Local AI Secretary")
        self.setMinimumSize(820, 620)
        self._build_ui()
        self.refresh_status()

        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self.refresh_status)
        self._poll_timer.start(1000)

    def attach_tray(self, tray) -> None:
        self._tray = tray

    def allow_exit(self) -> None:
        self._force_exit = True

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        main_layout = QVBoxLayout(root)

        # Status & Controls
        status_box = QGroupBox("Subsystem Status & Controls")
        grid = QGridLayout(status_box)

        self.listener_label = QLabel("STOPPED")
        self.listener_btn = QPushButton("Toggle Listener")
        self.listener_btn.clicked.connect(self._toggle_listener)

        self.brain_label = QLabel("STOPPED (OFF by default)")
        self.brain_btn = QPushButton("Toggle Brain")
        self.brain_btn.clicked.connect(self._toggle_brain)

        self.ollama_label = QLabel("Disconnected")
        self.model_label = QLabel("None")
        self.notif_label = QLabel("Uninitialized")
        self.voice_label = QLabel("Idle")
        self.whatsapp_label = QLabel("Mode A (Notifications)")

        self.voice_btn = QPushButton("Start Voice")
        self.voice_btn.clicked.connect(self._toggle_voice)

        self.settings_btn = QPushButton("Settings")
        self.settings_btn.clicked.connect(self._open_settings)

        grid.addWidget(QLabel("Listener:"), 0, 0)
        grid.addWidget(self.listener_label, 0, 1)
        grid.addWidget(self.listener_btn, 0, 2)

        grid.addWidget(QLabel("Brain:"), 1, 0)
        grid.addWidget(self.brain_label, 1, 1)
        grid.addWidget(self.brain_btn, 1, 2)

        grid.addWidget(QLabel("Ollama:"), 2, 0)
        grid.addWidget(self.ollama_label, 2, 1)
        grid.addWidget(QLabel("Model:"), 2, 2)
        grid.addWidget(self.model_label, 2, 3)

        grid.addWidget(QLabel("Notifications:"), 3, 0)
        grid.addWidget(self.notif_label, 3, 1)
        grid.addWidget(QLabel("WhatsApp:"), 3, 2)
        grid.addWidget(self.whatsapp_label, 3, 3)

        grid.addWidget(QLabel("Voice:"), 4, 0)
        grid.addWidget(self.voice_label, 4, 1)
        grid.addWidget(self.voice_btn, 4, 2)
        grid.addWidget(self.settings_btn, 4, 3)
        main_layout.addWidget(status_box)

        # Assistant Interaction
        chat_box = QGroupBox("Assistant (Requires Brain ON)")
        chat_layout = QVBoxLayout(chat_box)
        self.chat_output = QTextEdit()
        self.chat_output.setReadOnly(True)
        chat_layout.addWidget(self.chat_output)

        input_row = QHBoxLayout()
        self.prompt_input = QLineEdit()
        self.prompt_input.setPlaceholderText("Ask Positron...")
        self.prompt_input.returnPressed.connect(self._send_prompt)
        self.send_btn = QPushButton("Send")
        self.send_btn.clicked.connect(self._send_prompt)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel_prompt)
        input_row.addWidget(self.prompt_input)
        input_row.addWidget(self.send_btn)
        input_row.addWidget(self.cancel_btn)
        chat_layout.addLayout(input_row)
        main_layout.addWidget(chat_box)

        # WhatsApp Draft & Explicit Approval
        wa_box = QGroupBox("WhatsApp Mode C (Draft -> Explicit Approval -> Send/Clipboard)")
        wa_layout = QHBoxLayout(wa_box)
        self.wa_recipient = QLineEdit()
        self.wa_recipient.setPlaceholderText("Recipient")
        self.wa_message = QLineEdit()
        self.wa_message.setPlaceholderText("Message text")
        self.wa_send_btn = QPushButton("Review & Approve")
        self.wa_send_btn.clicked.connect(self._review_whatsapp_draft)
        wa_layout.addWidget(self.wa_recipient)
        wa_layout.addWidget(self.wa_message)
        wa_layout.addWidget(self.wa_send_btn)
        main_layout.addWidget(wa_box)

        # Activity & Errors
        act_box = QGroupBox("Recent Non-Sensitive Activity")
        act_layout = QVBoxLayout(act_box)
        self.activity_list = QListWidget()
        self.error_label = QLabel("")
        self.error_label.setStyleSheet("color: #c0392b;")
        act_layout.addWidget(self.activity_list)
        act_layout.addWidget(self.error_label)
        main_layout.addWidget(act_box)

    def refresh_status(self) -> None:
        st = self.runtime.state
        self.listener_label.setText(st.listener_status.value.upper())
        self.listener_btn.setText(
            "Stop Listener" if st.listener_status == ServiceStatus.RUNNING else "Start Listener"
        )
        self.brain_label.setText(st.brain_status.value.upper())
        self.brain_btn.setText(
            "Turn Brain OFF" if st.brain_status == ServiceStatus.RUNNING else "Turn Brain ON"
        )
        self.ollama_label.setText("Connected" if st.ollama_connected else "Disconnected")
        self.model_label.setText(st.loaded_model or "None")
        cap_tag = "verified" if st.notification_capture_verified else "unverified/limited"
        self.notif_label.setText(f"{st.notification_provider} ({cap_tag})")
        self.voice_label.setText(self._voice_status_text())
        self.error_label.setText(f"Error: {st.last_error}" if st.last_error else "")

        self.activity_list.clear()
        for entry in list(st.recent_activity)[-15:]:
            ts = datetime.datetime.fromtimestamp(entry.timestamp).strftime("%H:%M:%S")
            self.activity_list.addItem(f"[{ts}] ({entry.category}) {entry.summary}")

    def _toggle_listener(self) -> None:
        if self.runtime.listener.is_running:
            self.runtime.listener.stop()
        else:
            self.runtime.listener.start()
        self.refresh_status()

    def _toggle_brain(self) -> None:
        if self.runtime.brain.is_active:
            self.runtime.brain.deactivate()
        else:
            status = self.runtime.brain.activate()
            if not status.connected or not status.model_available:
                QMessageBox.warning(self, "Brain Activation", status.detail)
        self.refresh_status()

    def _voice_status_text(self) -> str:
        if self.runtime.recorder.is_recording:
            return "Recording..."
        if self._voice_phase == "transcribing":
            return "Transcribing..."
        if self._voice_phase == "speaking":
            return "Speaking..."
        return self.runtime.state.voice_status.value.upper()

    def _is_brain_busy(self) -> bool:
        return self._brain_active

    def _is_stt_busy(self) -> bool:
        return self._stt_active

    def _is_tts_busy(self) -> bool:
        return self._tts_active

    def _sync_voice_controls(self) -> None:
        if self.runtime.recorder.is_recording:
            self.voice_btn.setText("Stop & Transcribe")
            self.voice_btn.setEnabled(True)
        elif self._is_stt_busy() or self._is_brain_busy() or self._is_tts_busy():
            self.voice_btn.setEnabled(False)
            if self._voice_phase == "transcribing":
                self.voice_btn.setText("Transcribing...")
            elif self._voice_phase == "speaking":
                self.voice_btn.setText("Speaking...")
            else:
                self.voice_btn.setText("Busy...")
        else:
            self._voice_phase = "idle"
            self.voice_btn.setText("Start Voice")
            self.voice_btn.setEnabled(True)

    def _toggle_voice(self) -> None:
        if self.runtime.recorder.is_recording:
            audio = self.runtime.recorder.stop()
            if audio.size == 0:
                self._voice_phase = "idle"
                self._sync_voice_controls()
                self.refresh_status()
                return
            self._start_transcription(audio)
        else:
            if self._is_stt_busy() or self._is_brain_busy() or self._is_tts_busy():
                return
            try:
                self._voice_cancel_event.clear()
                self.runtime.recorder.start()
                self._voice_phase = "recording"
                self.runtime.state.voice_status = ServiceStatus.RUNNING
                self._sync_voice_controls()
            except Exception as exc:
                self._voice_phase = "idle"
                self.runtime.state.voice_status = ServiceStatus.ERROR
                self.runtime.state.last_error = str(exc)
                QMessageBox.warning(self, "Voice Unavailable", str(exc))
        self.refresh_status()

    def _start_transcription(self, audio: np.ndarray) -> None:
        self._voice_cancel_event.clear()
        self._stt_active = True
        self._voice_phase = "transcribing"
        self.cancel_btn.setEnabled(True)
        self._sync_voice_controls()

        self._stt_thread = QThread(self)
        self._stt_worker = _TranscribeWorker(self.runtime, audio, self._voice_cancel_event)
        self._stt_worker.moveToThread(self._stt_thread)
        self._stt_thread.started.connect(self._stt_worker.run)
        self._stt_worker.finished.connect(self._on_transcription_ready)
        self._stt_worker.failed.connect(self._on_transcription_error)
        self._stt_worker.finished.connect(self._stt_thread.quit)
        self._stt_worker.failed.connect(self._stt_thread.quit)
        self._stt_thread.finished.connect(self._on_stt_thread_finished)
        self._stt_thread.start()

    def _on_stt_thread_finished(self) -> None:
        self._sync_voice_controls()
        if not self._is_brain_busy() and not self._is_tts_busy():
            self.cancel_btn.setEnabled(False)
        self.refresh_status()

    def _on_transcription_ready(self, text: str) -> None:
        self._stt_active = False
        cleaned = (text or "").strip()
        self._voice_phase = "idle"
        if self._voice_cancel_event.is_set():
            self._sync_voice_controls()
            self.refresh_status()
            return
        if not cleaned:
            self.runtime.state.record_activity("voice", "Voice transcription produced empty text")
            self._sync_voice_controls()
            self.refresh_status()
            return

        if not self.runtime.brain.is_active:
            self.prompt_input.setText(cleaned)
            self._sync_voice_controls()
            self.refresh_status()
            QMessageBox.information(self, "Brain OFF", "Turn Brain ON first to send requests.")
            return

        self.prompt_input.setText(cleaned)
        self._submit_prompt(cleaned, speak_reply=True)

    def _on_transcription_error(self, err: str) -> None:
        self._stt_active = False
        self._voice_phase = "idle"
        self.runtime.state.last_error = err
        self.chat_output.append(f"[Voice Error]: {err}")
        self._sync_voice_controls()
        self.refresh_status()

    def _send_prompt(self) -> None:
        prompt = self.prompt_input.text().strip()
        self._submit_prompt(prompt, speak_reply=False)

    def _submit_prompt(self, prompt: str, *, speak_reply: bool) -> None:
        prompt = prompt.strip()
        if not prompt:
            return
        if not self.runtime.brain.is_active:
            QMessageBox.information(self, "Brain OFF", "Turn Brain ON first to send requests.")
            return
        if self._is_brain_busy():
            return

        self._pending_speak_reply = speak_reply
        self._brain_active = True
        self.prompt_input.clear()
        self.chat_output.append(f"You: {prompt}")
        self.send_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self._sync_voice_controls()

        self._worker_thread = QThread(self)
        self._worker = _BrainWorker(self.runtime, prompt)
        self._worker.moveToThread(self._worker_thread)
        self._worker_thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_brain_reply)
        self._worker.failed.connect(self._on_brain_error)
        self._worker.finished.connect(self._worker_thread.quit)
        self._worker.failed.connect(self._worker_thread.quit)
        self._worker_thread.finished.connect(self._on_brain_thread_finished)
        self._worker_thread.start()

    def _on_brain_thread_finished(self) -> None:
        self._sync_voice_controls()
        self.refresh_status()

    def _cancel_prompt(self) -> None:
        self._pending_speak_reply = False
        self._voice_cancel_event.set()
        self.runtime.brain.cancel_current_request()
        self.runtime.synthesizer.cancel()
        if self.runtime.recorder.is_recording:
            self.runtime.recorder.cancel()
        self._voice_phase = "idle"
        self._sync_voice_controls()
        self.refresh_status()

    def _on_brain_reply(self, reply: str) -> None:
        self._brain_active = False
        self.chat_output.append(f"Positron: {reply}")
        self.send_btn.setEnabled(True)
        should_speak = self._pending_speak_reply and not self._voice_cancel_event.is_set()
        self._pending_speak_reply = False
        if should_speak:
            self._start_tts(reply)
        else:
            self.cancel_btn.setEnabled(False)
            self._sync_voice_controls()
        self.refresh_status()

    def _on_brain_error(self, err: str) -> None:
        self._brain_active = False
        self._pending_speak_reply = False
        self.chat_output.append(f"[Brain Error]: {err}")
        self.send_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self._sync_voice_controls()
        self.refresh_status()

    def _start_tts(self, text: str) -> None:
        if self._is_tts_busy():
            return
        self._tts_active = True
        self._voice_phase = "speaking"
        self.cancel_btn.setEnabled(True)
        self._sync_voice_controls()

        self._tts_thread = QThread(self)
        self._tts_worker = _TtsWorker(self.runtime, text)
        self._tts_worker.moveToThread(self._tts_thread)
        self._tts_thread.started.connect(self._tts_worker.run)
        self._tts_worker.finished.connect(self._on_tts_finished)
        self._tts_worker.failed.connect(self._on_tts_error)
        self._tts_worker.finished.connect(self._tts_thread.quit)
        self._tts_worker.failed.connect(self._tts_thread.quit)
        self._tts_thread.finished.connect(self._on_tts_thread_finished)
        self._tts_thread.start()

    def _on_tts_finished(self, ok: bool) -> None:
        self._tts_active = False
        self._voice_phase = "idle"
        if not ok and self.runtime.synthesizer.active_backend() not in ("disabled", "unavailable"):
            self.runtime.state.record_activity("voice", "TTS playback did not complete")
        self.cancel_btn.setEnabled(False)
        self._sync_voice_controls()
        self.refresh_status()

    def _on_tts_error(self, err: str) -> None:
        self._tts_active = False
        self._voice_phase = "idle"
        self.runtime.state.last_error = f"TTS error: {err}"
        self.cancel_btn.setEnabled(False)
        self._sync_voice_controls()
        self.refresh_status()

    def _on_tts_thread_finished(self) -> None:
        self._voice_phase = "idle"
        self.cancel_btn.setEnabled(False)
        self._sync_voice_controls()
        self.refresh_status()

    def _review_whatsapp_draft(self) -> None:
        recipient = self.wa_recipient.text().strip()
        message = self.wa_message.text().strip()
        try:
            draft = WhatsAppDraft.create(recipient, message)
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid Draft", str(exc))
            return

        dlg = ApprovalDialog("whatsapp_send", draft.recipient, draft.message_text, parent=self)
        if dlg.exec() != ApprovalDialog.DialogCode.Accepted:
            return

        # Re-bind if user edited inside dialog
        draft.edit(recipient=dlg.approved_recipient(), message_text=dlg.approved_message())
        proposal = submit_draft_for_approval(self.runtime.listener.action_gate, draft)
        approve_draft(self.runtime.listener.action_gate, draft, proposal.proposal_id)
        status = self.runtime.whatsapp.execute_send_mode_c(draft)
        QMessageBox.information(
            self,
            "WhatsApp Action Result",
            f"Status: {status.value}\n{draft.status_detail}",
        )
        self.refresh_status()

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.runtime.config, parent=self)
        dlg.exec()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        if not self._force_exit and self.runtime.config.minimize_to_tray and self._tray is not None:
            event.ignore()
            self.hide()
            return
        self._poll_timer.stop()
        self._cancel_prompt()
        for thread in (self._stt_thread, self._worker_thread, self._tts_thread):
            if thread is not None and thread.isRunning():
                thread.quit()
                thread.wait(1500)
        app = QApplication.instance()
        if app is not None:
            app.quit()
        super().closeEvent(event)
