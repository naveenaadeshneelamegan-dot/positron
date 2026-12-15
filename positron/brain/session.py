"""Ephemeral Brain conversation session (RAM-only)."""

from __future__ import annotations

from positron.core.state import EphemeralSessionStore


class BrainSession:
    def __init__(self, store: EphemeralSessionStore) -> None:
        self._store = store

    def add_user_message(self, text: str) -> None:
        self._store.add_turn("user", text)

    def add_assistant_message(self, text: str) -> None:
        self._store.add_turn("assistant", text)

    def build_messages(self, system_prompt: str, user_prompt: str) -> list[dict[str, str]]:
        msgs: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        msgs.extend(self._store.get_turns())
        msgs.append({"role": "user", "content": user_prompt})
        return msgs

    def clear(self) -> None:
        self._store.clear()
