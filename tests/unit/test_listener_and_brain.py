"""Listener, notifications, provider isolation, and Brain tests (TEST 004-017, 031-032, 038-039)."""

from __future__ import annotations

import json
import threading

import httpx
import pytest

from positron.brain.ollama_client import OllamaCancelledError, OllamaClient, OllamaError
from positron.brain.service import BrainService
from positron.core.config import OllamaConfig, PositronConfig
from positron.core.events import NotificationEvent, ServiceStatus
from positron.core.state import EphemeralSessionStore, SystemState
from positron.listener.providers.base import NotificationProvider, ProviderCapabilities
from positron.listener.providers.fake import FakeNotificationProvider
from positron.listener.service import ListenerService


class _FailingProvider(NotificationProvider):
    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities("failing", False, False, "always fails")

    def initialize(self) -> None:
        raise RuntimeError("init boom")

    def poll(self) -> list[NotificationEvent]:
        raise RuntimeError("poll boom")

    def close(self) -> None:
        raise RuntimeError("close boom")


def test_004_005_039_listener_start_stop_restart_cycles() -> None:
    cfg = PositronConfig()
    state = SystemState()
    store = EphemeralSessionStore()
    listener = ListenerService(cfg, state, store, provider=FakeNotificationProvider())

    for _ in range(3):
        listener.start()
        assert listener.is_running is True
        assert state.listener_status == ServiceStatus.RUNNING
        listener.stop()
        assert listener.is_running is False
        assert state.listener_status == ServiceStatus.STOPPED


def test_015_016_017_notifications_dedup_and_malformed() -> None:
    provider = FakeNotificationProvider()
    listener = ListenerService(PositronConfig(), SystemState(), EphemeralSessionStore(), provider=provider)
    listener.start()
    try:
        ev1 = NotificationEvent(source_app="WhatsApp", sender="Bob", body_preview="Hi\x00there")
        ev2 = NotificationEvent(source_app="WhatsApp", sender="Bob", body_preview="Hi\x00there")
        provider.push(ev1)
        provider.push(ev2)
        accepted = listener.poll_once()
        assert len(accepted) == 1
        assert accepted[0].body_preview == "Hithere"
        assert accepted[0].is_whatsapp is True

        # Malformed empty source_app rejected safely
        bad = NotificationEvent.model_construct(event_id="1", source_app="   ", sender="X", title="", body_preview="", timestamp=0.0, is_whatsapp=False)
        provider.push(bad)
        assert listener.poll_once() == []
    finally:
        listener.stop()


def test_038_notification_provider_failures_isolated() -> None:
    state = SystemState()
    listener = ListenerService(PositronConfig(), state, EphemeralSessionStore(), provider=_FailingProvider())
    listener.start()
    assert listener.is_running is True
    assert listener.poll_once() == []
    assert state.last_error is not None
    listener.stop()
    assert listener.is_running is False


def _mock_ollama_transport(mode: str = "ok") -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            if mode == "down":
                raise httpx.ConnectError("Connection refused", request=request)
            if mode == "missing_model":
                return httpx.Response(200, json={"models": [{"name": "llama3:8b"}]})
            return httpx.Response(200, json={"models": [{"name": "qwen3:8b"}]})
        if request.url.path == "/api/chat":
            if mode == "timeout":
                raise httpx.ReadTimeout("Timed out", request=request)
            body = (
                json.dumps({"message": {"content": "<think>secret</think>Hello!"}, "done": False})
                + "\n"
                + json.dumps({"message": {"content": " Ready."}, "done": True})
                + "\n"
            )
            return httpx.Response(200, text=body)
        if request.url.path == "/api/generate":
            return httpx.Response(200, json={"done": True})
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def test_006_007_008_009_031_brain_lifecycle_and_listener_survival() -> None:
    cfg = PositronConfig()
    state = SystemState()
    store = EphemeralSessionStore()
    listener = ListenerService(cfg, state, store, provider=FakeNotificationProvider())
    listener.start()

    client = OllamaClient(cfg.ollama, transport=_mock_ollama_transport("ok"))
    brain = BrainService(cfg, state, store, ollama_client=client)

    # TEST 007: Brain defaults OFF
    assert brain.is_active is False
    assert state.brain_status == ServiceStatus.STOPPED

    # TEST 008: Explicit activation
    st = brain.activate()
    assert st.connected is True
    assert st.model_available is True
    assert brain.is_active is True

    # TEST 012: Successful response + private <think> stripped
    reply = brain.ask("Status?")
    assert "secret" not in reply
    assert "Hello! Ready." == reply

    # TEST 009 & 031: Deactivate clears session & releases state
    brain.deactivate()
    assert brain.is_active is False
    assert state.loaded_model is None
    assert store.get_turns() == []

    # TEST 006: Listener survives Brain failure
    assert listener.is_running is True
    listener.stop()


def test_010_011_013_014_ollama_failures_and_cancellation() -> None:
    cfg = PositronConfig()
    state = SystemState()
    store = EphemeralSessionStore()

    # TEST 010: Missing Ollama
    b_down = BrainService(cfg, state, store, ollama_client=OllamaClient(cfg.ollama, transport=_mock_ollama_transport("down")))
    st_down = b_down.activate()
    assert st_down.connected is False
    assert state.brain_status == ServiceStatus.UNAVAILABLE

    # TEST 011: Missing qwen3:8b
    b_miss = BrainService(cfg, state, store, ollama_client=OllamaClient(cfg.ollama, transport=_mock_ollama_transport("missing_model")))
    st_miss = b_miss.activate()
    assert st_miss.connected is True
    assert st_miss.model_available is False

    # TEST 013: Timeout reported cleanly
    b_to = BrainService(cfg, state, store, ollama_client=OllamaClient(OllamaConfig(timeout_seconds=5.0), transport=_mock_ollama_transport("timeout")))
    b_to.activate()
    with pytest.raises(OllamaError, match="timed out"):
        b_to.ask("hi")

    # TEST 014: Cancellation
    cancel = threading.Event()
    cancel.set()
    client_ok = OllamaClient(cfg.ollama, transport=_mock_ollama_transport("ok"))
    with pytest.raises(OllamaCancelledError):
        client_ok.chat([{"role": "user", "content": "hi"}], cancel_event=cancel)
