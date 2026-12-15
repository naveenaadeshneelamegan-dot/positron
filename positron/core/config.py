"""Non-sensitive configuration management for Positron."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator


def default_config_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "Positron"
    return Path.home() / ".config" / "positron"


class OllamaConfig(BaseModel):
    base_url: str = "http://127.0.0.1:11434"
    model: str = "qwen3:8b"
    timeout_seconds: float = Field(default=120.0, ge=5.0, le=600.0)
    num_ctx: int = Field(default=2048, ge=512, le=8192)
    max_concurrency: int = Field(default=1, ge=1, le=2)
    unload_on_disable: bool = True

    @field_validator("base_url")
    @classmethod
    def validate_local_url(cls, v: str) -> str:
        stripped = v.strip().rstrip("/")
        if not (
            stripped.startswith("http://127.0.0.1")
            or stripped.startswith("http://localhost")
            or stripped.startswith("https://127.0.0.1")
            or stripped.startswith("https://localhost")
        ):
            raise ValueError("Ollama base_url must point to localhost/127.0.0.1 for local-first privacy.")
        return stripped


class VoiceConfig(BaseModel):
    enabled: bool = False
    whisper_model: str = "base"
    compute_type: str = "int8"
    input_device: int | None = None
    sample_rate: int = Field(default=16000, ge=8000, le=48000)
    tts_backend: Literal["auto", "piper", "sapi", "disabled"] = "auto"
    piper_exe: str | None = None
    piper_model: str | None = None


class HotkeyConfig(BaseModel):
    open_dashboard: str = "ctrl+alt+p"
    toggle_brain: str = "ctrl+alt+b"
    activate_voice: str = "ctrl+alt+v"


class PositronConfig(BaseModel):
    listener_autostart: bool = False
    brain_enabled_at_startup: bool = False
    whatsapp_enabled: bool = True
    personality: Literal["sukuna_inspired", "neutral"] = "sukuna_inspired"
    minimize_to_tray: bool = True
    notification_poll_interval: float = Field(default=2.0, ge=0.5, le=30.0)
    max_queue_size: int = Field(default=100, ge=10, le=1000)
    approval_ttl_seconds: float = Field(default=120.0, ge=15.0, le=600.0)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    ollama: OllamaConfig = Field(default_factory=OllamaConfig)
    voice: VoiceConfig = Field(default_factory=VoiceConfig)
    hotkeys: HotkeyConfig = Field(default_factory=HotkeyConfig)

    @field_validator("brain_enabled_at_startup")
    @classmethod
    def brain_must_default_off(cls, v: bool) -> bool:
        if v:
            raise ValueError("Brain must remain OFF at startup per Positron security policy.")
        return v


def load_config(path: Path | None = None) -> PositronConfig:
    """Load configuration from YAML, falling back to safe defaults."""
    target = path or (default_config_dir() / "config.yaml")
    if not target.exists():
        return PositronConfig()
    raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    if raw is None:
        return PositronConfig()
    if not isinstance(raw, dict):
        raise ValueError("Configuration file must contain a YAML mapping.")
    return PositronConfig.model_validate(raw)


def save_config(config: PositronConfig, path: Path | None = None) -> Path:
    """Persist non-sensitive configuration to YAML."""
    target = path or (default_config_dir() / "config.yaml")
    target.parent.mkdir(parents=True, exist_ok=True)
    data = config.model_dump(mode="json")
    target.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return target
