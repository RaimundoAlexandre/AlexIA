"""Verificadores determinísticos para um subconjunto de perguntas completas.

Só recebem números extraídos por gramáticas fechadas. Nenhum trecho da
pergunta é executado como Python ou SQL.
"""
from __future__ import annotations

import math
import re
import sqlite3
from contextlib import closing
from decimal import Decimal, localcontext
from fractions import Fraction
from statistics import mean, median

GUIDANCE = {
    "hardware": "Distinga memória física, compartilhada, unidades e interfaces. Não infira a configuração atual.",
    "windows": "Distinga comportamento padrão de configuração específica. Não presuma acesso ao PC nem execute alterações.",
    "fisica": "Preserve as condições físicas da referência. Diferencie grandezas e não inverta causa e efeito.",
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
    exact = root * root == square
    if exact:
        answer = f"A hipotenusa mede **{root}**."
        calculation = f"√{square} = {root}"
    else:
        rounded = f"{checked:.4f}".replace(".", ",")
        answer = f"A hipotenusa mede aproximadamente **{rounded}**."
        calculation = f"√{square} ≈ {rounded}"
    if python:
        # O comentário só indica a saída quando o resultado é exato.
        output = f"  # {checked}" if exact else ""
        answer += (" Em Python, basta passar os dois catetos para `math.hypot()`."
                   f"\n\n```python\nimport math\n\nhipotenusa = math.hypot({a}, {b})\n"
                   f"print(hipotenusa){output}\n```")
    separator = "\n\n" if python else " "
    return (f"{answer}{separator}Pelo teorema de Pitágoras, a soma {a}² + {b}² dá {square}, que é o quadrado da hipotenusa. "
            f"Para encontrar a medida do lado, tiramos a raiz dessa soma e obtemos {calculation}.")



def _mathematics(text: str, keys: set[str]) -> str | None:
    if "pitagoras" in keys and re.fullmatch(
            rf"{_ASK}hipotenusa com (?:um |o )?cateto (?:de )?{_NUMBER}", text):
        return "Para calcular a hipotenusa, preciso das duas medidas. Quanto mede o outro cateto?"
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
        if root**2 == n:
            return f"A raiz quadrada é exatamente **{root}**, porque {root}² = {n}."
        return (f"A raiz quadrada inteira de {n} é **{root}**. "
                f"Isso porque {root}² = {root**2} ainda cabe em {n}, mas {root+1}² = {(root+1)**2} já passa desse valor.")
    if "media" in keys and (m := _MEAN.fullmatch(text)):
        values = [int(v) for v in re.findall(_INT, m[1])]
        result = Fraction(sum(values), len(values))
        if not math.isclose(float(result), mean(values)):
            return _CONFLICT
        return (f"A média é **{result}**. Somando os {len(values)} números, você chega a {sum(values)}. "
                f"Depois, é só dividir esse total por {len(values)}.")
    if "mediana" in keys and (m := _MEDIAN.fullmatch(text)):
        values = sorted(map(int, re.findall(_INT, m[1])))
        left, right = values[(len(values)-1)//2], values[len(values)//2]
        result = Fraction(left + right, 2)
        if result != median(values):
            return _CONFLICT
        if len(values) % 2:
            explanation = "Ao colocar os números em ordem, esse é o valor que fica bem no meio."
        else:
            explanation = (f"Em ordem crescente, os dois números do meio são {left} e {right}. "
                           "Como a quantidade é par, usamos a média desses dois.")
        value = str(result) if result.denominator == 1 else f"{float(result):.1f}".replace(".", ",")
        return f"A mediana é **{value}**. {explanation}"
    return None


def _programming(text: str, keys: set[str]) -> str | None:
    if "python-range" not in keys or not (m := _RANGE.fullmatch(text)):
        return None
    if bool(m[1]) != bool(m[3]):
        return None
    args = [int(v) for v in m[2].split(",")]
    if len(args) == 3 and args[-1] == 0:
        return ("O Python lança um `ValueError` porque o passo é zero. "
                "Use um passo positivo para subir ou negativo para descer.")
    seq = range(*args)
    as_list = bool(m[1])
    if not seq:
        answer = ("Você recebe uma lista vazia, `[]`." if as_list else
                  "Você recebe um objeto `range` vazio. Se usar `list()`, o resultado será `[]`.")
        if seq.start == seq.stop:
            return f"{answer} O início e o limite são iguais, e o limite fica de fora."
        needed = "negativo" if seq.start > seq.stop else "positivo"
        return f"{answer} Para ir de `{seq.start}` em direção a `{seq.stop}`, o passo precisa ser {needed}."
    if len(seq) > 24:
        prefix = "A lista teria" if as_list else "Você recebe um objeto `range` com"
        return f"{prefix} {len(seq)} valores. Começa em `{seq.start}` e termina em `{seq[-1]}`, com passo `{seq.step}`."
    if as_list:
        answer = f"Você vai obter `{list(seq)}`."
    else:
        answer = f"Você recebe um objeto `range`. Se usar `list()`, vai obter `{list(seq)}`."
    if len(args) == 1:
        return f"{answer} Quando você passa só o limite, o Python começa no zero e para antes de `{seq.stop}`."
    if seq.step == 1:
        return f"{answer} A contagem começa em `{seq.start}` e para antes de `{seq.stop}`."
    direction = "descer" if seq.step < 0 else "subir"
    step = abs(seq.step)
    following = seq[-1] + seq.step
    reason = ("mas ele fica de fora porque é o limite final do `range()`"
              if following == seq.stop else f"que já passa do limite `{seq.stop}`")
    return (f"{answer} O `{seq.step}` faz a contagem {direction} de {step} em {step}. "
            f"O próximo número seria `{following}`, {reason}.")


# Lista conservadora de palavras-chave SQLite (lang_keywords.html); não
# afirmar que todas são inválidas como identificadores em qualquer contexto.
_SQL_SPECIAL_IDENTIFIERS = frozenset("""
abort action add after all alter always analyze and as asc attach autoincrement
before begin between by cascade case cast check collate column commit conflict
constraint create cross current current_date current_time current_timestamp
database default deferrable deferred delete desc detach distinct do drop each
else end escape except exclude exclusive exists explain fail filter first
following for foreign from full generated glob group groups having if ignore
immediate in index indexed initially inner insert instead intersect into is
isnull join key last left like limit match materialized natural no not nothing
notnull null nulls of offset on or order others outer over partition plan pragma
preceding primary query raise range recursive references regexp reindex release
rename replace restrict returning right rollback row rows savepoint select set
table temp temporary then ties to transaction trigger unbounded union unique
update using vacuum values view virtual when where window with without
true false rowid oid _rowid_
""".split())


def _database(text: str, keys: set[str]) -> str | None:
    if "sqlite-count" not in keys or not (m := _COUNT.fullmatch(text)):
        return None
    # O exemplo sintético não pode pressupor o significado de uma palavra-chave,
    # constante ou alias implícito de ROWID. NULL é tratado separadamente.
    if m[1] != "null" and m[1] in _SQL_SPECIAL_IDENTIFIERS:
        return None
    # Consulta fixa com valores sintéticos. O identificador nunca entra no SQL.
    with closing(sqlite3.connect(":memory:")) as db:
        result = db.execute(
            "WITH t(x) AS (VALUES (7),(NULL),(7)) SELECT count(*),count(x),count(NULL),count(0) FROM t"
        ).fetchone()
        empty_result = db.execute(
            "WITH t(x) AS (VALUES (7),(''),(NULL),(7)) SELECT count(*),count(x) FROM t"
        ).fetchone()
    if result != (3, 2, 0, 3) or empty_result != (4, 3):
        return _CONFLICT
    if m[1] == "null":
        return (f"Se a tabela tiver três linhas, `COUNT(*)` retorna **{result[0]}**, mas `COUNT(NULL)` retorna **{result[2]}**. "
                "Isso acontece porque você passou o próprio `NULL` como expressão, "
                "então nenhuma linha tem um valor para contar.")
    if m[1] == "preco":
        return ("Imagine que você cadastrou três produtos e deixou um deles sem preço (`NULL`). "
                f"`COUNT(*)` conta os **{result[0]} produtos**, enquanto `COUNT(preco)` conta "
                f"só os **{result[1]} que têm preço**.\n\nUm preço igual a zero também entra na contagem.")
    return (f"Imagine que a coluna `{m[1]}` tenha os valores `7, NULL, 7`. "
            f"`COUNT(*)` conta as **{result[0]} linhas**. Já `COUNT({m[1]})` ignora o `NULL` "
            f"e conta **{result[1]} valores**. O `7` entra na conta duas vezes. "
            f"Uma string vazia (`''`) também conta: se for acrescentada como quarta linha, "
            f"`COUNT(*)` será {empty_result[0]} e `COUNT({m[1]})` será {empty_result[1]}.")


# Narrow continuation of a previously explicit SQLite COUNT comparison.
_COUNT_VALUE = re.compile(
    r"e se (?:o valor d[oa] |o campo |a coluna |o |a )?"
    r"([a-z_][a-z0-9_]{0,31}) (?:for|contiver|tiver|conter) "
    r"(?:uma? )?(string vazia|texto vazio|''|\"\"|null|zero|0)"
)


def verify_count_value_followup(
    original: str, normalized: str, previous: str, previous_normalized: str,
    keys: set[str],
) -> str | None:
    """Verify only a named value in the adjacent, explicit COUNT comparison."""
    if "sqlite-count" not in keys:
        return None
    prior = _COUNT.fullmatch(_plain_question(previous_normalized))
    current = _COUNT_VALUE.fullmatch(_plain_question(normalized))
    if not prior or not current or prior[1] != current[1] or prior[1] in _SQL_SPECIAL_IDENTIFIERS:
        return None
    # Normalized identifiers must never silently replace the original SQL name.
    raw_prior = re.search(r"count\(([^()]*)\)(?: no sqlite)?$",
                          _plain_question(previous), re.IGNORECASE | re.ASCII)
    raw_current = _COUNT_VALUE.fullmatch(_plain_question(original).lower())
    if (not raw_prior or not raw_prior[1].isascii() or raw_prior[1].lower() != prior[1]
            or not original.isascii() or not raw_current or raw_current[1] != prior[1]):
        return None
    value = None if current[2] == "null" else 0 if current[2] in {"zero", "0"} else ""
    expected = 0 if value is None else 1
    with closing(sqlite3.connect(":memory:")) as db:
        checked = db.execute("WITH t(x) AS (VALUES (?)) SELECT count(*),count(x) FROM t",
                             (value,)).fetchone()
    if checked != (1, expected):
        return _CONFLICT
    column = raw_prior[1]
    if value is None:
        label, explanation = "NULL", "é um valor nulo; COUNT(coluna) não o conta"
    elif value == 0:
        label, explanation = "0", "é um valor não nulo, por isso entra na contagem"
    else:
        label, explanation = "''", "é uma string vazia, não é NULL; por isso entra na contagem"
    return (f"`{label}` {explanation}. Em SQLite, essa linha acrescenta "
            f"**1** a `COUNT(*)` e **{checked[1]}** a `COUNT({column})`. "
            "Os totais da tabela dependem das outras linhas.")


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
    # Todos os fatores são produtos de potências de 2 e 5. A expansão decimal
    # termina, inclusive ao converter entre unidades binárias e decimais.
    with localcontext() as ctx:
        ctx.prec = 48
        value = format(Decimal(result.numerator) / result.denominator, "f").replace(".", ",")
    origin = "byte" if source == "bytes" and n == "1" else _LABELS[source]
    destination = "byte" if target == "bytes" and result == 1 else _LABELS[target]
    if source == target:
        return f"Você já está usando a mesma unidade. O valor continua sendo **{n} {origin}**."
    verb = "equivale" if n == "1" else "equivalem"
    answer = f"{n} {origin} {verb} a **{value} {destination}**."
    larger, smaller = sorted((source, target), key=_UNITS.get, reverse=True)
    factor, remainder = divmod(_UNITS[larger], _UNITS[smaller])
    if remainder:
        return (f"{answer} A diferença vem do tamanho de cada unidade. "
                f"Cada {origin} tem {_UNITS[source]} bytes e cada {destination} tem {_UNITS[target]} bytes.")
    operation = "multiplicar" if source == larger else "dividir"
    return (f"{answer} Como cada {_LABELS[larger]} tem {factor} {_LABELS[smaller]}, "
            f"é só {operation} {n} por {factor}.")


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


def _bit_byte_conversion(original: str, keys: set[str]) -> str | None:
    """Conversão fechada: preserve rigorosamente o B maiúsculo e o b minúsculo."""
    if not keys & {"decimal", "binario"}:
        return None
    units = {"kb": 1000, "Mb": 10**6, "Gb": 10**9,
             "kB": 8000, "KB": 8000, "MB": 8*10**6, "GB": 8*10**9,
             "KiB": 8*2**10, "MiB": 8*2**20, "GiB": 8*2**30}
    unit = "(?:" + "|".join(units) + ")"
    m = re.fullmatch(
        rf"(?i:converta |converter )?({_NUMBER}) ({unit}) (?i:em|para) ({unit})"
        r"(?i: e explique a diferen[cç]a entre essas unidades)?",
        _plain_question(original),
    )
    if not m:
        return None
    n, source, target = m.groups()
    if not (source.endswith("b") or target.endswith("b")):
        return None
    result = Fraction(int(n) * units[source], units[target])
    with localcontext() as ctx:
        ctx.prec = 48
        value = format(Decimal(result.numerator) / result.denominator, "f").replace(".", ",")
    verb = "equivale" if n == "1" else "equivalem"
    return (f"{n} {source} {verb} a **{value} {target}**. "
            "O b minúsculo representa bit; B maiúsculo representa byte. "
            "Cada byte contém 8 bits. Prefixos decimais usam potências de 1.000 "
            "e prefixos binários, quando presentes, usam potências de 1.024.")


def verify(original: str, normalized: str, areas: set[str], keys: set[str]) -> str | None:
    if "hardware" in areas and re.search(r"\b[kKmMgG][iI]?b\b", original):
        return _bit_byte_conversion(original, keys)  # Nunca normalizar b para B.
    text = _plain_question(normalized)
    if "python-range" in keys and _RANGE.fullmatch(text):
        # Normalização de linguagem natural não equivale à normalização NFKC
        # de identificadores Python. Confira a expressão na grafia original.
        calls = re.findall(r"\b\w+(?=\()", _plain_question(original))
        expected = ["list", "range"] if _RANGE.fullmatch(text)[1] else ["range"]
        if calls != expected:
            return None
    if "matematica" in areas and re.search(r"\d\s*!", original):
        # Um ponto de exclamação junto a um número pode ser fatorial, e não
        # pontuação. Não transforme a expressão em um inteiro diferente.
        return None
    if "sqlite-count" in keys and (match := _COUNT.fullmatch(text)):
        # A busca pode remover acentos; a expressão SQL nunca deve fazê-lo.
        raw = re.search(r"count\(([^()]*)\)(?: no sqlite)?$",
                        _plain_question(original), re.IGNORECASE | re.ASCII)
        if raw is None or not raw[1].isascii() or raw[1].lower() != match[1]:
            return None
    results = {result for area, check in _CHECKS.items() if area in areas
               and (result := check(text, keys))}
    if len(results) > 1:
        return _CONFLICT
    return next(iter(results), None)
