from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from backend.api.routes import router
from backend.core.database import initialize_database
from backend.core.paths import FRONTEND_DIR, ensure_directories
from backend.providers.local import stop_local_server


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_directories()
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


@app.get("/")
def home():
    return FileResponse(FRONTEND_DIR / "index.html")
