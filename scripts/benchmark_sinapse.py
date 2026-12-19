"""Experimento local com dados sintéticos. Não usa pastas da instalação."""
import argparse
import json
import platform
import sqlite3
import statistics
import sys
import tempfile
import time
from contextlib import closing
from datetime import date
from pathlib import Path
from unittest.mock import patch

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.analysis.question_analyzer import analyze_question  # noqa: E402
from backend.memory import sinapse  # noqa: E402

AREAS = 6
PER_AREA = 10000
RUNS = 1000


def distribution(times):
    times = sorted(times)
    return {"median_ms": round(statistics.median(times), 5),
            "p95_ms": round(times[(95 * len(times) - 1) // 100], 5)}


def create(path, areas):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE fact(area INTEGER, term TEXT, note TEXT, "
                   "PRIMARY KEY(area,term)) WITHOUT ROWID")
        for area in areas:
            db.executemany("INSERT INTO fact VALUES(?,?,?)",
                           ((area, f"tema{i}", f"{area}-{i} " + "amostra " * 20)
                            for i in range(PER_AREA)))


def read(path, areas, term):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return [row[0] for area in areas for row in db.execute(
            "SELECT note FROM fact WHERE area=? AND term=?", (area, term))]


def compare(folder):
    unified = folder / "unico.db"
    shards = [folder / f"{n}.db" for n in range(AREAS)]
    create(unified, range(AREAS))
    for i, path in enumerate(shards):
        create(path, [i])
    report = {"bytes_unified": unified.stat().st_size,
              "bytes_separate": sum(p.stat().st_size for p in shards)}
    # Mesmo conjunto de chaves. A estratégia de varredura também abre as áreas
    # que não interessam. Nenhuma estratégia mede a classificação da pergunta.
    for count in (1, 2):
        samples = {k: [] for k in ("unificado", "todos", "seletivo")}
        for i in range(RUNS):
            wanted = [(i + j) % AREAS for j in range(count)]
            token = (i * 709) % PER_AREA
            term = f"tema{token}"
            order = list(samples)
            for method in order[i % 3:] + order[:i % 3]:
                start = time.perf_counter_ns()
                if method == "unificado":
                    found = read(unified, wanted, term)
                else:
                    selected = range(AREAS) if method == "todos" else wanted
                    found = [note for a in selected
                             for note in read(shards[a], [a], term) if a in wanted]
                samples[method].append((time.perf_counter_ns() - start) / 1e6)
                if sorted(s.split()[0] for s in found) != sorted(f"{a}-{token}" for a in wanted):
                    raise AssertionError(method)
        report[f"{count}_areas"] = {k: distribution(v) for k, v in samples.items()}
    return report


def lookup(folder):
    process = psutil.Process()
    before = process.memory_info().rss
    samples = {}
    questions = [
        ("programacao", "Como funciona range em Python?", 1),
        ("matematica", "Calcule a mediana dos dados.", 1),
        ("dados", "Como funciona COUNT no SQLite?", 1),
        ("hardware", "Explique VRAM compartilhada e dedicada.", 1),
        ("duas_areas", "Como calcular a hipotenusa em Python?", 2),
        ("sem_assunto", "Bom dia!", 0),
        ("sem_evidencia", "O que é um gerador em Python?", 0),
    ]
    with (patch.object(sinapse, "INDEXES", folder / "indices"),
          patch.object(sinapse, "REVISION_STORE", folder / "revision-store")):
        sinapse._prepare.cache_clear()
        for label, question, expected in questions:
            # A análise já é produzida pela AlexIA antes de entrar no SINAPSE.
            analysis = analyze_question(question)
            times = []
            for i in range(RUNS + 1):
                start = time.perf_counter_ns()
                context = sinapse.context_for(question, analysis)
                times.append((time.perf_counter_ns() - start) / 1e6)
                if context.count("https://") != expected:
                    raise AssertionError(f"{label}: confira a validade e seleção dos pacotes")
            samples[label] = {"first_ms": round(times[0], 4), "chars": len(context),
                              **distribution(times[1:])}
        samples["rss_delta_bytes"] = process.memory_info().rss - before
        samples["indexes_bytes"] = sum(p.stat().st_size for p in sinapse.INDEXES.glob("*.sqlite3"))
        samples["sources_bytes"] = sum(p.stat().st_size for p in sinapse.PACKS.glob("*.json"))
        sinapse._prepare.cache_clear()
    return samples


def compare_direct_reuse(cases, consult, revision, iterations=RUNS):
    """Offline experiment only: compare verified answers, never cache model output."""
    if not cases or iterations < 1:
        raise ValueError("Informe casos e um número positivo de iterações.")
    saved = {}
    previous = None
    hits = direct = 0
    baseline_times = []
    replay_times = []
    hit_times = []
    miss_times = []
    for i in range(iterations):
        question, expected = cases[i % len(cases)]
        for method in (("baseline", "replay") if i % 2 == 0 else ("replay", "baseline")):
            start = time.perf_counter_ns()
            if method == "baseline":
                baseline = consult(question).verified_answer
                baseline_times.append((time.perf_counter_ns() - start) / 1e6)
            else:
                current = revision()
                if current != previous:
                    saved.clear()
                    previous = current
                hit = expected is not None and question in saved
                if hit:
                    replay = saved[question]
                    hits += 1
                else:
                    replay = consult(question).verified_answer
                    if expected is not None and replay and expected in replay:
                        saved[question] = replay
                elapsed = (time.perf_counter_ns() - start) / 1e6
                replay_times.append(elapsed)
                (hit_times if hit else miss_times).append(elapsed)
        if baseline != replay:
            raise AssertionError("Reutilização divergiu da consulta direta.")
        if expected is None:
            if baseline is not None:
                raise AssertionError("Caso de controle passou a produzir resposta direta.")
        else:
            if not baseline or expected not in baseline:
                raise AssertionError("Resultado determinístico esperado não confirmado.")
            direct += 1
    return {
        "iterations": iterations, "direct_answers": direct, "hits": hits,
        "misses": iterations - hits, "peak_possible_entries": len(cases),
        "baseline": distribution(baseline_times), "replay": distribution(replay_times),
        "hits_only": distribution(hit_times) if hit_times else None,
        "misses_only": distribution(miss_times) if miss_times else None,
        "qwen_calls_saved_for_direct_answers": 0,
        "scope": "Experimento offline com perguntas fixas; não é cache de produção.",
    }


def direct_reuse(folder):
    # Cases and independent expected fragments from the deterministic specialists.
    cases = (
        ("Calcule a média de 2, 3 e 4.", "**3**"),
        ("Calcule a hipotenusa com catetos 3 e 4.", "**5**"),
        ("Em Python, o que retorna list(range(2, 9, 3))?", "[2, 5, 8]"),
        ("Converta 2 GiB para MiB.", "**2048 MiB**"),
        ("Explique append e extend em Python.", None),
        ("O que é um gerador em Python?", None),
    )
    analyses = {q: analyze_question(q) for q, _ in cases}

    def revision():
        # Conservative experimental guard: exact bytes of all six packs and date.
        # It includes disk reads, unlike an optimistic dictionary-only benchmark.
        return (date.today(), tuple((area, (sinapse.PACKS / f"{area}.json").read_bytes())
                                   for area in sorted(sinapse.ROUTES)))

    with (patch.object(sinapse, "INDEXES", folder / "reuse-indices"),
          patch.object(sinapse, "REVISION_STORE", folder / "revision-store")):
        sinapse._prepare.cache_clear()
        try:
            # Warm both the preparation and SQLite paths before sampling.
            for question, _ in cases:
                sinapse.consult(question, analyses[question])
            return compare_direct_reuse(
                cases, lambda q: sinapse.consult(q, analyses[q]), revision
            )
        finally:
            sinapse._prepare.cache_clear()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--direct-reuse-only", action="store_true",
                        help="Compara consulta direta e reutilização experimental, sem Qwen.")
    args = parser.parse_args()
    # Executar na própria unidade a avaliar, inclusive em um pendrive.
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
        folder = Path(directory).resolve()
        report = {"os": platform.system(), "python": platform.python_version(),
                  "sqlite": sqlite3.sqlite_version, "iterations": RUNS}
        if args.direct_reuse_only:
            report["direct_reuse"] = direct_reuse(folder)
        else:
            report.update(pilot=lookup(folder), synthetic_records=PER_AREA * AREAS,
                          storage=compare(folder))
        print(json.dumps(report, indent=2))
