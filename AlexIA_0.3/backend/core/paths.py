from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"
LOGS_DIR = ROOT_DIR / "Logs"
FRONTEND_DIR = ROOT_DIR / "frontend"
CONFIG_DIR = ROOT_DIR / "Configuracoes"
DB_PATH = DATA_DIR / "alexia.sqlite3"
LOCAL_CONFIG_PATH = CONFIG_DIR / "local_model.json"


def ensure_directories() -> None:
    for folder in (
        DATA_DIR, LOGS_DIR, CONFIG_DIR,
        DATA_DIR / "backups", DATA_DIR / "documents",
        DATA_DIR / "indexes", DATA_DIR / "cache",
    ):
        folder.mkdir(parents=True, exist_ok=True)
