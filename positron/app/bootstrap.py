"""Desktop application entry bootstrap (PyQt6 + Windows hotkeys)."""

from __future__ import annotations

import sys

from positron.app.lifecycle import PositronRuntime
from positron.core.config import load_config
from positron.core.logging import configure_logging


def run_gui(argv: list[str] | None = None) -> int:
    from PyQt6.QtWidgets import QApplication

    from positron.ui.main_window import PositronMainWindow
    from positron.ui.tray import PositronTray

    config = load_config()
    configure_logging(config.log_level)

    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("Positron V2.5")
    app.setQuitOnLastWindowClosed(False)

    runtime = PositronRuntime(config=config)
    runtime.start_core()

    window = PositronMainWindow(runtime=runtime)
    tray = PositronTray(window=window, runtime=runtime, app=app)
    window.attach_tray(tray)
    tray.show()
    window.show()

    exit_code = app.exec()
    runtime.shutdown()
    return int(exit_code)
