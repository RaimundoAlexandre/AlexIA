"""Local evidence for Python code review before model generation.

The source is never executed or changed. Syntax recovery is limited and
conditional: any secondary findings apply only to a temporary parsed copy.
"""
from __future__ import annotations

import ast
import re
import unicodedata
import warnings

from backend.analysis.python_code_validation import (
    MAX_BLOCK_CHARS,
    _python_blocks,
    validate_python_answer,
)

MAX_REVIEW_CHARS = 12000
MAX_REVIEW_BLOCKS = 3
MAX_CONTEXT_CHARS = 2400
MAX_RECOVERY_EDITS = 3

_REVIEW = re.compile(
    r"\b(?:analis\w*|revis\w*|corrij\w*|corrig\w*|verifi\w*|"
    r"identifi\w*|expliqu\w*|depur\w*|erro\w*|bug\w*|"
    r"review|debug|fix|explain|analyze|analyse|correct)\b"
)


def _parse(source: str) -> ast.Module:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        return ast.parse(source, filename="<python-review>")


def _recover_for_analysis(source: str) -> tuple[str, ast.Module | None, tuple[int, ...]]:
    """Try only compiler-indicated missing colons on single-line headers."""
    lines = source.splitlines()
    edits: list[int] = []
    for attempt in range(MAX_RECOVERY_EDITS + 1):
        candidate = "\n".join(lines)
        try:
            return candidate, _parse(candidate), tuple(edits)
        except SyntaxError as exc:
            index = (exc.lineno or 0) - 1
            if (
                attempt == MAX_RECOVERY_EDITS
                or exc.msg != "expected ':'"
                or not 0 <= index < len(lines)
                or index + 1 in edits
            ):
                break
            line = lines[index].rstrip()
            # Do not guess the position in comments, multiline headers or strings.
            if (
                "#" in line
                or not re.match(r"^\s*(?:(?:async\s+)?(?:def|for|with)|if|elif|else|while|try|except|finally|class|match|case)\b", line)
                or line.endswith(":")
                or exc.offset not in {len(line), len(line) + 1}
            ):
                break
            lines[index] = line + ":"
            edits.append(index + 1)
        except (ValueError, RecursionError, MemoryError, OverflowError):
            break
    return source, None, ()


def _literal_zero_divisors(tree: ast.Module) -> list[int]:
    """Concrete built-in arithmetic risks; no flow or name inference."""
    return [
        node.lineno for node in ast.walk(tree)
        if (isinstance(node, ast.BinOp)
            and isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod))
            and isinstance(node.left, ast.Constant)
            and type(node.left.value) in {int, float, bool}
            and isinstance(node.right, ast.Constant)
            and type(node.right.value) in {int, float, bool}
            and node.right.value == 0)
    ][:3]


def _semantic_facts(tree: ast.Module) -> list[str]:
    """Retrieve documented language facts relevant to AST constructs.

    These are conditional language semantics, not inferred runtime types.
    Never assume that a name referring to a builtin was not rebound.
    """
    nodes = list(ast.walk(tree))
    calls = {
        node.func.id
        for node in nodes
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    ops = {type(node.op) for node in nodes if isinstance(node, ast.BinOp)}
    facts: list[str] = []
    if "input" in calls:
        facts.append("A função nativa input() retorna str; int() converte texto numérico válido e pode levantar ValueError. Referência: https://docs.python.org/3/library/functions.html#input")
    if ast.Mult in ops:
        facts.append("str * int e int * str são operações válidas: repetem o texto. Não diagnostique TypeError só por essa combinação; pode ser erro lógico se o objetivo for multiplicação numérica. Referência: https://docs.python.org/3/library/stdtypes.html#common-sequence-operations")
    if ast.Add in ops:
        facts.append("str + str concatena; str + int não faz conversão implícita e levanta TypeError. Verifique os tipos antes de concluir. Referência: https://docs.python.org/3/reference/expressions.html#binary-arithmetic-operations")
    if ast.Div in ops or ast.FloorDiv in ops:
        facts.append("Com operandos inteiros, / produz float e // produz divisão pelo piso; não são equivalentes. Referência: https://docs.python.org/3/reference/expressions.html#binary-arithmetic-operations")
    if "range" in calls:
        facts.append("range() nativo exclui o limite final; seus elementos são inteiros. Referência: https://docs.python.org/3/library/stdtypes.html#ranges")
    if any(isinstance(node, ast.JoinedStr) for node in nodes):
        facts.append("A AST reconhece f-string sintaticamente válida na cópia analisada. Nome inexistente dentro de chaves é problema de resolução de nome, não de sintaxe da f-string. Referência: https://docs.python.org/3/reference/lexical_analysis.html#f-strings")
    if any(isinstance(node, ast.Compare) and any(isinstance(op, (ast.Is, ast.IsNot)) for op in node.ops) for node in nodes):
        facts.append("is/is not verificam identidade de objetos; ==/!= comparam igualdade, não são equivalentes. Referência: https://docs.python.org/3/reference/expressions.html#is-not")
    if any(isinstance(node, ast.Subscript) for node in nodes):
        facts.append("Sequências nativas usam índices a partir de zero e aceitam índices negativos válidos; índices fora dos limites podem levantar IndexError. Referência: https://docs.python.org/3/library/stdtypes.html#common-sequence-operations")
    return facts[:6]


def build_python_review_context(question: str) -> str:
    if not isinstance(question, str) or len(question) > MAX_REVIEW_CHARS:
        return ""
    if chr(96) * 3 not in question and "~~~" not in question:
        return ""
    blocks = list(_python_blocks(question))
    if not blocks or len(blocks) > MAX_REVIEW_BLOCKS:
        return ""
    # Intent is derived from prose outside the fenced source, not code/comments.
    prose: list[str] = []
    fence = None
    from backend.analysis.python_code_validation import _FENCE
    for line in question.splitlines():
        match = _FENCE.fullmatch(line)
        if fence is None:
            if match:
                fence = match.group(1)
            else:
                prose.append(line)
        elif match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence) and not match.group(2).strip():
            fence = None
    text = "".join(c for c in unicodedata.normalize("NFKD", " ".join(prose).casefold()) if not unicodedata.combining(c))
    if not _REVIEW.search(text):
        return ""
    result = [
        "ANÁLISE ESTÁTICA DO CÓDIGO ORIGINAL (evidências locais, não execução):",
        "Diferencie erro comprovado, risco condicional e comportamento válido. Não invente erros de indentação, operadores ou formatação. Não afirme que o código foi executado nem garanta sua execução. Use as referências locais para fundamentar a explicação. Diagnósticos são parciais; respeite o objetivo do usuário.",
    ]
    facts: list[str] = []
    for index, (source, closed, _) in enumerate(blocks, 1):
        if not closed or not source.strip() or len(source) > MAX_BLOCK_CHARS:
            result.append(f"Bloco {index}: análise incompleta (bloco vazio, aberto ou excessivo).")
            continue
        fence_text = chr(96) * 3
        wrapped = f"{fence_text}python\n{source}\n{fence_text}"
        report = validate_python_answer(wrapped, " ".join(prose))
        result.append(f"Bloco {index}, original:")
        if report.issues:
            for issue in report.issues[:4]:
                result.append(f"Linha {issue.line or '?'}: {issue.detail}")
        if any(issue.kind == "syntax" for issue in report.issues):
            candidate, tree, edits = _recover_for_analysis(source)
            if tree is None or not edits:
                result.append("Sintaxe impede análise adicional confiável; não conclua sobre erros não verificados.")
                continue
            result.append("Cópia temporária: inserção de ':' nas linhas " + ", ".join(map(str, edits)) + ". Diagnósticos seguintes são condicionais a essa recuperação; o original não foi modificado.")
            secondary = validate_python_answer(f"{fence_text}python\n{candidate}\n{fence_text}", " ".join(prose))
            for issue in secondary.issues[:4]:
                result.append(f"Linha {issue.line or '?'} (após recuperação): {issue.detail}")
            if not secondary.issues:
                result.append("Após recuperação, nenhum diagnóstico adicional de sintaxe ou nomes.")
        else:
            try:
                tree = _parse(source)
            except (SyntaxError, ValueError, RecursionError, MemoryError, OverflowError):
                continue
        zero_lines = _literal_zero_divisors(tree)
        if zero_lines:
            scope = " (após recuperação)" if any(issue.kind == "syntax" for issue in report.issues) else ""
            for line in zero_lines:
                result.append(f"Bloco {index}, linha {line}{scope}: operação numérica com divisor literal zero levanta ZeroDivisionError se avaliada. Verifique se o fluxo alcança a expressão; não confunda com erro de sintaxe.")
        elif not report.issues:
            result.append("Nenhum problema detectado nas verificações disponíveis; isso não comprova a lógica.")
        for fact in _semantic_facts(tree):
            if fact not in facts:
                facts.append(fact)
    if any("Nome " in line and "sem definição acessível" in line for line in result):
        facts.insert(0, "Nome não resolvido pode causar NameError; não confunda com erro de sintaxe. Referência: https://docs.python.org/3/library/exceptions.html#NameError")
    if facts:
        result.append("Semântica oficial aplicável (resumos locais, tipos nativos se não redefinidos; respeite a versão solicitada; não alegue consulta online):")
        result.extend(facts[:6])
    # Preserve whole lines, no truncated diagnostic or source injection.
    bounded: list[str] = []
    size = 0
    for line in result:
        if size + len(line) + 1 > MAX_CONTEXT_CHARS:
            bounded.append("Outras evidências omitidas por limite de contexto.")
            break
        bounded.append(line)
        size += len(line) + 1
    return "\n".join(bounded)
