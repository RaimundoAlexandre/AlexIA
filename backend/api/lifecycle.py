"""Rotas de sessão por aba e encerramento da aplicação."""

import asyncio

from fastapi import APIRouter, HTTPException, Request, WebSocket

from backend.core.tab_sessions import tab_sessions
from backend.providers.generation_guard import local_generation_gate
from backend.providers.local import stop_local_server
from backend.security.origin import is_trusted_browser_origin

router = APIRouter()


@router.websocket("/session")
async def browser_tab_session(websocket: WebSocket) -> None:
    """Registra a aba e coordena a aba ativa com as abas em espera."""
    allowed = is_trusted_browser_origin(
        websocket.headers.get("origin"),
        websocket.headers.get("referer"),
        websocket.headers.get("host", ""),
    )
    if not allowed:
        await websocket.close(code=1008, reason="Origem não autorizada")
        return
    await tab_sessions.serve(websocket)


@router.post("/shutdown")
async def shutdown_application(request: Request) -> dict[str, bool]:
    """Para o modelo e solicita ao runner que encerre todo o processo AlexIA."""
    token = request.headers.get("x-alexia-session")
    if not tab_sessions.is_active_token(token):
        raise HTTPException(
            status_code=423,
            detail="Somente a aba ativa da AlexIA pode solicitar o encerramento.",
        )

    if not tab_sessions.shutdown_callback_ready:
        raise HTTPException(
            status_code=503,
            detail="O mecanismo de encerramento da aplicação não está disponível.",
        )

    if not local_generation_gate.begin_shutdown():
        raise HTTPException(
            status_code=409,
            detail=(
                "Há uma solicitação em andamento. Aguarde a resposta terminar "
                "antes de encerrar a AlexIA."
            ),
        )

    if not await tab_sessions.begin_manual_shutdown(token or ""):
        local_generation_gate.finish_shutdown()
        raise HTTPException(
            status_code=409,
            detail="A aba perdeu o controle da AlexIA. Atualize a página e tente novamente.",
        )

    try:
        result = await asyncio.to_thread(stop_local_server)
        if isinstance(result, dict) and result.get("stopped") is False:
            raise RuntimeError("O servidor local não confirmou o encerramento.")
        await tab_sessions.notify_shutdown()
        tab_sessions.request_server_exit(delay=0.5)
    except Exception as exc:
        await tab_sessions.cancel_manual_shutdown()
        local_generation_gate.finish_shutdown()
        raise HTTPException(
            status_code=503,
            detail=f"Não foi possível encerrar a AlexIA com segurança: {exc}",
        ) from exc

    # A reserva do GenerationGate permanece ativa até o processo terminar.
    return {"shutdown_scheduled": True}
