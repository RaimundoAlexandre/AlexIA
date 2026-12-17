"""Ensaio em checkout descartável do Windows CI, sem downloads nem modelo."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import time
from urllib.request import Request, urlopen

from websockets import connect

URL = "http://127.0.0.1:8765"
PID = Path("Logs/server.pid")


async def close_test_session():
    async with connect("ws://127.0.0.1:8765/api/session", origin=URL) as session:
        await session.send('{"type":"register"}')
        registration = json.loads(await asyncio.wait_for(session.recv(), 5))
        if registration.get("type") != "active":
            raise RuntimeError("Sessão de teste não assumiu o controle.")
        request = Request(URL + "/api/shutdown", method="POST",
                          headers={"Origin": URL, "X-AlexIA-Session": registration["session_token"]})
        with urlopen(request, timeout=20) as response:
            if not json.load(response)["shutdown_scheduled"]:
                raise RuntimeError("Encerramento não confirmado.")


def check():
    if os.name != "nt" or os.environ.get("GITHUB_ACTIONS") != "true" or PID.exists():
        raise RuntimeError("Exclusivo do Windows CI com servidor parado.")
    if Path("data/alexia.sqlite3").exists():
        raise RuntimeError("O ensaio exige uma pasta sem histórico.")
    for attempt in range(3):
        launch(attempt)


def launch(attempt):
    started = time.perf_counter()
    subprocess.run(["cmd.exe", "/d", "/c", "Iniciar_AlexIA.bat", "--offline"], check=True,
                   timeout=75, env=dict(os.environ, ALEXIA_TEST_NO_BROWSER="1", PIP_NO_INDEX="1"))
    with urlopen(URL + "/", timeout=5) as page:
        if not PID.exists() or b"AlexIA" not in page.read():
            raise RuntimeError("Página inicial indisponível.")
    print(f"BOOT_HTML_SECONDS={time.perf_counter()-started:.3f} attempt={attempt+1}", flush=True)
    if attempt == 0:
        pid = PID.read_bytes()
        subprocess.run(["cmd.exe", "/d", "/c", "Iniciar_AlexIA.bat", "--offline"], check=True,
                       timeout=30, env=dict(os.environ, ALEXIA_TEST_NO_BROWSER="1", PIP_NO_INDEX="1"))
        if pid != PID.read_bytes():
            raise RuntimeError("A segunda abertura substituiu a instância ativa.")
    asyncio.run(close_test_session())
    for _ in range(100):
        if not PID.exists():
            print("SESSION_EXIT_OK")
            time.sleep(.4)
            return
        time.sleep(.1)
    raise RuntimeError("Servidor não finalizou.")


if __name__ == "__main__":
    check()
