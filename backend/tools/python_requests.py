"""Explicit execution requests: never infer executable code from model output/history."""
from __future__ import annotations

import ast
import json
import re

from backend.tools import python_executor

_PREFIX = re.compile(
    r"\A\s*(?:(?:voc[eê]\s+)?(?:consegue|pode|poderia)\s+)?"
    r"(?:execut(?:e|ar|a)|rod(?:e|ar|a))\s+"
    r"(?:(?:o\s+seguinte|este|esse|o|meu)\s+)?"
    r"(?P<language>c[oó]digo(?:\s+(?:em\s+)?python)?|(?:em\s+)?python)"
    r"(?:\s+(?:para\s+mim|pra\s*mim|por\s+favor|aqui))?"
    r"(?=\s|[:?]|$)\s*[:?]?\s*", re.IGNORECASE,
)
_FENCE = re.compile(r"(?P<fence>```|~~~)[ \t]*(?:python|py)[ \t]*\r?\n"
                    r"(?P<code>.*?)\r?\n(?P=fence)[ \t]*\Z", re.IGNORECASE | re.DOTALL)


def extract(question: str) -> str | None:
    """None: not our request; empty: explicit Python request without unambiguous code."""
    match = _PREFIX.match(question)
    if match is None:
        return None
    rest = question[match.end():].strip()
    block = _FENCE.fullmatch(rest)
    if block:
        code = block["code"]
        if re.search(r"(?m)^\s*(?:```|~~~)", code):
            return ""
        return code if code.strip() and len(code) <= python_executor.MAX_SOURCE else ""
    if "python" not in match["language"].casefold():
        return None
    if rest.startswith("`") and rest.endswith("`") and rest.count("`") == 2:
        rest = rest[1:-1]
    if not rest or len(rest) > python_executor.MAX_SOURCE:
        return ""
    # AST is used only to distinguish inline code from prose. Never eval/exec it.
    # Fenced source can contain syntax errors, which the actual worker reports.
    try:
        tree = ast.parse(rest)
    except (SyntaxError, ValueError, RecursionError):
        return ""
    if not tree.body or all(isinstance(n, ast.Expr) and isinstance(n.value, (ast.Name, ast.Constant))
                            for n in tree.body):
        return ""
    return rest


def _literal_output(value: str) -> str:
    # The frontend interprets Markdown fences. Prevent guest output closing one.
    normalized = value.replace("\r\n", "\n").replace("\r", "\n")
    for fence in ("```", "~~~"):
        if not re.search(r"(?m)^\s*" + re.escape(fence) + r"\s*$", normalized):
            return fence + "text\n" + normalized + "\n" + fence
    return "```text\n" + json.dumps(value, ensure_ascii=True) + "\n```"


def answer(code: str, *, authorized: bool, local_provider: bool, retry: bool = False) -> str:
    if retry:
        return ("Não repeti a execução automaticamente. Envie um novo pedido explícito "
                "com o código se quiser executá-lo novamente.")
    if not code:
        return ("Não executei nenhum código. Envie um único bloco Python completo, "
                "identificado como Python, junto com o pedido de execução.")
    if not local_provider or not authorized:
        return ("Não executei o código. A execução requer o provedor local e a aba ativa "
                "da AlexIA. A validação estática não equivale à execução.")
    if not python_executor.status()["available"]:
        return ("Não executei o código: o executor Python isolado está desativado ou não preparado. "
                "Posso explicar o resultado esperado, mas isso não equivale a executar o código.")
    try:
        result = python_executor.execute(code)
    except (python_executor.ExecutorUnavailable, python_executor.ExecutorBusy, ValueError):
        return ("Não obtive um resultado de execução confirmado do ambiente Python isolado. "
                "O código pode não ter sido iniciado ou pode ter sido interrompido.")
    if result["trapped"]:
        parts = ["A execução no Python isolado foi interrompida."]
    elif result["exit_code"] == 0:
        parts = ["Código executado no ambiente Python isolado (WASI)."]
    elif result["exit_code"] is None:
        parts = ["O executor retornou um estado inconclusivo; não há confirmação de conclusão."]
    else:
        parts = [f"O código foi executado, mas terminou com erro (código de saída {result['exit_code']})."]
    if result["stdout"]:
        parts.append("**Saída padrão (stdout):**\n" + _literal_output(result["stdout"]))
    else:
        parts.append("Nenhuma saída padrão registrada.")
    if result["stderr"]:
        parts.append("**Saída de erros (stderr):**\n" + _literal_output(result["stderr"]))
    if result["truncated"]:
        parts.append("A saída foi limitada pelo executor.")
    return "\n\n".join(parts)


def _pasted_program(source: str) -> bool:
    """Conservative UI shortcut. Never infer a program from parts of a conversation."""
    if (not 0 < len(source) <= python_executor.MAX_SOURCE
            or not re.search(r"(?m)^[ \t]*(?:async[ \t]+)?(?:def|class)\s+|\b(?:print|input)\s*\(", source)):
        return False
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return False
    # A trailing word (e.g. "Explique") can parse as a standalone Python name.
    if any(isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Name) for stmt in tree.body):
        return False
    return any(isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
               for stmt in tree.body) or any(
        isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        and n.func.id in ("print", "input") for n in ast.walk(tree)
    )


def console_source(question: str) -> str | None:
    """Prepare a single block for a click in the UI. Never execute on the host."""
    question = question.strip()
    match = re.match(
        r"(?i)^(?:testa|teste|testar|executa|execute|roda|rode)\s+"
        r"(?:(?:este|esse|o|meu)\s+)?c[oó]digo[ \t]*[:,?]?\s*\n(?P<source>[\s\S]+)$",
        question,
    )
    source = match["source"].strip() if match else question
    if _FENCE.fullmatch(source):
        code = extract("Execute Python: " + source)
        return code if code or match else None
    if match and (len(source) > python_executor.MAX_SOURCE or
                  re.search(r"(?m)^\s*(?:```|~~~)", source)):
        return ""
    if _pasted_program(source):
        return source
    return extract(re.sub(r"(?i)^test(?:a|e|ar)\s+", "Execute ", question))


def console_answer(code: str, *, authorized: bool) -> str:
    if not authorized:
        return "A execução de Python requer o provedor local e a aba ativa."
    if not code or re.search(r"(?m)^\s*(?:```|~~~)", code):
        return "Envie um único bloco de código identificado como Python."
    return "```python\n" + code + "\n```"
