"""Non-sensitive settings dialog for Positron V2.5."""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QSpinBox,
    QVBoxLayout,
)

from positron.core.config import PositronConfig, save_config


class SettingsDialog(QDialog):
    def __init__(self, config: PositronConfig, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Positron Settings")
        self.setMinimumWidth(380)
        self._config = config

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.personality_combo = QComboBox()
        self.personality_combo.addItems(["sukuna_inspired", "neutral"])
        self.personality_combo.setCurrentText(config.personality)

        self.ctx_spin = QSpinBox()
        self.ctx_spin.setRange(512, 8192)
        self.ctx_spin.setSingleStep(512)
        self.ctx_spin.setValue(config.ollama.num_ctx)

        self.tts_combo = QComboBox()
        self.tts_combo.addItems(["auto", "piper", "sapi", "disabled"])
        self.tts_combo.setCurrentText(config.voice.tts_backend)

        self.tray_check = QCheckBox("Minimize to system tray on close")
        self.tray_check.setChecked(config.minimize_to_tray)

        form.addRow("Personality:", self.personality_combo)
        form.addRow("Ollama Context (num_ctx):", self.ctx_spin)
        form.addRow("TTS Backend:", self.tts_combo)
        form.addRow("", self.tray_check)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save_and_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _save_and_accept(self) -> None:
        self._config.personality = self.personality_combo.currentText()  # type: ignore[assignment]
        self._config.ollama.num_ctx = int(self.ctx_spin.value())
        self._config.voice.tts_backend = self.tts_combo.currentText()  # type: ignore[assignment]
        self._config.minimize_to_tray = self.tray_check.isChecked()
        save_config(self._config)
        self.accept()
