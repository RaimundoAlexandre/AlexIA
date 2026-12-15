"""Transient activity state exposed to the chat interface.

The state is process-local and is cleared when a request completes or fails.
It intentionally stores only a phase name, never user prompts or model content.
"""
from __future__ import annotations

from threading import RLock


_ALLOWED_STATES = frozenset({
    "preparing",
    "memory_lookup",
    "knowledge_lookup",
    "queue_wait",
    "analysis",
    "finalizing",
    "web_search",
    "source_compare",
    "verification",
})


class ConversationActivity:
    """Thread-safe activity states keyed by conversation ID."""

    def __init__(self) -> None:
        self._states: dict[int, str] = {}
        self._lock = RLock()

    def set_state(self, conversation_id: int, state: str) -> None:
        normalized = str(state).strip()
        if normalized not in _ALLOWED_STATES:
            raise ValueError(f"Estado de atividade inválido: {state!r}")
        with self._lock:
            self._states[int(conversation_id)] = normalized

    def get_state(self, conversation_id: int) -> str:
        with self._lock:
            return self._states.get(int(conversation_id), "idle")

    def clear(self, conversation_id: int) -> None:
        with self._lock:
            self._states.pop(int(conversation_id), None)


conversation_activity = ConversationActivity()
