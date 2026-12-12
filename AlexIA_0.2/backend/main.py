from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from backend.api.routes import router
from backend.core.database import initialize_database
from backend.core.paths import FRONTEND_DIR, ensure_directories

ensure_directories()
initialize_database()

app = FastAPI(
    title="AlexIA API",
    version="0.2.0",
    description="API local da AlexIA. Respostas demonstrativas nesta versão.",
)
app.mount("/assets", StaticFiles(directory=FRONTEND_DIR / "assets"), name="assets")
app.include_router(router, prefix="/api")


@app.get("/")
def home():
    return FileResponse(FRONTEND_DIR / "index.html")
