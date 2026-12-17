"""Verificadores determinísticos para um subconjunto de perguntas completas.

Só recebem números extraídos por gramáticas fechadas. Nenhum trecho da
pergunta é executado como Python ou SQL.
"""
from __future__ import annotations

import math
import re
import sqlite3
from contextlib import closing
from fractions import Fraction
from statistics import mean, median

GUIDANCE = {
    "hardware": "Distinga memória física, compartilhada e unidades. Não infira a configuração atual.",
    "programacao": "Confira versão, efeito e retorno. Diferencie análise de execução.",
    "matematica": "Confira hipóteses e unidades. Peça dados ausentes.",
    "dados": "Confira dialeto, nulos e ordem. Não suponha o esquema real.",
}
_NUMBER = r"(?:0|[1-9][0-9]{0,8})"
_INT = rf"-?{_NUMBER}"
_ASK = r"(?:(?:calcule|calcular|quanto e|quanto vale|qual e|qual|determine) )?(?:a )?"
_LEGS = re.compile(
    rf"{_ASK}hipotenusa(?: de um triangulo retangulo)?(?: em python)? "
    rf"(?:com |para |de |dos |se )?(?:os )?catetos(?: sao| de| iguais a)?[: ]+"
    rf"({_NUMBER}) (?:e|por) ({_NUMBER})(?: em python)?"
)
_MEDIAN = re.compile(
    rf"{_ASK}mediana(?: de| dos numeros| dos valores)?[: ]+"
    rf"({_INT}(?:(?:, |; ?| e ){_INT}){{1,30}})"
)
_MEAN = re.compile(
    rf"{_ASK}media(?: aritmetica)?(?: de| dos numeros| dos valores)?[: ]+"
    rf"({_INT}(?:(?:, |; ?| e ){_INT}){{1,30}})"
)
_RANGE = re.compile(
    rf"(?:em python,? )?(?:o que (?:retorna|gera|produz)|qual (?:e )?o resultado de) "
    rf"(list\()?range\( *({_INT}(?: *, *{_INT}){{0,2}}) *\)(\))?(?: em python)?"
)
_COUNT = re.compile(
    r"(?:no sqlite,? )?(?:qual (?:e )?a diferenca entre |explique )"
    r"count\(\*\) e count\(([a-z_][a-z0-9_]{0,31})\)(?: no sqlite)?"
)
_CONFLICT = "As verificações locais divergiram. Não consegui confirmar o resultado."


def _hypotenuse(a: int, b: int, python: bool) -> str:
    if not a or not b:
        return "Os dois catetos precisam ter comprimento positivo. Quais são as medidas corretas?"
    square = a*a + b*b
    root = math.isqrt(square)
    checked = math.hypot(a, b)
    if not math.isclose(checked, math.sqrt(square), rel_tol=1e-14):
        return _CONFLICT
    if root * root == square:
        value = str(root)
    else:
        value = f"√{square} ≈ {checked:.4f}".replace(".", ",")
    answer = f"**Hipotenusa = {value}**. Pelo teorema de Pitágoras, c² = {a}² + {b}² = {square}."
    if python:
        answer += (f"\n\n```python\nimport math\n\n"
                   f"hipotenusa = math.hypot({a}, {b})\nprint(hipotenusa)\n```")
    return answer


def _mathematics(text: str, keys: set[str]) -> str | None:
    if "pitagoras" in keys and re.fullmatch(
            rf"{_ASK}hipotenusa com (?:um |o )?cateto (?:de )?{_NUMBER}", text):
        return "Conhecer apenas um cateto não determina a hipotenusa. Quanto mede o outro cateto?"
    if "pitagoras" in keys and (m := _LEGS.fullmatch(text)):
        python = "python" in text
        if python and "python-hipotenusa" not in keys:
            return None
        return _hypotenuse(int(m[1]), int(m[2]), python)
    if "raiz-inteira" in keys and (m := re.fullmatch(
            rf"{_ASK}raiz quadrada inteira de ({_NUMBER})", text)):
        n = int(m[1])
        root = math.isqrt(n)
        if not root**2 <= n < (root + 1)**2:
            return _CONFLICT
        return f"**{root}**, pois {root}² ≤ {n} < {root + 1}²."
    if "media" in keys and (m := _MEAN.fullmatch(text)):
        values = [int(v) for v in re.findall(_INT, m[1])]
        result = Fraction(sum(values), len(values))
        if not math.isclose(float(result), mean(values)):
            return _CONFLICT
        return f"**Média = {result}**. A soma dos {len(values)} valores é {sum(values)}."
    if "mediana" in keys and (m := _MEDIAN.fullmatch(text)):
        values = sorted(map(int, re.findall(_INT, m[1])))
        left, right = values[(len(values)-1)//2], values[len(values)//2]
        result = Fraction(left + right, 2)
        if result != median(values):
            return _CONFLICT
        explanation = (f"O termo central é {left}." if len(values) % 2 else
                       f"Os termos centrais são {left} e {right}. A mediana é a média desses dois valores.")
        value = str(result) if result.denominator == 1 else f"{float(result):.1f}".replace(".", ",")
        return f"**Mediana = {value}**. {explanation}"
    return None


def _programming(text: str, keys: set[str]) -> str | None:
    if "python-range" not in keys or not (m := _RANGE.fullmatch(text)):
        return None
    if bool(m[1]) != bool(m[3]):
        return None
    args = [int(v) for v in m[2].split(",")]
    if len(args) == 3 and args[-1] == 0:
        return "O passo de `range` não pode ser zero. Em Python isso causa `ValueError`."
    seq = range(*args)
    if len(seq) > 24:
        size = f"{len(seq)} valores, de {seq[0]} a {seq[-1]}, com passo {seq.step}"
    else:
        size = f"`{list(seq)}`"
    if m[1]:
        return f"A lista resultante é {size}." if len(seq) <= 24 else f"A lista teria {size}."
    return f"Em Python 3, o retorno é um objeto `range`. Ao percorrê-lo, você obtém {size}."


def _database(text: str, keys: set[str]) -> str | None:
    if "sqlite-count" not in keys or not (m := _COUNT.fullmatch(text)):
        return None
    if m[1] in {"true", "false", "current_date", "current_time", "current_timestamp"}:
        return None
    # Consulta fixa com valores sintéticos. O identificador nunca entra no SQL.
    with closing(sqlite3.connect(":memory:")) as db:
        result = db.execute(
            "WITH t(x) AS (VALUES (7),(NULL),(7)) SELECT count(*),count(x),count(NULL) FROM t"
        ).fetchone()
    if result != (3, 2, 0):
        return _CONFLICT
    if m[1] == "null":
        return ("No SQLite, `COUNT(*)` conta as linhas. A expressão `NULL` nunca tem valor, "
                "então `COUNT(NULL)` sempre dá zero. No teste local com três linhas, "
                f"os resultados foram **{result[0]}** e **{result[2]}**.")
    return (f"No SQLite, `COUNT(*)` conta todas as linhas. `COUNT({m[1]})` conta apenas as que "
            f"têm um valor diferente de `NULL` nessa coluna.\n\nEm um teste local com "
            f"`7, NULL, 7`, os resultados foram **{result[0]}** e **{result[1]}**, respectivamente.")


_UNITS = {"bytes": 1, "kb": 1000, "mb": 10**6, "gb": 10**9,
          "kib": 1024, "mib": 2**20, "gib": 2**30}
_LABELS = {"bytes": "bytes", "kb": "kB", "mb": "MB", "gb": "GB",
           "kib": "KiB", "mib": "MiB", "gib": "GiB"}


def _hardware(text: str, keys: set[str]) -> str | None:
    if not keys & {"binario", "decimal"}:
        return None
    unit = r"(bytes|[kmg]i?b)"
    m = re.fullmatch(rf"(?:converta |converter )?({_NUMBER}) {unit} (?:em|para) {unit}", text)
    if not m:
        return None
    n, source, target = m.groups()
    result = Fraction(int(n) * _UNITS[source], _UNITS[target])
    if result * _UNITS[target] != int(n) * _UNITS[source]:
        return _CONFLICT
    value = str(result) if result.denominator == 1 else str(float(result)).replace(".", ",")
    sign = "=" if result.denominator == 1 else "≈"
    return f"**{n} {_LABELS[source]} {sign} {value} {_LABELS[target]}**."


_CHECKS = {"hardware": _hardware, "matematica": _mathematics, "programacao": _programming, "dados": _database}


def _plain_question(text: str) -> str:
    """Remove only external copy formatting. Keep operators, digits and extra instructions."""
    text = text.strip().strip("\u200b\ufeff").strip()
    if text.startswith("> "):
        text = text[2:].strip()
    for left, right in (("**", "**"), ("“", "”"), ('"', '"')):
        if text.startswith(left) and text.endswith(right):
            text = text[len(left):-len(right)].strip()
            break
    return " ".join(text.split()).rstrip("?.!").rstrip()


def verify(original: str, normalized: str, areas: set[str], keys: set[str]) -> str | None:
    if "hardware" in areas and re.search(r"\b[kKmMgG][iI]?b\b", original):
        return None  # b pode representar bits. Nunca converter como bytes.
    if "python-range" in keys and any(
        token not in {"range", "list"}
        for token in re.findall(r"\b(?:list|range)(?=\()", original, flags=re.I)
    ):
        return None
    text = _plain_question(normalized)
    results = {result for area, check in _CHECKS.items() if area in areas
               and (result := check(text, keys))}
    if len(results) > 1:
        return _CONFLICT
    return next(iter(results), None)
