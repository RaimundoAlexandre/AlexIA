import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, HTTPException, Response
from backend.tools import browser_python
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from starlette.responses import JSONResponse

from backend.api.routes import router
from backend.api.lifecycle import router as lifecycle_router
from backend.core.tab_sessions import tab_sessions
from backend.core.database import initialize_database
from backend.core.paths import FRONTEND_DIR, LOGS_DIR, ensure_directories
from backend.providers.local import stop_local_server
from backend.security.origin import is_trusted_browser_origin


def _configure_backend_logging() -> None:
    """Write backend INFO records to a dedicated log without changing Uvicorn logs."""
    backend_logger = logging.getLogger("backend")
    backend_logger.setLevel(logging.INFO)
    backend_logger.propagate = False

    if any(
        getattr(handler, "_alexia_pipeline_handler", False)
        for handler in backend_logger.handlers
    ):
        return

    handler = logging.FileHandler(
        LOGS_DIR / "server-pipeline.log",
        encoding="utf-8",
    )
    handler.setLevel(logging.INFO)
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s: %(message)s"
        )
    )
    handler._alexia_pipeline_handler = True
    backend_logger.addHandler(handler)


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_directories()
    _configure_backend_logging()
    initialize_database()
    yield
    await tab_sessions.mark_server_stopping()
    await asyncio.to_thread(stop_local_server)


app = FastAPI(
    title="AlexIA API",
    version="0.4.5",
    description="API local da AlexIA com provider demonstrativo e llama.cpp local.",
    lifespan=lifespan,
)
app.mount("/assets", StaticFiles(directory=FRONTEND_DIR / "assets"), name="assets")
app.include_router(router, prefix="/api")
app.include_router(lifecycle_router, prefix="/api")


@app.middleware("http")
async def validate_mutation_origin(request: Request, call_next):
    """Validate browser origin and require the active AlexIA tab session."""
    origin = request.headers.get("origin")
    referer = request.headers.get("referer")
    is_browser_request = bool(origin or referer)

    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        allowed = is_trusted_browser_origin(
            origin,
            referer,
            request.headers.get("host", ""),
        )
        if not allowed:
            return JSONResponse(
                status_code=403,
                content={"detail": "Origem não autorizada para alterar a AlexIA."},
            )

    # PowerShell and local scripts without browser Origin/Referer remain usable.
    # Browser tabs must present the current token issued through /api/session.
    if request.url.path.startswith("/api/") and is_browser_request:
        session_token = request.headers.get("x-alexia-session")
        if not tab_sessions.is_active_token(session_token):
            return JSONResponse(
                status_code=423,
                content={
                    "detail": (
                        "A AlexIA está ativa em outra aba. Aguarde a liberação "
                        "automática para utilizar esta aba."
                    )
                },
            )

    return await call_next(request)


@app.get("/")
def home():
    return FileResponse(FRONTEND_DIR / "index.html", headers={
        "Cross-Origin-Opener-Policy": "same-origin",
        "Cross-Origin-Embedder-Policy": "require-corp",
    })


@app.get("/python-runtime/{version}/{name}", include_in_schema=False)
def python_runtime(version: str, name: str, request: Request):
    """Serve only the pinned distribution. The worker cannot fetch chat endpoints."""
    if version != browser_python.VERSION or request.url.hostname not in ("127.0.0.1", "localhost"):
        raise HTTPException(404)
    if name == "worker.js":
        port = request.url.port or 80
        prefix = f"http://{request.url.hostname}:{port}/python-runtime/{version}/"
        return FileResponse(FRONTEND_DIR / "python-worker.js", media_type="text/javascript",
                            headers={
                                "Cache-Control": "no-store",
                                "Cross-Origin-Resource-Policy": "same-origin",
                                "Cross-Origin-Embedder-Policy": "require-corp",
                                "Content-Security-Policy": (
                                    "default-src 'none'; worker-src 'none'; "
                                    f"script-src 'wasm-unsafe-eval' {prefix}; connect-src {prefix}"
                                ),
                            })
    try:
        data = browser_python.checked_file(browser_python.folder(), name)
    except (OSError, ValueError):
        raise HTTPException(404, "Recurso do console indisponível.") from None
    media = {"mjs": "text/javascript", "wasm": "application/wasm", "zip": "application/zip",
             "json": "application/json"}
    return Response(data, media_type=media[name.rsplit(".", 1)[1]], headers={
        "X-Content-Type-Options": "nosniff", "Cross-Origin-Resource-Policy": "same-origin",
        "Cache-Control": "private, max-age=31536000, immutable",
    })
