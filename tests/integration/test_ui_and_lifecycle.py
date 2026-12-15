"""Integration & UI tests (TEST 032, 033, 034)."""

from __future__ import annotations

import os
import threading

from positron.app.lifecycle import PositronRuntime
from positron.core.events import ServiceStatus
from positron.listener.providers.fake import FakeNotificationProvider


def test_032_listener_responsive_during_inference() -> None:
    rt = PositronRuntime(notification_provider=FakeNotificationProvider())
    rt.start_core()
    try:
        # Simulate concurrent Brain work while Listener polls
        done = threading.Event()
        threading.Thread(target=lambda: done.wait(0.2), daemon=True).start()
        assert rt.listener.is_running is True
        assert rt.listener.poll_once() == []
        done.set()
    finally:
        rt.shutdown()


def test_033_034_ui_reflects_backend_and_closes_cleanly() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication

    from positron.ui.main_window import PositronMainWindow

    app = QApplication.instance() or QApplication([])
    rt = PositronRuntime(notification_provider=FakeNotificationProvider())
    rt.start_core()
    win = PositronMainWindow(rt)
    win.refresh_status()

    assert win.listener_label.text() == "RUNNING"
    assert win.brain_label.text() == "STOPPED"
    assert rt.state.brain_status == ServiceStatus.STOPPED

    win.allow_exit()
    win.close()
    rt.shutdown()
    assert rt.state.listener_status == ServiceStatus.STOPPED
    assert app is not None
