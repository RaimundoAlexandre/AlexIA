"""Comparação local A/B em perguntas fixas. Não lê o histórico nem usa busca externa."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
from pathlib import Path
from datetime import datetime
import socket
import statistics
import sys
import threading
import time

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.analysis.question_analyzer import analyze_question, build_question_analysis_context
from backend.core.paths import LOGS_DIR
from backend.memory import sinapse
from backend.providers import local
from backend.system.resources import _read_gpu_metrics

MIB = 1024 ** 2
QUESTIONS = (
    "Em Python, como percorrer duas listas em paralelo?",
    "Como calcular a hipotenusa em Python?",
    "No SQLite, como contar linhas com valores nulos?",
    "Explique memória de vídeo dedicada e compartilhada.",
    "Calcule a hipotenusa com catetos 3 e 4 em Python.",
)


def storage(root):
    """Tamanho lógico local. Não segue links, junções ou pastas externas."""
    total = skipped = 0
    stack = [root]
    while stack:
        try:
            with os.scandir(stack.pop()) as entries:
                for entry in entries:
                    try:
                        info = entry.stat(follow_symlinks=False)
                        if (stat.S_ISLNK(info.st_mode)
                                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                            skipped += 1
                        elif stat.S_ISDIR(info.st_mode):
                            stack.append(entry.path)
                        elif stat.S_ISREG(info.st_mode):
                            total += info.st_size
                    except OSError:
                        skipped += 1
        except OSError:
            skipped += 1
    try:
        free = shutil.disk_usage(root).free
    except OSError:
        free = None
    return {"installation_bytes": total, "skipped_entries": skipped,
            "budget_bytes": 40_000_000_000, "drive_free_bytes": free,
            "reserve_bytes": 18_000_000_000,
            "within_budget": None if skipped else total <= 40_000_000_000,
            "drive_reserve_ok": None if free is None else free >= 18_000_000_000}


def reserve(rows, ram_total, gpu_total):
    """Sinaliza pressão durante os pares. Uma leitura ausente não vale como aprovação."""
    result = {"reference_percent": 20}
    for name, key, total in (("ram", "min_host_available_mib", ram_total),
                             ("vram", "min_gpu_free_mib", gpu_total)):
        values = [r[key] for r in rows if r[key] is not None]
        low = min(values) if total and values else None
        result[name + "_min_free_percent"] = round(100*low/total, 2) if low is not None else None
        result[name + "_below_target"] = (
            True if low is not None and low*5 < total else
            False if low is not None and len(values) == len(rows) else None)
    return result


def sample():
    mem = psutil.virtual_memory()
    proc = local._process
    server = None
    if proc is not None and proc.poll() is None:
        try:
            server = round(psutil.Process(proc.pid).memory_info().rss / MIB, 2)
        except psutil.Error:
            pass
    gpu = _read_gpu_metrics() or {}
    return {
        "host_available_mib": round(mem.available / MIB, 2),
        "python_rss_mib": round(psutil.Process().memory_info().rss / MIB, 2),
        "server_rss_mib": server,
        "gpu_free_mib": gpu.get("memory_free_mb"),
        "gpu_used_mib": gpu.get("memory_used_mb"),
        "gpu_total_mib": gpu.get("memory_total_mb"),
    }


def peaks(samples):
    result = {}
    for key in ("host_available_mib", "python_rss_mib", "server_rss_mib",
                "gpu_free_mib", "gpu_used_mib"):
        fn = min if key in ("host_available_mib", "gpu_free_mib") else max
        values = [s[key] for s in samples if s[key] is not None]
        result[fn.__name__ + "_" + key] = fn(values) if values else None
    result["samples"] = len(samples)
    return result


def run_case(q, enabled, generate, *, sampling_seed=None):
    analysis = analyze_question(q)
    marker = "/think" if analysis.reasoning_mode == "thinking" else "/no_think"
    history = [{"role": "user", "content": q + "\n" + marker}]
    memory = build_question_analysis_context(analysis)
    started = time.perf_counter()
    advice = sinapse.consult(q, analysis) if enabled else sinapse.Consultation()
    lookup_ms = round((time.perf_counter() - started)*1000, 3)
    answer = advice.verified_answer or generate(
        history, memory_context=memory, local_evidence=advice.context,
        sampling_seed=sampling_seed)
    if not answer.strip():
        raise ValueError("Resposta vazia")
    return {"question": q, "answer": answer, "seed": sampling_seed,
            "enabled": enabled, "direct": bool(advice.verified_answer),
            "prepared_evidence": advice.context,
            "lookup_ms": lookup_ms, "chars": len(answer),
            "seconds": round(time.perf_counter() - started, 4)}


def monitor(stop, samples):
    while not stop.is_set():
        samples.append(sample())
        stop.wait(0.5)


def run_pair_test(generate, repeats):
    rows = []
    for turn in range(repeats):
        for i, question in enumerate(QUESTIONS):
            # Mesma semente no par; variar entre perguntas e rodadas.
            seed = 1234 + turn * len(QUESTIONS) + i
            # Inverter quem começa para reduzir o efeito do cache de prefixos.
            for enabled in ((False, True) if (turn+i)%2 == 0 else (True, False)):
                samples = [sample()]
                stop = threading.Event()
                thread = threading.Thread(target=monitor, args=(stop, samples), daemon=True)
                thread.start()
                try:
                    row = run_case(question, enabled, generate, sampling_seed=seed)
                finally:
                    stop.set()
                    thread.join(timeout=5)
                if thread.is_alive():
                    raise RuntimeError("Amostrador não encerrou.")
                samples.append(sample())
                row.update(case=i+1, round=turn+1, **peaks(samples))
                rows.append(row)
                print(f"{len(rows)}/{len(QUESTIONS)*repeats*2} | SINAPSE={enabled} | {row['seconds']} s",
                      flush=True)
    return rows


def check_environment():
    cfg = local.load_local_config()
    # O ensaio precisa ser dono da instância para medir o encerramento.
    for port in (8765, int(cfg["port"])):
        with socket.socket() as sock:
            sock.settimeout(.5)
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                raise RuntimeError(f"Porta {port} em uso. Encerre a AlexIA para medir início e fechamento.")
    if not local.get_local_status().get("model_installed"):
        raise RuntimeError("Modelo local ausente ou incompleto. Nenhum download foi iniciado.")
    return cfg


def measure(repeats):
    if not 1 <= repeats <= 5:
        raise ValueError("Use de uma a cinco repetições.")
    cfg = check_environment()
    report = {"before": sample(), "ram_total_mib": round(psutil.virtual_memory().total/MIB),
              "logical_processors": psutil.cpu_count(), "context_size": cfg["context_size"],
              "gpu_layers_configured": cfg["gpu_layers"], "repeats": repeats,
              "limits": ("Mede respostas fixas, sem histórico nem pesquisa. A semente solicitada é igual em cada par; "
                         "respostas diretas não usam amostragem. O texto é salvo localmente para avaliação, "
                         "sem nota automática de qualidade. RSS por processo e "
                         "VRAM global amostrada, sem atribuição exclusiva à AlexIA. "
                         "Picos entre amostras podem passar despercebidos.")}
    try:
        report["warmup"] = run_case("Responda apenas OK.", False, local.generate_reply)
        if local._process is None or local._process.poll() is not None:
            raise RuntimeError("Não foi possível confirmar a propriedade do servidor.")
        rows = run_pair_test(local.generate_reply, repeats)
        report["rows"] = rows
        for enabled in (False, True):
            subset = [r for r in rows if r["enabled"] == enabled]
            # Comparar apenas os pares que exigem o modelo nos dois modos.
            direct_ids = {r["case"] for r in rows if r["direct"]}
            paired = [r["seconds"] for r in subset if r["case"] not in direct_ids]
            report["on" if enabled else "off"] = {
                "median_model_seconds": statistics.median(paired) if paired else None,
                "direct_responses": sum(r["direct"] for r in subset),
            }
        time.sleep(2)
        report["idle"] = sample()
    finally:
        owned = local._process
        if owned is not None and owned.poll() is None:
            local.stop_local_server()
    time.sleep(2)
    report["after_close"] = sample()
    report["confirmed_exit"] = owned is not None and owned.poll() is not None
    report["reserve"] = reserve(rows, report["ram_total_mib"], report["before"]["gpu_total_mib"])
    # Levantamento de arquivos apenas no ensaio voluntário, depois das medições.
    report["storage"] = storage(ROOT)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=2)
    args = parser.parse_args()
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    try:
        report = measure(args.repeats)
    except (OSError, RuntimeError, ValueError, local.LocalModelError) as exc:
        raise SystemExit(f"Medição não concluída. {exc}") from exc
    path = LOGS_DIR / datetime.now().strftime("sinapse-hardware-%Y%m%d-%H%M%S.json")
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for name in ("ram", "vram"):
        minimum = report["reserve"][name + "_min_free_percent"]
        if minimum is not None:
            print(f"{name.upper()} livre mínima nos pares: {minimum}% (referência de 20%).")
    disk = report["storage"]
    print(f"Instalação: {disk['installation_bytes']/1e9:.2f} GB (orçamento de 40 GB).")
    if disk["skipped_entries"]:
        print("Leitura parcial. Links, junções ou entradas inacessíveis ficaram de fora.")
    if disk["drive_free_bytes"] is not None:
        print(f"Unidade: {disk['drive_free_bytes']/1e9:.2f} GB livres (referência de 18 GB).")
    print("Relatório local salvo em", path)
