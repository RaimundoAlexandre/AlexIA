from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"
LOGS_DIR = ROOT_DIR / "Logs"
FRONTEND_DIR = ROOT_DIR / "frontend"
DB_PATH = DATA_DIR / "alexia.sqlite3"


def ensure_directories() -> None:
    for folder in (
        DATA_DIR, LOGS_DIR, DATA_DIR / "backups",
        DATA_DIR / "documents", DATA_DIR / "indexes", DATA_DIR / "cache",
    ):
        folder.mkdir(parents=True, exist_ok=True)
