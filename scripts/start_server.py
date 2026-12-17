"""Início no Windows. Confirma a API antes de entregar a página ao navegador."""
from contextlib import closing
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

import psutil

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "Logs"
HOST = "127.0.0.1"
PORT = 8765
URL = f"http://{HOST}:{PORT}"


def health(timeout=0.12):
    try:
        with closing(HTTPConnection(HOST, PORT, timeout=timeout)) as conn:
            conn.connect()
            conn.sock.settimeout(1.5)
            conn.request("GET", "/api/health")
            response = conn.getresponse()
            if response.status == 200:
                info = json.loads(response.read(8192))
                if isinstance(info, dict) and info.get("app") == "AlexIA" and info.get("status") == "ok":
                    return info
    except (OSError, ValueError, HTTPException):
        pass
    return None


def occupied():
    # A porta sem ouvinte pode demorar a recusar uma conexão TCP no Windows.
    try:
        with socket.socket() as probe:
            probe.bind((HOST, PORT))
    except OSError:
        # Uma conexão encerrada pode permanecer em TIME_WAIT sem servidor ativo.
        try:
            return any(c.status == psutil.CONN_LISTEN and c.laddr.port == PORT
                       and c.laddr.ip in (HOST, "0.0.0.0", "::")
                       for c in psutil.net_connections(kind="tcp"))
        except (psutil.Error, OSError):
            return True
    return False


def open_page():
    if os.environ.get("ALEXIA_TEST_NO_BROWSER") != "1":
        try:
            os.startfile(URL)
        except OSError:
            print("Abra manualmente", URL)
    print("AlexIA pronta em", URL)


def stop_attempt(process):
    # O executável da venv no Windows pode redirecionar para um Python filho.
    # Nunca inferir a propriedade de um processo pela porta.
    if process.poll() is not None:
        return
    try:
        children = psutil.Process(process.pid).children()
    except psutil.Error:
        children = []
    for child in children:
        try:
            child.terminate()
        except psutil.Error:
            pass
    if process.poll() is None:
        process.terminate()


def start():
    if occupied():
        info = health(1)
        if not info:
            raise RuntimeError("Porta 8765 ocupada sem confirmação da AlexIA. Nenhum processo alterado.")
        if info.get("lifecycle_protocol") == "tabs-v1":
            return open_page()
        # Caminho de atualização para servidores anteriores ao controle por abas.
        subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                        "-File", str(ROOT / "scripts/start_server.ps1")], cwd=ROOT, check=True)
        return

    # The opt-in travels with the installation. Only repair before a new server.
    # Startup never downloads WASI packages or blocks the general chat on failure.
    if (ROOT / "Configuracoes/python_executor.json").is_file():
        try:
            result = subprocess.run(
                [sys.executable, "-I", str(ROOT / "scripts/portable_wasi.py"), "startup"],
                cwd=ROOT, check=False, timeout=600,
            )
            os.environ["ALEXIA_ENABLE_EXPERIMENTAL_PYTHON"] = "1" if result.returncode == 0 else "0"
        except (OSError, subprocess.SubprocessError):
            os.environ["ALEXIA_ENABLE_EXPERIMENTAL_PYTHON"] = "0"
            print("[AlexIA] Executor opcional indisponível; iniciando o chat.", flush=True)

    LOGS.mkdir(parents=True, exist_ok=True)
    with (open(LOGS / "server-output.log", "wb") as out,
          open(LOGS / "server-error.log", "wb") as err):
        process = subprocess.Popen(
            [sys.executable, "-m", "backend.runner"], cwd=ROOT,
            stdin=subprocess.DEVNULL, stdout=out, stderr=err,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    deadline = time.monotonic() + 25
    try:
        while time.monotonic() < deadline and process.poll() is None:
            time.sleep(.08)
            if (health() or {}).get("lifecycle_protocol") == "tabs-v1" and process.poll() is None:
                return open_page()
        raise RuntimeError("O servidor não confirmou a sessão. Consulte Logs/server-error.log.")
    except BaseException:
        stop_attempt(process)
        raise


if __name__ == "__main__":
    try:
        start()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        raise SystemExit(str(exc)) from exc
