"""System tray integration for Positron V2.5."""

from __future__ import annotations

from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QApplication, QMenu, QStyle, QSystemTrayIcon

from positron.app.lifecycle import PositronRuntime


class PositronTray(QSystemTrayIcon):
    def __init__(self, window, runtime: PositronRuntime, app: QApplication) -> None:
        icon = app.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        super().__init__(icon, parent=window)
        self._window = window
        self._runtime = runtime
        self._app = app
        self.setToolTip("Positron V2.5 — Local AI Secretary")

        menu = QMenu()
        show_action = QAction("Open Positron", self)
        show_action.triggered.connect(self._show_window)
        menu.addAction(show_action)

        quit_action = QAction("Quit Positron", self)
        quit_action.triggered.connect(self._quit_app)
        menu.addAction(quit_action)

        self.setContextMenu(menu)
        self.activated.connect(self._on_activated)

    def _show_window(self) -> None:
        self._window.showNormal()
        self._window.activateWindow()

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._show_window()

    def _quit_app(self) -> None:
        self._window.allow_exit()
        self._window.close()
        self._app.quit()
