"""Ponto de entrada Uvicorn com suporte a encerramento controlado pela aplicação."""

from __future__ import annotations

import os

import uvicorn

from backend.core.paths import LOGS_DIR, ensure_directories
from backend.core.tab_sessions import tab_sessions
from backend.main import app


def main() -> None:
    ensure_directories()
    pid_file = LOGS_DIR / "server.pid"
    process_id = os.getpid()

    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=8765,
        log_level="info",
        access_log=True,
        ws_ping_interval=20.0,
        ws_ping_timeout=20.0,
        timeout_graceful_shutdown=30,
    )
    server = uvicorn.Server(config)
    tab_sessions.configure_shutdown_callback(
        lambda: setattr(server, "should_exit", True)
    )

    pid_file.write_text(str(process_id), encoding="ascii")
    try:
        server.run()
    finally:
        try:
            if (
                pid_file.exists()
                and pid_file.read_text(encoding="ascii").strip() == str(process_id)
            ):
                pid_file.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    main()
