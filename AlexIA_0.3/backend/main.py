import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from starlette.responses import JSONResponse

from backend.api.routes import router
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
    stop_local_server()


app = FastAPI(
    title="AlexIA API",
    version="0.3.0",
    description="API local da AlexIA com provider demonstrativo e llama.cpp local.",
    lifespan=lifespan,
)
app.mount("/assets", StaticFiles(directory=FRONTEND_DIR / "assets"), name="assets")
app.include_router(router, prefix="/api")


@app.middleware("http")
async def validate_mutation_origin(request: Request, call_next):
    """Block cross-origin browser requests that mutate local AlexIA state."""
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        allowed = is_trusted_browser_origin(
            request.headers.get("origin"),
            request.headers.get("referer"),
            request.headers.get("host", ""),
        )
        if not allowed:
            return JSONResponse(
                status_code=403,
                content={"detail": "Origem não autorizada para alterar a AlexIA."},
            )
    return await call_next(request)


@app.get("/")
def home():
    return FileResponse(FRONTEND_DIR / "index.html")
