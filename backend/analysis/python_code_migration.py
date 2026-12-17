"""Limited documented API migrations; never execute or import the user's code."""
from __future__ import annotations

import ast
import re

from backend.analysis.python_code_validation import (
    _dotted, _python_blocks, _request_prose, _PILLOW_VERSION,
    requests_working_python_solution, validate_python_answer, annotate_python_answer,
)

MAX_SOURCE = 12000
_REFERENCE = "https://pillow.readthedocs.io/en/stable/deprecations.html#font-size-and-offset-methods"
# Source API -> replacement API and coordinate pairs for bbox dimensions.
_MIGRATIONS = {
    "PIL.draw.textsize": ("textbbox", (2, 0), (3, 1)),
    "PIL.draw.multiline_textsize": ("multiline_textbbox", (2, 0), (3, 1)),
}


def build_documented_migration(question: str) -> str | None:
    """Preserve original source except for one recognized measurement assignment.

    Only explicit compatibility/correction requests and simple straight-line
    Pillow programs qualify. Complex scopes, arguments, additional changes
    ambiguous versions and consumers of legacy dimensions use the ordinary
    model path; equivalence of the old and new measurements is not assumed.
    """
    if len(question) > MAX_SOURCE or not requests_working_python_solution(question):
        return None
    prose = _request_prose(question)
    versions = {int(match.group(1)) for match in _PILLOW_VERSION.finditer(prose)}
    if len(versions) != 1 or min(versions) < 10:
        return None
    if not re.search(r"\b(?:compatib\w*|migr\w*|atualiz\w*)\b", prose):
        return None
    if re.search(r"\b(?:exat\w*|identic\w*|pixel a pixel|mesmos valores|sem alterar|alem de|adicione|acrescente|otimize|centralize|traduz\w*|refator\w*|teste|execute|nao use|sem usar)\b", prose):
        return None
    blocks = list(_python_blocks(question))
    if len(blocks) != 1 or not blocks[0][1]:
        return None
    source = blocks[0][0]
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    bindings: dict[str, str] = {}
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    names.update(alias.asname or alias.name.split(".")[0] for node in ast.walk(tree)
                 if isinstance(node, (ast.Import, ast.ImportFrom)) for alias in node.names)
    lines = source.splitlines()
    edit = None
    migrated_targets: set[str] = set()
    allowed_imports = {"PIL", "PIL.Image", "PIL.ImageDraw", "PIL.ImageFont"}
    constructors = {
        "PIL.Image.new": "PIL.image",
        "PIL.ImageDraw.Draw": "PIL.draw",
        "PIL.ImageFont.truetype": "PIL.font",
    }
    for statement in tree.body:
        # Old textsize height included the vertical offset; bbox height does not.
        # Do not silently substitute metrics that may affect later behavior.
        if edit is not None and any(
            isinstance(node, ast.Name) and node.id in migrated_targets
            and isinstance(node.ctx, ast.Load)
            for node in ast.walk(statement)
        ):
            return None
        if isinstance(statement, (ast.Import, ast.ImportFrom)):
            if edit is not None:
                return None
            if isinstance(statement, ast.ImportFrom) and (statement.level or statement.module not in allowed_imports):
                return None
            for alias in statement.names:
                full = statement.module + "." + alias.name if isinstance(statement, ast.ImportFrom) else alias.name
                if full not in allowed_imports:
                    return None
                key = alias.asname or alias.name.split(".")[0]
                bindings[key] = full if isinstance(statement, ast.ImportFrom) or alias.asname else alias.name.split(".")[0]
            continue
        if isinstance(statement, ast.Expr):
            value = statement.value
            if edit is None or not isinstance(value, ast.Call):
                return None
            if _dotted(value.func, bindings) not in {"PIL.draw.text", "PIL.draw.multiline_text", "PIL.image.save", "PIL.image.show"}:
                return None
            if any(isinstance(n, (ast.Call, ast.NamedExpr)) and n is not value for n in ast.walk(value)):
                return None
            continue
        if not isinstance(statement, ast.Assign) or len(statement.targets) != 1:
            return None
        target, value = statement.targets[0], statement.value
        if not isinstance(value, ast.Call):
            return None
        name = _dotted(value.func, bindings)
        if name in constructors and isinstance(target, ast.Name) and edit is None:
            if any(isinstance(n, (ast.Call, ast.NamedExpr, ast.Starred)) and n is not value for n in ast.walk(value)):
                return None
            if any(k.arg is None for k in value.keywords):
                return None
            bindings[target.id] = constructors[name]
            continue
        if name not in _MIGRATIONS or edit is not None:
            return None
        if not isinstance(target, (ast.Tuple, ast.List)) or len(target.elts) != 2:
            return None
        if not all(isinstance(item, ast.Name) for item in target.elts):
            return None
        width, height = (item.id for item in target.elts)
        if width == height or not isinstance(value.func, ast.Attribute) or not isinstance(value.func.value, ast.Name):
            return None
        if statement.lineno != statement.end_lineno or ast.get_source_segment(source, statement) != lines[statement.lineno - 1]:
            return None
        if len(value.args) != 1 or not isinstance(value.args[0], ast.Constant) or not isinstance(value.args[0].value, str):
            return None
        if len(value.keywords) != 1 or value.keywords[0].arg != "font":
            return None
        font = value.keywords[0].value
        if not isinstance(font, ast.Name) or bindings.get(font.id) != "PIL.font":
            return None
        if name == "PIL.draw.textsize" and "\n" in value.args[0].value:
            return None
        # A replacement must not invalidate a receiver used later.
        if width in bindings or height in bindings:
            return None
        temporary = "_alexia_bbox"
        while temporary in names:
            temporary += "_"
        replacement, horizontal, vertical = _MIGRATIONS[name]
        receiver = value.func.value.id
        text = ast.get_source_segment(source, value.args[0])
        if text is None:
            return None
        migrated_targets = {width, height}
        edit = (statement.lineno - 1, [
            f"{temporary} = {receiver}.{replacement}((0, 0), {text}, font={font.id})",
            f"{width} = {temporary}[{horizontal[0]}] - {temporary}[{horizontal[1]}]",
            f"{height} = {temporary}[{vertical[0]}] - {temporary}[{vertical[1]}]",
        ], value.func.attr, replacement)
    if edit is None:
        return None
    line, replacement_lines, old, new = edit
    lines[line:line + 1] = replacement_lines
    fence = chr(96) * 3
    code = f"{fence}python\n" + "\n".join(lines) + f"\n{fence}"
    report = validate_python_answer(code, question)
    if not report.passed:
        return None
    answer = (
        f"O método {old}() foi removido no Pillow 10.0. "
        f"Para obter as dimensões da caixa delimitadora, use {new}(), "
        "que retorna as coordenadas (esquerda, topo, direita, base).\n\n"
        "### Código corrigido\n\n" + code +
        "\n\n**Alterações:** a largura é calculada por direita menos esquerda; "
        "a altura, por base menos topo. As demais instruções foram preservadas. "
        "textlength() mede o avanço do texto e não fornece as duas dimensões. "
        "A altura do método antigo incluía o deslocamento vertical: "
        "as novas dimensões da caixa não garantem igualdade numérica com as métricas antigas. "
        "A fonte deve estar disponível no computador.\n\n"
        f"Fonte: [documentação oficial do Pillow]({_REFERENCE}). "
        "Migração local documentada, sem execução."
    )
    return annotate_python_answer(answer, report)
