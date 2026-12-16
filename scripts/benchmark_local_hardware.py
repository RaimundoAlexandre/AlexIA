"""Benchmark local de inferência para o hardware Windows do usuário.

Executa gerações reais no llama.cpp já configurado pela AlexIA, reutilizando o
Qwen3-8B-GGUF. Não chama Tavily, Google, YouTube ou qualquer API externa.
Não altera parâmetros de produção, arquivos de configuração ou banco de dados.

Por padrão: 1 aquecimento + 40 gerações medidas (4 cenários x 10 repetições).
O aquecimento é informado separadamente, pois pode incluir a inicialização do modelo.
"""

from __future__ import annotations

import json
import logging
import math
import platform
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.analysis.question_analyzer import (  # noqa: E402
    analyze_question,
    build_question_analysis_context,
)
from backend.core.paths import LOGS_DIR  # noqa: E402
from backend.providers.local import (  # noqa: E402
    LocalModelError,
    generate_reply,
    load_local_config,
)


TEST_CASES = (
    {
        "name": "greeting",
        "questions": (
            "Bom dia!",
            "Olá, bom dia.",
            "Bom dia! Como vai?",
            "Oi, bom dia.",
            "Bom dia. Tudo bem?",
        ),
        "description": "Saudação curta; referência de baixa complexidade.",
    },
    {
        "name": "short_explanation",
        "questions": (
            "Explique brevemente o que é uma variável em Python.",
            "Em poucas palavras, o que é uma variável no Python?",
            "Defina variável em Python de forma simples.",
            "Para que serve uma variável em Python? Responda brevemente.",
            "Explique de modo direto o conceito de variável em Python.",
        ),
        "description": "Explicação curta e direta.",
    },
    {
        "name": "factual_local_only",
        "questions": (
            "Quando o McDonald's foi fundado? Responda em uma frase.",
            "Em que ano o McDonald's foi fundado? Seja breve.",
            "Quem fundou o McDonald's e em que ano? Resuma.",
            "Informe o ano de fundação do McDonald's em uma frase.",
            "Quando surgiu o McDonald's? Responda objetivamente.",
        ),
        "description": "Geração factual local sem pesquisa externa; não avalia veracidade.",
    },
    {
        "name": "comparison_local_only",
        "questions": (
            "Compare brevemente o 14-Bis e o Demoiselle, destacando as diferenças principais.",
            "Quais são as principais diferenças entre o 14-Bis e o Demoiselle? Resuma.",
            "Explique de forma breve como o 14-Bis e o Demoiselle se diferenciavam.",
            "Compare a configuração do 14-Bis com a do Demoiselle em poucas frases.",
            "O que diferencia o 14-Bis do Demoiselle? Seja objetivo.",
        ),
        "description": "Comparação com prompt maior; sem pesquisa externa e sem avaliar veracidade.",
    },
)


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(fraction * len(ordered)) - 1))
    return ordered[index]


def _gpu_snapshot() -> dict[str, Any] | None:
    executable = "nvidia-smi"
    query = [
        executable,
        "--query-gpu=name,memory.total,memory.used,memory.free,utilization.gpu,temperature.gpu,driver_version",
        "--format=csv,noheader,nounits",
    ]
    try:
        completed = subprocess.run(
            query,
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    line = next((item.strip() for item in completed.stdout.splitlines() if item.strip()), "")
    if not line:
        return None
    parts = [part.strip() for part in line.split(",")]
    if len(parts) < 7:
        return {"raw": line}
    return {
        "name": parts[0],
        "memory_total_mb": parts[1],
        "memory_used_mb": parts[2],
        "memory_free_mb": parts[3],
        "utilization_percent": parts[4],
        "temperature_c": parts[5],
        "driver_version": parts[6],
    }


def _hardware_snapshot() -> dict[str, Any]:
    import psutil

    frequency = psutil.cpu_freq()
    memory = psutil.virtual_memory()
    return {
        "platform": platform.platform(),
        "windows_version": platform.version(),
        "processor_reported": platform.processor(),
        "logical_cores": psutil.cpu_count(logical=True),
        "physical_cores": psutil.cpu_count(logical=False),
        "cpu_frequency_mhz": round(frequency.current, 1) if frequency else None,
        "ram_total_mb": round(memory.total / (1024 * 1024)),
        "ram_available_mb": round(memory.available / (1024 * 1024)),
        "ram_used_percent": memory.percent,
        "gpu": _gpu_snapshot(),
    }


def _run_generation(question: str) -> tuple[float, int]:
    analysis = analyze_question(question)
    marker = "/think" if analysis.reasoning_mode == "thinking" else "/no_think"
    history = [{"role": "user", "content": question.rstrip() + "\n" + marker}]
    memory_context = build_question_analysis_context(analysis)

    started = time.perf_counter()
    answer = generate_reply(history, memory_context=memory_context)
    elapsed = time.perf_counter() - started
    if not isinstance(answer, str) or not answer.strip():
        raise RuntimeError("O modelo retornou uma resposta vazia.")
    return elapsed, len(answer)


def _summarize(samples: list[dict[str, Any]]) -> dict[str, Any]:
    times = [float(item["elapsed_seconds"]) for item in samples]
    return {
        "runs": len(times),
        "mean_seconds": round(statistics.fmean(times), 3),
        "median_seconds": round(statistics.median(times), 3),
        "p95_seconds": round(_percentile(times, 0.95), 3),
        "min_seconds": round(min(times), 3),
        "max_seconds": round(max(times), 3),
    }


def run_benchmark(repeats: int) -> dict[str, Any]:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
    log_path = LOGS_DIR / f"benchmark-local-provider-{run_id}.log"

    provider_logger = logging.getLogger("backend.providers.local")
    provider_logger.setLevel(logging.INFO)
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    provider_logger.addHandler(handler)

    config = load_local_config()
    report: dict[str, Any] = {
        "benchmark": "AlexIA Windows local inference",
        "timestamp": timestamp,
        "configured_model_path": str(config.get("model_path")),
        "configured_context_size": config.get("context_size"),
        "configured_gpu_layers": config.get("gpu_layers"),
        "configured_threads": config.get("threads"),
        "configured_max_tokens": config.get("max_tokens"),
        "external_network_calls": 0,
        "local_llama_http_calls": "prompt tokenization and generation use localhost only",
        "external_search_calls": 0,
        "production_config_changed": False,
        "hardware_before": _hardware_snapshot(),
    }

    try:
        warmup_started = time.perf_counter()
        warmup_question = "Responda somente: teste de inicialização concluído."
        warmup_seconds, warmup_chars = _run_generation(warmup_question)
        report["warmup"] = {
            "total_seconds": round(time.perf_counter() - warmup_started, 3),
            "generation_seconds": round(warmup_seconds, 3),
            "answer_characters": warmup_chars,
            "note": "Pode incluir a inicialização sob demanda do llama-server e do modelo.",
        }

        samples: list[dict[str, Any]] = []
        for case in TEST_CASES:
            for repeat in range(1, repeats + 1):
                question = case["questions"][(repeat - 1) % len(case["questions"])]
                elapsed, answer_chars = _run_generation(question)
                samples.append({
                    "case": case["name"],
                    "repeat": repeat,
                    "elapsed_seconds": round(elapsed, 3),
                    "answer_characters": answer_chars,
                })
                print(
                    f"[{len(samples):02d}/{len(TEST_CASES) * repeats:02d}] "
                    f"{case['name']} #{repeat}: {elapsed:.2f}s",
                    flush=True,
                )

        summaries: dict[str, Any] = {}
        for case in TEST_CASES:
            selected = [item for item in samples if item["case"] == case["name"]]
            summaries[case["name"]] = {
                "description": case["description"],
                **_summarize(selected),
            }

        report["measured_generations"] = len(samples)
        report["samples"] = samples
        report["summary_by_case"] = summaries
        report["overall"] = _summarize(samples)
        report["hardware_after"] = _hardware_snapshot()
        report["provider_timing_log"] = str(log_path)
        report["limitations"] = [
            "Mede a inferência local com Qwen3 e o prompt atual da AlexIA.",
            "Não mede a latência da pesquisa Tavily nem o pipeline HTTP completo.",
            "Os testes factuais/comparativos são apenas cargas de desempenho, não avaliação de precisão.",
            "As perguntas variam ligeiramente para evitar repetir exatamente o mesmo prompt em todos os ciclos.",
            "A primeira inicialização é separada das medições repetidas.",
            "A API de pesquisa externa não é chamada e nenhuma pergunta é enviada à internet.",
        ]
        return report
    finally:
        provider_logger.removeHandler(handler)
        handler.close()


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repeats",
        type=int,
        default=10,
        help="Repetições por cenário (padrão: 10; máximo: 20).",
    )
    args = parser.parse_args()
    if not 1 <= args.repeats <= 20:
        parser.error("--repeats deve ficar entre 1 e 20.")

    try:
        report = run_benchmark(args.repeats)
    except (LocalModelError, OSError, RuntimeError, ValueError) as exc:
        print(f"Falha no benchmark local: {exc}", file=sys.stderr)
        return 1

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    output_path = LOGS_DIR / f"benchmark-hardware-{timestamp}.json"
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print("\nResumo do benchmark:")
    print(json.dumps({
        "hardware": report["hardware_before"],
        "warmup": report["warmup"],
        "overall": report["overall"],
        "summary_by_case": report["summary_by_case"],
        "report_path": str(output_path),
        "timing_log": report["provider_timing_log"],
    }, ensure_ascii=False, indent=2))
    print("\nNenhuma API externa foi chamada. Nenhuma configuração de produção foi alterada.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
