"""Reproducible SINAPSE cases and independent, bounded response oracles."""
import json
import random
import re
from collections import Counter
from fractions import Fraction
from decimal import Decimal, localcontext

from scripts.acceptance.ledger import validate_manifest

SEED = 20261217
FIXTURE_DAY = "2026-12-17"
DISTRIBUTION = {"range": 500, "mean": 400, "median": 350, "integer_root": 300,
                "hypotenuse": 300, "units": 350, "sqlite_count": 40, "abstention": 260}


def build_cases(seed=SEED):
    rng = random.Random(seed)
    cases = []

    def add(scenario, question, oracle, expected):
        cases.append({"id": f"sinapse:{len(cases)+1:04d}", "family": "sinapse",
                      "scenario": scenario, "inputs": {"question": question, "expected": expected},
                      "oracle": oracle})

    def sequence(args):
        # Independent integer stepping; do not use the function being checked.
        start, stop, step = (0, args[0], 1) if len(args) == 1 else (*args, 1) if len(args) == 2 else args
        if step == 0:
            return "range_error", None
        values, n = [], start
        while (n < stop if step > 0 else n > stop):
            values.append(n)
            n += step
        if len(values) > 24:
            return "range_summary", [len(values), values[0], values[-1], step]
        return "range_list", values

    ranges = ([[i] for i in range(100)]
              + [[i-50, i-50+(i%29)+1] for i in range(100)]
              + [[i-50, i+5, i%7+1] for i in range(100)]
              + [[i+30, i-10, -(i%7+1)] for i in range(100)]
              + [[i, i-5, 2] for i in range(50)]
              + [[i, i+1, 0] for i in range(50)])
    for args in ranges:
        oracle, expected = sequence(args)
        add("range", "Em Python, o que retorna list(range(" + ", ".join(map(str, args)) + "))?", oracle, expected)

    for i in range(400):
        center = i-200
        offsets = [j+1 for j in range(i%5+1)]
        values = [center + d for offset in offsets for d in (-offset, offset)]
        delta = i%3
        values.append(center+delta)
        rng.shuffle(values)
        expected = Fraction(center) + Fraction(delta, len(values))
        add("mean", "Calcule a média dos números " + ", ".join(map(str, values)) + ".", "number", str(expected))

    for i in range(350):
        center = i-175
        gap = i%5+1
        values = [center-3*gap, center-gap, center, center+gap, center+3*gap]
        expected = Fraction(center)
        if i%2:
            values.remove(center)
            values.append(center+gap+1)
            values.append(center+4*gap)
            # For six sorted values, the middle pair is center+gap, center+gap+1.
            expected = Fraction(2*(center+gap)+1, 2)
        rng.shuffle(values)
        add("median", "Calcule a mediana dos números " + ", ".join(map(str, values)) + ".", "number", str(expected))

    for i in range(300):
        root = i*3
        n = root*root + i%(2*root+1)
        add("integer_root", f"Qual a raiz quadrada inteira de {n}?", "number", str(root))

    for i in range(150):
        factor = i+1
        add("hypotenuse", f"Calcule a hipotenusa com catetos {3*factor} e {4*factor}.", "number", str(5*factor))
    for i in range(150):
        a, b = i+151, i+152
        with localcontext() as ctx:
            ctx.prec = 40
            expected = str(Decimal(a*a+b*b).sqrt().quantize(Decimal("0.0001")))
        add("hypotenuse", f"Calcule a hipotenusa com catetos {a} e {b}.", "number", expected)

    # Factors in bits, explicitly distinguishing SI and IEC and case.
    factors = {"GB": 8000000000, "MB": 8000000, "kB": 8000,
               "GiB": 8589934592, "MiB": 8388608, "KiB": 8192,
               "Gb": 1000000000, "Mb": 1000000}
    pairs = [("GiB", "MiB"), ("MiB", "KiB"), ("GB", "MB"), ("MB", "kB"),
             ("GiB", "GB"), ("Gb", "GB"), ("MB", "Mb")]
    for source, target in pairs:
        for i in range(50):
            n = i+1
            expected = str(Fraction(n*factors[source], factors[target]))
            add("units", f"Converta {n} {source} para {target}.", "unit", [expected, target])

    # Include ordinary identifiers, NULL and reserved/implicit identifiers.
    names = ["preco", "quantidade", "saldo", "idade", "nota", "codigo", "a", "x",
             "x_1", "_valor", "valor2", "nome", "categoria", "total", "produto", "cliente",
             "ano", "mes", "dia", "peso", "altura", "custo", "estoque", "taxa", "valor",
             "id", "observacao", "vazio", "desconto", "null"]
    for name in names:
        add("sqlite_count", f"No SQLite, explique COUNT(*) e COUNT({name}).", "count", [3, 0 if name == "null" else 2])
    for name in ("select", "true", "false", "rowid", "_rowid_", "oid", "from", "where", "group", "order"):
        add("sqlite_count", f"No SQLite, explique COUNT(*) e COUNT({name}).", "none", None)

    for i in range(60):
        add("abstention", f"Em Python, o que retorna list(RANGE({i}))?", "none", None)
        add("abstention", f"Calcule a média dos números 2, {i}!", "none", None)
    for i in range(40):
        add("abstention", f"Em Python, o que retorna list(range({i})?", "none", None)
    for i in range(50):
        add("abstention", f"Pesquise na internet o resultado de range({i}) em Python.", "none", None)
        add("abstention", f"Em Python 2.7, o que retorna list(range({i}))?", "none", None)

    if Counter(c["scenario"] for c in cases) != DISTRIBUTION:
        raise AssertionError("Distribuição SINAPSE incorreta")
    if len({c["inputs"]["question"] for c in cases}) != len(cases):
        raise AssertionError("Perguntas repetidas")
    validate_manifest(cases)
    return cases


def _number(text):
    if not re.fullmatch(r"-?\d+(?:[,.]\d+|/\d+)?", text):
        raise ValueError("Número inválido")
    return Fraction(text.replace(",", "."))


def check_answer(case, answer):
    """Check the primary result, not any incidental number in the explanation."""
    oracle = case["oracle"]
    expected = case["inputs"]["expected"]
    if oracle == "none":
        return answer is None
    if not isinstance(answer, str) or len(answer) > 16000:
        return False
    body, separator, source = answer.partition("\n\nFontes · ")
    if "https://" in body or "SINAPSE" in body:
        return False
    if oracle in {"unit", "count"}:
        if not separator or "https://" not in source:
            return False
    elif separator:
        return False
    try:
        if oracle == "number":
            match = re.search(r"\*\*([^*]+)\*\*", body)
            return match is not None and _number(match[1]) == Fraction(expected)
        if oracle == "unit":
            match = re.search(r"\*\*([^* ]+) ([^* ]+)\*\*", body)
            return match is not None and match[2] == expected[1] and _number(match[1]) == Fraction(expected[0])
        if oracle == "range_list":
            match = re.search(r"`(\[[^`]*\])`", body)
            values = json.loads(match[1]) if match else None
            return isinstance(values, list) and all(type(n) is int for n in values) and values == expected
        if oracle == "range_summary":
            match = re.search(r"(\d+) valores\. Começa em `(-?\d+)` e termina em `(-?\d+)`, com passo `(-?\d+)`", body)
            return match is not None and list(map(int, match.groups())) == expected
        if oracle == "range_error":
            return "`ValueError`" in body and "passo é zero" in body
        if oracle == "count":
            values = re.findall(r"\*\*(\d+)(?: [^*]+)?\*\*", body)
            return list(map(int, values[:2])) == expected
    except (ValueError, ZeroDivisionError, OverflowError):
        return False
    raise ValueError("Oráculo desconhecido")
