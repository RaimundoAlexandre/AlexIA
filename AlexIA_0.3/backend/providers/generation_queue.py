from __future__ import annotations

import threading
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator


MAX_WAITING_GENERATIONS = 20


class GenerationQueueFull(RuntimeError):
    """Raised when the bounded local-generation queue is full."""


class GenerationQueueShuttingDown(RuntimeError):
    """Raised while the local model is being shut down."""


@dataclass(frozen=True, eq=False)
class GenerationTicket:
    ticket_id: int
    conversation_id: int


class GenerationQueue:
    """Process-wide FIFO queue for local model generations.

    Tickets are reserved at request entry, before database preparation, so
    requests are served in the order in which the API handler registers them.
    """

    def __init__(self, max_waiting: int = MAX_WAITING_GENERATIONS) -> None:
        self._max_waiting = max(0, int(max_waiting))
        self._condition = threading.Condition()
        self._waiting: deque[GenerationTicket] = deque()
        self._active: GenerationTicket | None = None
        self._next_ticket_id = 1
        self._shutting_down = False

    def enqueue(self, conversation_id: int) -> GenerationTicket:
        with self._condition:
            if self._shutting_down:
                raise GenerationQueueShuttingDown(
                    "O modelo local está sendo encerrado. Tente novamente em instantes."
                )
            if len(self._waiting) >= self._max_waiting:
                raise GenerationQueueFull(
                    "A fila de respostas locais está cheia. "
                    "Aguarde uma solicitação terminar antes de tentar novamente."
                )

            ticket = GenerationTicket(
                ticket_id=self._next_ticket_id,
                conversation_id=int(conversation_id),
            )
            self._next_ticket_id += 1
            self._waiting.append(ticket)
            self._condition.notify_all()
            return ticket

    @contextmanager
    def acquire(self, ticket: GenerationTicket) -> Iterator[None]:
        with self._condition:
            try:
                while (
                    self._active is not None
                    or not self._waiting
                    or self._waiting[0] is not ticket
                ):
                    self._condition.wait()

                self._waiting.popleft()
                self._active = ticket
            except BaseException:
                self._remove_waiting(ticket)
                self._condition.notify_all()
                raise

        try:
            yield
        finally:
            with self._condition:
                if self._active is ticket:
                    self._active = None
                self._condition.notify_all()

    def cancel(self, ticket: GenerationTicket) -> None:
        """Remove a ticket that was reserved but did not need model generation."""
        with self._condition:
            self._remove_waiting(ticket)
            self._condition.notify_all()

    def _remove_waiting(self, ticket: GenerationTicket) -> None:
        try:
            self._waiting.remove(ticket)
        except ValueError:
            pass

    def status_for(self, conversation_id: int) -> dict[str, int | str | None]:
        conversation_id = int(conversation_id)
        with self._condition:
            if (
                self._active is not None
                and self._active.conversation_id == conversation_id
            ):
                return {
                    "state": "running",
                    "position": 0,
                    "queued_count": len(self._waiting),
                }

            for position, ticket in enumerate(self._waiting, start=1):
                if ticket.conversation_id == conversation_id:
                    return {
                        "state": "queued",
                        "position": position,
                        "queued_count": len(self._waiting),
                    }

            return {
                "state": "idle",
                "position": None,
                "queued_count": len(self._waiting),
            }

    def begin_shutdown(self) -> bool:
        """Atomically reserve the idle queue for a model shutdown operation."""
        with self._condition:
            if self._shutting_down or self._active is not None or self._waiting:
                return False
            self._shutting_down = True
            return True

    def finish_shutdown(self) -> None:
        with self._condition:
            self._shutting_down = False
            self._condition.notify_all()

    def is_busy(self) -> bool:
        with self._condition:
            return (
                self._shutting_down
                or self._active is not None
                or bool(self._waiting)
            )


local_generation_queue = GenerationQueue()
