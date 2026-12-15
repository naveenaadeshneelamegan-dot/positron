"""Real Ollama HTTP API client with streaming, cancellation, and unload support."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from typing import Callable

import httpx

from positron.core.config import OllamaConfig


class OllamaError(RuntimeError):
    """Raised when Ollama is unreachable, missing a model, or returns an error."""


class OllamaCancelledError(OllamaError):
    """Raised when an in-flight inference request is cancelled."""


@dataclass
class OllamaStatus:
    connected: bool
    model_available: bool
    available_models: list[str]
    detail: str


class OllamaClient:
    def __init__(self, config: OllamaConfig, transport: httpx.BaseTransport | None = None) -> None:
        self._config = config
        self._transport = transport

    def _client(self, timeout: float) -> httpx.Client:
        return httpx.Client(
            base_url=self._config.base_url,
            timeout=timeout,
            transport=self._transport,
        )

    def check_status(self) -> OllamaStatus:
        try:
            with self._client(timeout=3.0) as client:
                resp = client.get("/api/tags")
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            return OllamaStatus(
                connected=False,
                model_available=False,
                available_models=[],
                detail=f"Ollama unavailable: {exc}",
            )

        models = [m.get("name", "") for m in data.get("models", []) if isinstance(m, dict)]
        target = self._config.model
        has_model = any(m == target or m.startswith(f"{target}:") for m in models)
        detail = (
            f"Connected; model '{target}' available."
            if has_model
            else f"Connected, but model '{target}' not found (installed: {models})."
        )
        return OllamaStatus(
            connected=True,
            model_available=has_model,
            available_models=models,
            detail=detail,
        )

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        cancel_event: threading.Event | None = None,
        on_chunk: Callable[[str], None] | None = None,
    ) -> str:
        """Stream a chat completion from Ollama, supporting cancellation and timeouts."""
        payload = {
            "model": self._config.model,
            "messages": messages,
            "stream": True,
            "think": False,
            "options": {"num_ctx": self._config.num_ctx},
        }
        chunks: list[str] = []
        try:
            with self._client(timeout=self._config.timeout_seconds) as client:
                with client.stream("POST", "/api/chat", json=payload) as resp:
                    resp.raise_for_status()
                    for line in resp.iter_lines():
                        if cancel_event is not None and cancel_event.is_set():
                            raise OllamaCancelledError("Inference cancelled by user.")
                        if not line:
                            continue
                        try:
                            obj = json.loads(line)
                        except json.JSONDecodeError as exc:
                            raise OllamaError(f"Invalid JSON chunk from Ollama: {exc}") from exc
                        if "error" in obj:
                            raise OllamaError(str(obj["error"]))
                        content = obj.get("message", {}).get("content", "")
                        if content:
                            chunks.append(content)
                            if on_chunk is not None:
                                on_chunk(content)
                        if obj.get("done"):
                            break
        except OllamaError:
            raise
        except httpx.TimeoutException as exc:
            raise OllamaError(f"Ollama request timed out after {self._config.timeout_seconds}s") from exc
        except httpx.HTTPError as exc:
            raise OllamaError(f"Ollama HTTP error: {exc}") from exc

        result = "".join(chunks).strip()
        if not result:
            raise OllamaError("Ollama returned an empty response.")
        return result

    def unload_model(self) -> bool:
        """Request Ollama to unload the model from RAM (keep_alive=0)."""
        try:
            with self._client(timeout=5.0) as client:
                resp = client.post(
                    "/api/generate",
                    json={"model": self._config.model, "prompt": "", "keep_alive": 0},
                )
                return resp.status_code < 400
        except Exception:
            return False
