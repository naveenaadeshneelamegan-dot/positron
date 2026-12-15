"""Core, config, preflight, benchmark, and lifecycle unit tests (TEST 001-003, 030, 035-037)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from positron.app.lifecycle import PositronRuntime
from positron.core.config import PositronConfig, load_config, save_config
from positron.core.events import NotificationEvent, ServiceStatus
from positron.core.state import EphemeralSessionStore
from positron.listener.providers.fake import FakeNotificationProvider
from scripts.benchmark import format_text_report, run_benchmark
from scripts.preflight import run_preflight


def test_001_application_imports() -> None:
    import positron
    import positron.__main__
    import positron.app.bootstrap

    assert positron.__version__ == "2.5.0"


def test_002_config_loads_defaults_and_persists(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.yaml"
    cfg = load_config(cfg_path)
    assert cfg.brain_enabled_at_startup is False
    assert cfg.ollama.model == "qwen3:8b"
    save_config(cfg, cfg_path)
    reloaded = load_config(cfg_path)
    assert reloaded.personality == cfg.personality


def test_003_invalid_config_rejected(tmp_path: Path) -> None:
    cfg_path = tmp_path / "bad.yaml"
    cfg_path.write_text("brain_enabled_at_startup: true\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Brain must remain OFF"):
        load_config(cfg_path)

    cfg_path.write_text("ollama:\n  base_url: http://evil.example.com:11434\n", encoding="utf-8")
    with pytest.raises(ValueError, match="localhost"):
        load_config(cfg_path)


def test_030_session_memory_cleared_on_shutdown() -> None:
    store = EphemeralSessionStore()
    store.add_notification(NotificationEvent(source_app="WhatsApp", sender="Alice", body_preview="secret"))
    store.add_turn("user", "hello")
    rt = PositronRuntime(notification_provider=FakeNotificationProvider())
    rt.session_store.add_turn("user", "private turn")
    rt.start_core()
    rt.shutdown()
    assert rt.session_store.get_turns() == []
    assert rt.session_store.list_notifications() == []
    assert rt.state.listener_status == ServiceStatus.STOPPED
    assert rt.state.brain_status == ServiceStatus.STOPPED


def test_035_missing_optional_integrations_do_not_prevent_startup() -> None:
    cfg = PositronConfig()
    cfg.voice.tts_backend = "disabled"
    rt = PositronRuntime(config=cfg, notification_provider=FakeNotificationProvider())
    rt.start_core()
    assert rt.listener.is_running is True
    assert rt.brain.is_active is False
    rt.shutdown()


def test_036_preflight_produces_valid_json() -> None:
    report = run_preflight(base_url="http://127.0.0.1:59999", model_name="qwen3:8b")
    encoded = json.dumps(report)
    decoded = json.loads(encoded)
    assert "overall_ready" in decoded
    assert isinstance(decoded["checks"], list)


def test_037_benchmark_distinguishes_measured_and_unavailable() -> None:
    report = run_benchmark(base_url="http://127.0.0.1:59999", model="qwen3:8b")
    assert report["ollama"]["status"] == "UNAVAILABLE"
    assert report["ollama"]["tokens_per_sec"] is None
    assert "NOT_ASSUMED" in report["system"]["gpu_acceleration"]
    text = format_text_report(report)
    assert "UNAVAILABLE" in text
