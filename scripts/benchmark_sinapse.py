"""Experimento local com dados sintéticos. Não usa pastas da instalação."""
import json
import platform
import sqlite3
import statistics
import sys
import tempfile
import time
from contextlib import closing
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
    with patch.object(sinapse, "INDEXES", folder / "indices"):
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


if __name__ == "__main__":
    # Executar na própria unidade a avaliar, inclusive em um pendrive.
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
        folder = Path(directory).resolve()
        print(json.dumps({"os": platform.system(), "python": platform.python_version(),
                          "sqlite": sqlite3.sqlite_version, "iterations": RUNS,
                          "pilot": lookup(folder), "synthetic_records": PER_AREA * AREAS,
                          "storage": compare(folder)}, indent=2))
