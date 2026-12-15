"""Explicit user confirmation dialog for outbound actions."""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QTextEdit,
    QVBoxLayout,
)


class ApprovalDialog(QDialog):
    """Mandatory confirmation gate UI displaying exact recipient and message."""

    def __init__(self, action_type: str, recipient: str, message_text: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Positron — Explicit Action Approval Required")
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)
        warning = QLabel(
            "Review carefully before approving. Editing recipient or message "
            "requires re-binding approval to the updated values."
        )
        warning.setWordWrap(True)
        layout.addWidget(warning)

        form = QFormLayout()
        self.action_label = QLabel(action_type)
        self.recipient_edit = QLineEdit(recipient)
        self.message_edit = QTextEdit()
        self.message_edit.setPlainText(message_text)

        form.addRow("Action:", self.action_label)
        form.addRow("Recipient:", self.recipient_edit)
        form.addRow("Exact Message:", self.message_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Approve & Execute")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Reject")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def approved_recipient(self) -> str:
        return self.recipient_edit.text().strip()

    def approved_message(self) -> str:
        return self.message_edit.toPlainText().strip()
