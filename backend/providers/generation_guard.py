"""Exclusive process-wide guard for local model generation.

Only one request may reserve the local model at a time. Concurrent requests
are rejected immediately; they are never queued or delayed.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator


class GenerationBusy(RuntimeError):
    """Raised when another local generation already owns the model."""


class GenerationShuttingDown(RuntimeError):
    """Raised while the local model is being shut down."""


@dataclass(frozen=True, eq=False)
class GenerationLease:
    lease_id: int
    conversation_id: int


class GenerationGate:
    """Atomic single-generation gate shared by all conversations."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._active: GenerationLease | None = None
        self._next_lease_id = 1
        self._shutting_down = False

    def reserve(self, conversation_id: int) -> GenerationLease:
        """Reserve the model immediately or reject the competing request."""
        with self._lock:
            if self._shutting_down:
                raise GenerationShuttingDown(
                    "O modelo local está sendo encerrado. Tente novamente em instantes."
                )
            if self._active is not None:
                raise GenerationBusy(
                    "A AlexIA já está processando uma pergunta. "
                    "Aguarde a resposta terminar antes de enviar outra."
                )

            lease = GenerationLease(
                lease_id=self._next_lease_id,
                conversation_id=int(conversation_id),
            )
            self._next_lease_id += 1
            self._active = lease
            return lease

    @contextmanager
    def acquire(self, lease: GenerationLease) -> Iterator[None]:
        """Validate ownership without waiting or releasing the request reservation."""
        with self._lock:
            if self._active is not lease:
                raise RuntimeError("A reserva exclusiva da geração não é mais válida.")
        yield

    def release(self, lease: GenerationLease) -> None:
        """Release only the exact reservation owned by the completed request."""
        with self._lock:
            if self._active is lease:
                self._active = None

    def begin_shutdown(self) -> bool:
        """Reserve shutdown only when no local generation owns the model."""
        with self._lock:
            if self._shutting_down or self._active is not None:
                return False
            self._shutting_down = True
            return True

    def finish_shutdown(self) -> None:
        with self._lock:
            self._shutting_down = False

    def is_busy(self) -> bool:
        with self._lock:
            return self._shutting_down or self._active is not None


local_generation_gate = GenerationGate()
