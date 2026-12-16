"""Coordena sessões por aba e encerra a aplicação sem interromper gerações."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
from dataclasses import dataclass, field
from collections.abc import Callable
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

from backend.providers.generation_guard import local_generation_gate
from backend.providers.local import stop_local_server

logger = logging.getLogger(__name__)


@dataclass
class _TabSession:
    tab_id: str
    websocket: WebSocket | None
    token: str | None = None
    disconnected: asyncio.Event = field(default_factory=asyncio.Event)
    expiry_task: asyncio.Task[None] | None = None


class TabSessionManager:
    """Mantém uma aba ativa, abas em espera e uma janela curta de reconexão."""

    def __init__(
        self,
        *,
        disconnect_grace: float = 12.0,
        shutdown_delay: float = 3.0,
        retry_delay: float = 0.5,
        duplicate_wait: float = 0.75,
        stop_server: Callable[[], Any] = stop_local_server,
        generation_gate: Any = local_generation_gate,
    ) -> None:
        self._disconnect_grace = max(0.1, float(disconnect_grace))
        self._shutdown_delay = max(0.0, float(shutdown_delay))
        self._retry_delay = max(0.05, float(retry_delay))
        self._duplicate_wait = max(0.0, float(duplicate_wait))
        self._stop_server = stop_server
        self._generation_gate = generation_gate
        self._sessions: dict[str, _TabSession] = {}
        self._order: list[str] = []
        self._active_tab_id: str | None = None
        self._shutdown_requested = False
        self._shutdown_task: asyncio.Task[None] | None = None
        self._shutdown_callback: Callable[[], None] | None = None
        self._lock = asyncio.Lock()

    def configure_shutdown_callback(self, callback: Callable[[], None]) -> None:
        """Registra o mecanismo que pede ao Uvicorn para encerrar o processo."""
        self._shutdown_callback = callback

    @property
    def shutdown_callback_ready(self) -> bool:
        return self._shutdown_callback is not None

    def is_active_token(self, token: str | None) -> bool:
        """Valida o token somente enquanto a aba ativa está conectada."""
        if not token or self._shutdown_requested or not self._active_tab_id:
            return False
        session = self._sessions.get(self._active_tab_id)
        return bool(
            session
            and session.websocket is not None
            and session.token
            and secrets.compare_digest(token, session.token)
        )

    async def serve(self, websocket: WebSocket) -> None:
        """Registra uma aba usando o identificador persistido no sessionStorage."""
        await websocket.accept()
        tab_id: str | None = None

        try:
            first_message = await asyncio.wait_for(websocket.receive_text(), timeout=5.0)
            try:
                registration = json.loads(first_message)
            except (TypeError, json.JSONDecodeError):
                registration = {}
            requested_tab_id = (
                registration.get("tab_id")
                if isinstance(registration, dict)
                and registration.get("type") == "register"
                else None
            )
            tab_id = await self._register(websocket, requested_tab_id)

            if tab_id is None:
                try:
                    await websocket.send_json(
                        {"type": "closing", "message": "A AlexIA está sendo encerrada."}
                    )
                    await websocket.close(code=1012, reason="Aplicação encerrando")
                except Exception:
                    pass
                return

            while True:
                message = await websocket.receive_text()
                try:
                    payload = json.loads(message)
                except (TypeError, json.JSONDecodeError):
                    payload = {"type": message}

                if isinstance(payload, dict) and payload.get("type") == "ping":
                    await websocket.send_json({"type": "pong"})
                elif isinstance(payload, dict) and payload.get("type") == "pagehide":
                    # pagehide também ocorre em recargas. A identidade da aba é
                    # mantida por uma janela de reconexão antes de promover outra.
                    break
        except (WebSocketDisconnect, asyncio.TimeoutError):
            pass
        except Exception:
            logger.exception("Falha na conexão de uma aba da AlexIA.")
        finally:
            if tab_id is not None:
                await self._unregister(tab_id, websocket)

    async def _register(
        self,
        websocket: WebSocket,
        requested_tab_id: object,
    ) -> str | None:
        candidate = (
            requested_tab_id
            if isinstance(requested_tab_id, str)
            and 16 <= len(requested_tab_id) <= 128
            and all(char.isalnum() or char in "-_" for char in requested_tab_id)
            else None
        )

        # Ao recarregar uma página, o WebSocket antigo pode ainda estar sendo
        # desmontado pelo navegador. Aguarda brevemente antes de considerar a
        # mesma identificação como uma segunda aba duplicada.
        wait_for_disconnect: asyncio.Event | None = None
        if candidate:
            async with self._lock:
                if self._shutdown_requested:
                    return None
                existing = self._sessions.get(candidate)
                if existing and existing.websocket is None:
                    return await self._reattach_locked(existing, websocket)
                if existing and existing.websocket is not None:
                    wait_for_disconnect = existing.disconnected

            if wait_for_disconnect is not None and self._duplicate_wait:
                try:
                    await asyncio.wait_for(
                        wait_for_disconnect.wait(),
                        timeout=self._duplicate_wait,
                    )
                except asyncio.TimeoutError:
                    pass

            async with self._lock:
                if self._shutdown_requested:
                    return None
                existing = self._sessions.get(candidate)
                if existing and existing.websocket is None:
                    return await self._reattach_locked(existing, websocket)

        async with self._lock:
            if self._shutdown_requested:
                return None
            self._cancel_pending_shutdown_locked()
            return await self._create_session_locked(websocket)

    async def _reattach_locked(
        self,
        session: _TabSession,
        websocket: WebSocket,
    ) -> str | None:
        self._cancel_pending_shutdown_locked()
        self._cancel_expiry_locked(session)
        session.websocket = websocket
        session.token = None
        session.disconnected = asyncio.Event()

        if self._active_tab_id in (None, session.tab_id):
            if not await self._promote_locked(session):
                self._remove_session_locked(session.tab_id)
                return None
        else:
            position = self._standby_position_locked(session.tab_id)
            if not await self._send_standby_locked(session, position):
                self._remove_session_locked(session.tab_id)
                return None

        await self._refresh_standby_positions_locked()
        logger.info(
            "Aba reconectada à AlexIA: total=%d active=%s",
            len(self._sessions),
            self._active_tab_id == session.tab_id,
        )
        return session.tab_id

    async def _create_session_locked(self, websocket: WebSocket) -> str | None:
        tab_id = secrets.token_urlsafe(24)
        while tab_id in self._sessions:
            tab_id = secrets.token_urlsafe(24)

        session = _TabSession(tab_id=tab_id, websocket=websocket)
        self._sessions[tab_id] = session
        self._order.append(tab_id)

        if self._active_tab_id is None:
            if not await self._promote_locked(session):
                self._remove_session_locked(session.tab_id)
                return None
        else:
            position = self._standby_position_locked(tab_id)
            if not await self._send_standby_locked(session, position):
                self._remove_session_locked(tab_id)
                return None

        await self._refresh_standby_positions_locked()
        logger.info(
            "Aba conectada à AlexIA: total=%d active=%s",
            len(self._sessions),
            self._active_tab_id == tab_id,
        )
        return tab_id

    async def _promote_locked(self, session: _TabSession) -> bool:
        if session.websocket is None:
            return False

        token = secrets.token_urlsafe(32)
        self._active_tab_id = session.tab_id
        session.token = token
        try:
            await session.websocket.send_json(
                {
                    "type": "active",
                    "tab_id": session.tab_id,
                    "session_token": token,
                    "message": "Esta aba está autorizada a usar a AlexIA.",
                }
            )
            return True
        except Exception:
            logger.info("Não foi possível promover uma aba desconectada.")
            session.token = None
            session.websocket = None
            session.disconnected.set()
            if self._active_tab_id == session.tab_id:
                self._active_tab_id = None
            return False

    async def _send_standby_locked(
        self,
        session: _TabSession,
        position: int,
    ) -> bool:
        if session.websocket is None:
            return False
        try:
            await session.websocket.send_json(
                {
                    "type": "standby",
                    "tab_id": session.tab_id,
                    "position": max(1, position),
                    "message": (
                        "A AlexIA já está ativa em outra aba. "
                        "Esta aba assumirá o controle quando a aba ativa for fechada."
                    ),
                }
            )
            return True
        except Exception:
            return False

    def _standby_position_locked(self, tab_id: str) -> int:
        position = 0
        for candidate in self._order:
            session = self._sessions.get(candidate)
            if candidate == self._active_tab_id or session is None:
                continue
            if session.websocket is not None:
                position += 1
            if candidate == tab_id:
                return max(1, position)
        return max(1, position)

    async def _refresh_standby_positions_locked(self) -> None:
        waiting_position = 0
        failed: list[str] = []
        for tab_id in list(self._order):
            if tab_id == self._active_tab_id:
                continue
            session = self._sessions.get(tab_id)
            if session is None or session.websocket is None:
                continue
            waiting_position += 1
            if not await self._send_standby_locked(session, waiting_position):
                failed.append(tab_id)
        for tab_id in failed:
            self._remove_session_locked(tab_id)

    async def _unregister(self, tab_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            session = self._sessions.get(tab_id)
            if session is None or session.websocket is not websocket:
                return

            session.websocket = None
            session.token = None
            session.disconnected.set()
            self._cancel_expiry_locked(session)
            session.expiry_task = asyncio.get_running_loop().create_task(
                self._expire_disconnected_session(tab_id)
            )
            await self._refresh_standby_positions_locked()
            logger.info(
                "Aba desconectada da AlexIA: restantes=%d active_disconnected=%s",
                len(self._sessions),
                self._active_tab_id == tab_id,
            )

    async def _expire_disconnected_session(self, tab_id: str) -> None:
        current_task = asyncio.current_task()
        try:
            await asyncio.sleep(self._disconnect_grace)
            async with self._lock:
                session = self._sessions.get(tab_id)
                if session is None or session.websocket is not None:
                    return

                was_active = tab_id == self._active_tab_id
                self._remove_session_locked(tab_id)
                if was_active:
                    self._active_tab_id = None
                    await self._promote_next_locked()

                await self._refresh_standby_positions_locked()
                if not self._sessions and not self._shutdown_requested:
                    self._schedule_auto_shutdown_locked()
        except asyncio.CancelledError:
            return
        finally:
            async with self._lock:
                session = self._sessions.get(tab_id)
                if session and session.expiry_task is current_task:
                    session.expiry_task = None

    async def _promote_next_locked(self) -> None:
        for tab_id in list(self._order):
            session = self._sessions.get(tab_id)
            if session is None or session.websocket is None:
                continue
            if await self._promote_locked(session):
                return
            self._remove_session_locked(tab_id)
        self._active_tab_id = None

    def _remove_session_locked(self, tab_id: str) -> None:
        session = self._sessions.pop(tab_id, None)
        if session is None:
            return
        self._order = [candidate for candidate in self._order if candidate != tab_id]
        self._cancel_expiry_locked(session)
        if self._active_tab_id == tab_id:
            self._active_tab_id = None

    def _cancel_expiry_locked(self, session: _TabSession) -> None:
        task = session.expiry_task
        session.expiry_task = None
        if task is not None and task is not asyncio.current_task() and not task.done():
            task.cancel()

    def _cancel_pending_shutdown_locked(self) -> None:
        task = self._shutdown_task
        self._shutdown_task = None
        if task is not None and task is not asyncio.current_task() and not task.done():
            task.cancel()

    def _schedule_auto_shutdown_locked(self) -> None:
        self._cancel_pending_shutdown_locked()
        self._shutdown_task = asyncio.get_running_loop().create_task(
            self._shutdown_after_last_tab()
        )

    async def _shutdown_after_last_tab(self) -> None:
        current_task = asyncio.current_task()
        reservation_acquired = False
        try:
            await asyncio.sleep(self._shutdown_delay)

            while True:
                async with self._lock:
                    if self._sessions or self._shutdown_requested:
                        return

                # A reserva global impede encerrar o modelo durante geração,
                # preparação, pesquisa ou persistência de uma resposta local.
                if not self._generation_gate.begin_shutdown():
                    await asyncio.sleep(self._retry_delay)
                    continue
                reservation_acquired = True

                async with self._lock:
                    if self._sessions or self._shutdown_requested:
                        self._generation_gate.finish_shutdown()
                        reservation_acquired = False
                        return
                    self._shutdown_requested = True

                try:
                    result = await asyncio.to_thread(self._stop_server)
                    if isinstance(result, dict) and result.get("stopped") is False:
                        raise RuntimeError("O servidor local não confirmou o encerramento.")
                    self.request_server_exit()
                    # A reserva permanece ativa até o processo Uvicorn terminar.
                    reservation_acquired = False
                    logger.info("Última aba encerrada; parada da AlexIA solicitada.")
                except Exception:
                    logger.exception(
                        "A AlexIA permaneceu ativa porque o servidor local "
                        "não pôde ser encerrado com segurança."
                    )
                    async with self._lock:
                        self._shutdown_requested = False
                    self._generation_gate.finish_shutdown()
                    reservation_acquired = False
                return
        except asyncio.CancelledError:
            return
        finally:
            if reservation_acquired:
                self._generation_gate.finish_shutdown()
            async with self._lock:
                if self._shutdown_task is current_task:
                    self._shutdown_task = None

    async def begin_manual_shutdown(self, token: str) -> bool:
        """Reserva o encerramento manual sem avisar as abas antes da confirmação."""
        async with self._lock:
            if (
                self._shutdown_requested
                or not self.is_active_token(token)
                or self._active_tab_id is None
            ):
                return False

            self._shutdown_requested = True
            self._cancel_pending_shutdown_locked()
            for session in self._sessions.values():
                self._cancel_expiry_locked(session)
            return True

    async def notify_shutdown(self) -> None:
        """Avisa as abas somente depois que a parada do modelo foi confirmada."""
        async with self._lock:
            for session in self._sessions.values():
                if session.websocket is None:
                    continue
                try:
                    await session.websocket.send_json(
                        {
                            "type": "closing",
                            "message": "O encerramento da AlexIA foi confirmado.",
                        }
                    )
                except Exception:
                    pass

    async def cancel_manual_shutdown(self) -> None:
        """Restaura as sessões quando o servidor do modelo não pôde ser parado."""
        async with self._lock:
            self._shutdown_requested = False
            if self._active_tab_id:
                session = self._sessions.get(self._active_tab_id)
                if session and session.websocket is not None:
                    await self._promote_locked(session)
            await self._refresh_standby_positions_locked()

    async def mark_server_stopping(self) -> None:
        """Cancela temporizadores durante o encerramento do Uvicorn."""
        async with self._lock:
            # O Uvicorn já deixou de aceitar conexões durante o lifespan de saída.
            # Não manter a flag em processos de teste que reutilizam o objeto app.
            self._cancel_pending_shutdown_locked()
            for session in self._sessions.values():
                self._cancel_expiry_locked(session)

    def request_server_exit(self, *, delay: float = 0.0) -> None:
        """Solicita ao runner do Uvicorn o encerramento gracioso da API."""
        callback = self._shutdown_callback
        if callback is None:
            raise RuntimeError(
                "O runner da AlexIA não registrou o mecanismo de encerramento do Uvicorn."
            )
        loop = asyncio.get_running_loop()
        if delay > 0:
            loop.call_later(delay, callback)
        else:
            loop.call_soon(callback)


tab_sessions = TabSessionManager()
