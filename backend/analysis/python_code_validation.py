"""Bounded, local static validation of explicitly fenced Python code.

Never executes, imports, installs or evaluates generated code.
Version grammar checks are best effort; library rules are deliberately limited.
"""
from __future__ import annotations

import ast
import re
import sys
import unicodedata
import warnings
from dataclasses import dataclass

MAX_BLOCK_CHARS = 24000
MAX_ANSWER_CHARS = 100000
MAX_BLOCKS = 16
MAX_ISSUES = 8

_FENCE = re.compile(r"^[ \t]{0,3}(" + chr(96) + r"{3,}|~{3,})([^\r\n]*)$")
_PYTHON = re.compile(r"^(?:py|python|python3(?:\.\d+)?)$", re.I)
_PYTHON_VERSION = re.compile(r"\bpython\s+3\.(\d{1,2})\b", re.I)
_PILLOW_VERSION = re.compile(r"\bpillow\s*(?:==|=|vers[aã]o\s+)?\s*(\d+)(?:\.\d+)*\b", re.I)


@dataclass(frozen=True)
class CodeIssue:
    block: int
    line: int
    kind: str
    detail: str


@dataclass(frozen=True)
class PythonValidation:
    blocks: int
    target: str
    issues: tuple[CodeIssue, ...]
    context_blocks: tuple[int, ...] = ()

    @property
    def passed(self) -> bool:
        return self.blocks > 0 and not self.issues


_FINAL_CODE_TITLE = re.compile(
    r"(?:codigo(?: python)? (?:final|corrigido|completo|revisado)|"
    r"versao (?:final|corrigida|completa|revisada)(?: do codigo(?: python)?)?|"
    r"corrected (?:python )?code|final (?:python )?code|complete (?:python )?code)"
)


def _heading_kind(line: str) -> bool | None:
    """Recognize explicit standalone headings; prose is not a scope signal."""
    text = line.strip()
    markdown = re.fullmatch(r"#{1,6}\s+(.+?)\s*#*", text)
    bold = re.fullmatch(r"(?:\*\*|__)(.+?)(?:\*\*|__)\s*:?", text)
    if markdown:
        text = markdown.group(1)
    elif bold:
        text = bold.group(1)
    elif not text.endswith(":"):
        return None
    text = text.strip().strip("*_").strip().rstrip(":").strip().strip("*_").strip()
    normalized = "".join(
        char for char in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(char)
    )
    if _FINAL_CODE_TITLE.fullmatch(normalized):
        return True
    # Only headings, not arbitrary prose ending in a colon, reset section scope.
    return False if markdown or bold else None


def _python_blocks(answer: str, *, openings: list[int] | None = None):
    """Extract fenced blocks and explicit scope labels without nested scanning."""
    fence = None
    language = ""
    body = []
    pending_final = False
    final = False
    for line_number, line in enumerate(answer.splitlines(), 1):
        match = _FENCE.fullmatch(line)
        if fence is None:
            if match:
                fence, language = match.group(1), match.group(2).strip()
                margin = match.start(1)
                body = []
                if openings is not None and _PYTHON.fullmatch(language):
                    openings.append(line_number)
                final, pending_final = pending_final, False
            else:
                heading = _heading_kind(line)
                if heading is not None:
                    pending_final = heading
        elif match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence) and not match.group(2).strip():
            if _PYTHON.fullmatch(language):
                yield "\n".join(body), True, final
            fence = None
            body = []
        elif _PYTHON.fullmatch(language):
            # Only remove the Markdown opening fence's margin, not Python indentation.
            start = 0
            while start < margin and line[start:start + 1] == " ":
                start += 1
            body.append(line[start:])
    if fence and _PYTHON.fullmatch(language):
        yield "\n".join(body), False, final


def _target_version(question: str) -> tuple[int | None, str]:
    minors = {int(x) for x in _PYTHON_VERSION.findall(question)}
    if len(minors) == 1:
        minor = minors.pop()
        return minor, f"Python 3.{minor}"
    if len(minors) > 1:
        return None, "versões múltiplas (alvo ambíguo)"
    return sys.version_info.minor, f"Python {sys.version_info.major}.{sys.version_info.minor}"


def _dotted(node: ast.AST, bindings: dict[str, str]) -> str:
    if isinstance(node, ast.Name):
        return bindings.get(node.id, "")
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value, bindings)
        return f"{base}.{node.attr}" if base else ""
    if isinstance(node, ast.Call):
        name = _dotted(node.func, bindings)
        if name in {"PIL.ImageFont.truetype", "PIL.ImageFont.load_default", "PIL.ImageFont.load"}:
            return "PIL.font"
        if name == "PIL.ImageDraw.Draw":
            return "PIL.draw"
    return ""


# Verified against Pillow 10 release notes:
# https://pillow.readthedocs.io/en/stable/releasenotes/10.0.0.html
_PILLOW_REMOVALS = {
    "PIL.font.getsize": "getbbox() / getlength()",
    "PIL.font.getoffset": "getbbox()",
    "PIL.font.getsize_multiline": "ImageDraw.multiline_textbbox()",
    "PIL.draw.textsize": "textbbox() para largura e altura; textlength() apenas para avanço horizontal do texto",
    "PIL.draw.multiline_textsize": "multiline_textbbox()",
    "PIL.Image.ANTIALIAS": "Image.Resampling.LANCZOS",
}


@dataclass(frozen=True)
class _ApiContract:
    """Stable required parameters and return shape; not a full type signature."""
    required: tuple[str, ...]
    tuple_size: int | None
    reference: str


_DRAW_DOC = "https://pillow.readthedocs.io/en/stable/reference/ImageDraw.html"
# Local migration guidance based on the Pillow 10.0 removal notes and ImageDraw docs.
# These examples describe API usage, not a complete solution to a user task.
_PILLOW_BBOX_GUIDANCE = (
    "Para dimensões da caixa do texto, use o receptor, texto e fonte do original: "
    "left, top, right, bottom = draw.textbbox((0, 0), text, font=font); "
    "width = right - left; height = bottom - top. "
    "A altura antiga incluía o deslocamento superior; preserve-o se a lógica exigir. "
    "textlength() retorna somente o avanço do texto, não largura e altura."
)
_PILLOW_MULTILINE_BBOX_GUIDANCE = _PILLOW_BBOX_GUIDANCE.replace(
    "draw.textbbox(", "draw.multiline_textbbox("
)

# These three methods were introduced in Pillow 8.0. Their required arguments
# and return shapes are documented independently of optional argument changes.
_PILLOW_CONTRACTS = {
    "PIL.draw.textbbox": _ApiContract(("xy", "text"), 4, _DRAW_DOC + "#PIL.ImageDraw.ImageDraw.textbbox"),
    "PIL.draw.multiline_textbbox": _ApiContract(("xy", "text"), 4, _DRAW_DOC + "#PIL.ImageDraw.ImageDraw.multiline_textbbox"),
    "PIL.draw.textlength": _ApiContract(("text",), None, _DRAW_DOC + "#PIL.ImageDraw.ImageDraw.textlength"),
}


def _contract_call_issues(call: ast.Call, name: str, contract: _ApiContract, block: int):
    method = name.rsplit(".", 1)[-1]
    # *args/**kwargs may supply missing parameters; do not guess their values.
    if any(isinstance(arg, ast.Starred) for arg in call.args) or any(
        keyword.arg is None for keyword in call.keywords
    ):
        return
    positional = set(contract.required[:len(call.args)])
    keywords = {keyword.arg for keyword in call.keywords}
    missing = [param for param in contract.required if param not in positional | keywords]
    duplicate = [param for param in contract.required if param in positional & keywords]
    if missing:
        yield CodeIssue(
            block, call.lineno, "api",
            f"{method}() exige argumento(s) obrigatório(s): {', '.join(missing)}. "
            f"Parâmetros obrigatórios: {', '.join(contract.required)}. Referência: {contract.reference}",
        )
    if duplicate:
        yield CodeIssue(
            block, call.lineno, "api",
            f"{method}() recebeu argumento(s) mais de uma vez: {', '.join(duplicate)}. Referência: {contract.reference}",
        )


def _contract_unpack_issues(target: ast.AST, name: str, contract: _ApiContract, block: int):
    if not isinstance(target, (ast.Tuple, ast.List)):
        return
    method = name.rsplit(".", 1)[-1]
    size = contract.tuple_size
    if size is None:
        yield CodeIssue(
            block, target.lineno, "api",
            f"{method}() retorna uma medida numérica, não uma sequência para desempacotar. "
            "Se precisa apenas do avanço do texto, atribua a uma variável. "
            f"{_PILLOW_BBOX_GUIDANCE} Referência: {contract.reference}",
        )
        return
    starred = any(isinstance(item, ast.Starred) for item in target.elts)
    count = len(target.elts)
    if (not starred and count != size) or (starred and count - 1 > size):
        yield CodeIssue(
            block, target.lineno, "api",
            f"{method}() retorna {size} valores (left, top, right, bottom); "
            "o desempacotamento não corresponde ao retorno. "
            "Use quatro coordenadas ou armazene a tupla inteira; "
            "width = right - left; height = bottom - top. "
            f"Referência: {contract.reference}",
        )


def _module_expression_nodes(node: ast.AST):
    """Avoid guessing bindings within nested scopes or assignment expressions."""
    pending = [node]
    while pending:
        current = pending.pop()
        if isinstance(current, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.NamedExpr)):
            continue
        yield current
        pending.extend(reversed(list(ast.iter_child_nodes(current))))


def _pillow_issues(tree: ast.Module, question: str, block: int):
    version = _PILLOW_VERSION.search(question)
    major = int(version.group(1)) if version else None
    bindings: dict[str, str] = {}
    # Deliberately only simple module-level bindings: avoid guessing receiver types.
    for statement in tree.body:
        if isinstance(statement, ast.Import):
            for alias in statement.names:
                name = alias.asname or alias.name.split(".")[0]
                bindings.pop(name, None)
                if alias.name == "PIL" or alias.name.startswith("PIL."):
                    bindings[name] = alias.name if alias.asname else "PIL"
            continue
        if isinstance(statement, ast.ImportFrom):
            for alias in statement.names:
                name = alias.asname or alias.name
                bindings.pop(name, None)
                if statement.level == 0 and statement.module and (
                    statement.module == "PIL" or statement.module.startswith("PIL.")
                ):
                    bindings[name] = statement.module + "." + alias.name
            continue
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bindings.pop(statement.name, None)
            continue
        # Only direct expressions and simple assignments. Complex scopes are not inferred.
        if isinstance(statement, (ast.Assign, ast.AnnAssign, ast.Expr)):
            value = getattr(statement, "value", None)
            targets = statement.targets if isinstance(statement, ast.Assign) else (
                [statement.target] if isinstance(statement, ast.AnnAssign) else []
            )
            # A walrus expression can change the receiver before another call.
            if any(isinstance(node, ast.NamedExpr) for node in ast.walk(statement)):
                bindings.clear()
                continue
            for node in _module_expression_nodes(statement):
                if isinstance(node, ast.Attribute) and (major is None or major >= 10):
                    name = _dotted(node, bindings)
                    replacement = _PILLOW_REMOVALS.get(name)
                    if replacement:
                        detail = f"{node.attr} foi removido no Pillow 10; alternativa: {replacement}."
                        if name in {"PIL.draw.textsize", "PIL.draw.multiline_textsize"}:
                            guidance = (
                                _PILLOW_MULTILINE_BBOX_GUIDANCE
                                if name == "PIL.draw.multiline_textsize"
                                else _PILLOW_BBOX_GUIDANCE
                            )
                            detail += " Métodos bbox exigem xy e text e retornam quatro coordenadas. " + guidance + " Referência: " + _DRAW_DOC
                        yield CodeIssue(block, node.lineno, "api", detail)
                elif isinstance(node, ast.Call):
                    name = _dotted(node.func, bindings)
                    contract = _PILLOW_CONTRACTS.get(name)
                    if contract:
                        if major is not None and major < 8:
                            yield CodeIssue(block, node.lineno, "api", f"{name.rsplit('.', 1)[-1]}() foi introduzido no Pillow 8.0. Referência: {contract.reference}")
                        else:
                            yield from _contract_call_issues(node, name, contract, block)
            if isinstance(value, ast.Call) and (major is None or major >= 8):
                name = _dotted(value.func, bindings)
                contract = _PILLOW_CONTRACTS.get(name)
                if contract:
                    for target in targets:
                        yield from _contract_unpack_issues(target, name, contract, block)
            # Resolve the RHS before updating any target (including chained assignment).
            rhs = _dotted(value, bindings) if value is not None else ""
            for target in targets:
                if isinstance(target, ast.Name):
                    if rhs:
                        bindings[target.id] = rhs
                    else:
                        bindings.pop(target.id, None)
                elif isinstance(target, (ast.Tuple, ast.List)):
                    for node in ast.walk(target):
                        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                            bindings.pop(node.id, None)
                else:
                    # Attribute/subscript mutation may invalidate a tracked receiver.
                    bindings.clear()
        else:
            # A branch/loop may rebind any previous name; don't infer across it.
            bindings.clear()


def _name_issues(tree: ast.Module, block: int):
    try:
        from pyflakes.checker import Checker
        results = Checker(tree, filename="<alexia-python>").messages
    except Exception:
        yield CodeIssue(block, 0, "unverified", "Verificação de nomes indisponível neste ambiente.")
        return
    for message in results:
        name = type(message).__name__
        if name in {"UndefinedName", "UndefinedLocal"}:
            identifier = str(message.message_args[0])[:100]
            yield CodeIssue(block, message.lineno, "name", f"Nome {identifier!r} sem definição acessível neste bloco.")
        elif name == "ImportStarUsage":
            yield CodeIssue(block, message.lineno, "unverified", "Importação com * impede confirmar alguns nomes estaticamente.")


def _obvious_type_issues(tree: ast.Module, block: int):
    for node in ast.walk(tree):
        if not isinstance(node, ast.BinOp) or not isinstance(node.op, ast.Add):
            continue
        if not isinstance(node.left, ast.Constant) or not isinstance(node.right, ast.Constant):
            continue
        left, right = type(node.left.value), type(node.right.value)
        if (left is str and right in {int, float, complex, bytes, bool}) or (
            right is str and left in {int, float, complex, bytes, bool}
        ):
            yield CodeIssue(block, node.lineno, "type", "Soma direta entre texto e outro tipo literal incompatível.")



def _private_name(class_name: str, name: str) -> str | None:
    """Python's ordinary class-private identifier transformation."""
    owner = class_name.lstrip("_")
    if owner and name.startswith("__") and not name.endswith("__"):
        return "_" + owner + name
    return None


def _method_nodes(method):
    """Do not attribute nested definitions or independent lexical scopes to a method."""
    pending = list(reversed(method.body))
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda,
                             ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            continue
        yield node
        pending.extend(reversed(list(ast.iter_child_nodes(node))))


def _private_inheritance_issues(tree: ast.Module, block: int):
    """Detect shadowed private names in simple, locally defined inheritance.

    This is a conservative AST check, not general attribute resolution. A
    subclass may define its own private attribute, and dynamic dispatch,
    unknown bases or runtime injection can invalidate a static conclusion.
    """
    classes = [node for node in tree.body if isinstance(node, ast.ClassDef)]
    if len(classes) < 2:
        return
    from collections import Counter
    counts = Counter(node.name for node in classes)
    # Abstain when the code explicitly uses dynamic attribute machinery.
    dynamic = {"setattr", "delattr", "__setattr__", "__getattribute__", "__dict__",
               "exec", "eval", "globals", "locals", "vars"}
    nodes = list(ast.walk(tree))
    if any((isinstance(node, ast.Name) and node.id in dynamic)
           or (isinstance(node, ast.Attribute) and node.attr in dynamic)
           for node in nodes):
        return
    rebound = {node.id for node in nodes if isinstance(node, ast.Name)
               and isinstance(node.ctx, ast.Store) and (node.id in counts or node.id == "object")}
    rebound.update(node.name for node in tree.body
                   if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)))
    rebound.update(alias.asname or alias.name.split(".")[0]
                   for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom))
                   for alias in node.names)
    # Explicit writes to a mangled attribute are legal (including monkeypatches).
    explicit_stores = {node.attr for node in nodes if isinstance(node, ast.Attribute)
                       and isinstance(node.ctx, ast.Store)}
    known: dict[str, set[tuple[str, str, str]]] = {}
    for cls in classes:
        if counts[cls.name] != 1 or cls.name in rebound or cls.decorator_list or cls.keywords:
            continue
        if not cls.bases or (len(cls.bases) == 1 and isinstance(cls.bases[0], ast.Name)
                             and cls.bases[0].id == "object" and "object" not in rebound):
            inherited = set()
        elif len(cls.bases) == 1 and isinstance(cls.bases[0], ast.Name) and cls.bases[0].id in known:
            inherited = known[cls.bases[0].id]
        else:
            continue
        methods = [node for node in cls.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
        if any(not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                                     ast.Assign, ast.AnnAssign, ast.Expr, ast.Pass))
               for node in cls.body):
            continue
        if any(method.name in {"__getattr__", "__getattribute__", "__setattr__", "__new__", "__init_subclass__"}
               for method in methods):
            continue
        class_names = {node.name for node in cls.body
                       if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
        # Class attribute binds and private methods also satisfy lookups.
        for statement in cls.body:
            if not isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                class_names.update(node.id for node in ast.walk(statement)
                                   if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store))
        if "__slots__" in class_names:
            continue
        own = {name for name in class_names if _private_name(cls.name, name)}
        accesses = []
        for method in methods:
            positional = method.args.posonlyargs + method.args.args
            if not positional:
                continue
            receiver = positional[0].arg
            scoped = list(_method_nodes(method))
            augmented = {id(node.target) for node in scoped if isinstance(node, ast.AugAssign)}
            # Even a conditional or nested store can establish a distinct
            # private member; overapproximate writes to avoid false alarms.
            for node in ast.walk(method):
                if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                        and node.value.id == receiver and isinstance(node.ctx, ast.Store)
                        and id(node) not in augmented and _private_name(cls.name, node.attr)):
                    own.add(node.attr)
            if method.decorator_list or any(isinstance(node, ast.Name) and node.id == receiver
                                            and isinstance(node.ctx, ast.Store) for node in scoped):
                continue
            accesses.extend(node for node in scoped
                            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                            and node.value.id == receiver and _private_name(cls.name, node.attr)
                            and (isinstance(node.ctx, (ast.Load, ast.Del)) or id(node) in augmented))
        known[cls.name] = inherited | {(name, _private_name(cls.name, name), cls.name) for name in own}
        reported = set()
        for node in accesses:
            expected = _private_name(cls.name, node.attr)
            if node.attr in own or expected in explicit_stores or expected in class_names or node.attr in reported:
                continue
            declarations = sorted(owner for name, mangled, owner in inherited if name == node.attr
                                  and mangled != expected)
            if declarations and not any(mangled == expected for _, mangled, _ in inherited):
                owner = declarations[0]
                reported.add(node.attr)
                yield CodeIssue(
                    block, node.lineno, "attribute",
                    f"Acesso a {node.attr[:100]!r} em {cls.name[:100]!r}: o atributo privado de {owner[:100]!r} "
                    "tem outro nome interno (name mangling). Pode ocorrer AttributeError; "
                    "use um método/propriedade da classe base ou um atributo próprio inicializado."
                )


def validate_python_answer(answer: str, question: str = "") -> PythonValidation:
    if not isinstance(answer, str) or not (chr(96) * 3 in answer or "~~~" in answer):
        return PythonValidation(0, "", ())
    minor, target = _target_version(question)
    if len(answer) > MAX_ANSWER_CHARS:
        # No unbounded parsing of model-generated source.
        if re.search(r"(?im)^[ \t]{0,3}(?:" + chr(96) + r"{3,}|~{3,})[ \t]*(?:python(?:3(?:\.\d+)?)?|py)[ \t]*$", answer):
            return PythonValidation(1, target, (CodeIssue(1, 0, "unverified", "Resposta excede o limite da análise estática."),))
        return PythonValidation(0, "", ())
    issues: list[CodeIssue] = []
    blocks = list(_python_blocks(answer))
    count = len(blocks)
    if count > MAX_BLOCKS:
        return PythonValidation(count, target, (CodeIssue(MAX_BLOCKS + 1, 0, "unverified", "Limite de blocos atingido; análise incompleta."),))
    # A unique, explicitly labeled final solution at the end separates examples
    # from the delivered program. Never infer scope merely from block position.
    context_blocks: tuple[int, ...] = ()
    if count > 1 and blocks[-1][2] and sum(final for _, _, final in blocks) == 1:
        context_blocks = tuple(range(1, count))
    for index, (code, closed, _) in enumerate(blocks, 1):
        if index in context_blocks:
            continue
        if len(issues) >= MAX_ISSUES:
            issues.append(CodeIssue(index, 0, "unverified", "Limite de diagnósticos atingido; análise incompleta."))
            break
        if not closed or not code.strip() or len(code) > MAX_BLOCK_CHARS:
            issues.append(CodeIssue(index, 0, "unverified", "Bloco vazio, incompleto ou acima do limite de análise."))
            continue
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)
                tree = ast.parse(code, filename="<alexia-python>")
                # compile verifies scope restrictions too; the resulting code object is discarded.
                compile(tree, "<alexia-python>", "exec", dont_inherit=True)
        except SyntaxError as exc:
            issues.append(CodeIssue(index, exc.lineno or 0, "syntax", "Erro de sintaxe ou de estrutura: " + str(exc.msg)[:160].replace("\n", " ")))
            continue
        except (ValueError, TypeError, RecursionError, MemoryError, OverflowError):
            issues.append(CodeIssue(index, 0, "unverified", "Não foi possível analisar o bloco com segurança."))
            continue
        if minor is None or minor > sys.version_info.minor or minor < 7:
            issues.append(CodeIssue(index, 0, "unverified", "Não foi possível confirmar a gramática da versão solicitada."))
        elif minor != sys.version_info.minor:
            try:
                ast.parse(code, feature_version=(3, minor))
            except SyntaxError as exc:
                issues.append(CodeIssue(index, exc.lineno or 0, "version", f"Gramática incompatível com {target}: {str(exc.msg)[:120]}."))
            except (ValueError, TypeError, RecursionError, MemoryError, OverflowError, AssertionError):
                issues.append(CodeIssue(index, 0, "unverified", f"Verificação de gramática para {target} indisponível."))
        for issue in (*_name_issues(tree, index), *_pillow_issues(tree, question, index), *_obvious_type_issues(tree, index),
                      *_private_inheritance_issues(tree, index)):
            if len(issues) >= MAX_ISSUES:
                issues.append(CodeIssue(index, 0, "unverified", "Limite de diagnósticos atingido."))
                break
            if issue not in issues:
                issues.append(issue)
    return PythonValidation(count, target, tuple(issues), context_blocks)


def _request_prose(question: str) -> str:
    """Ignore code and comments inside fences when interpreting user intent."""
    lines: list[str] = []
    fence = None
    for line in question.splitlines():
        match = _FENCE.fullmatch(line)
        if fence is None:
            if match:
                fence = match.group(1)
            else:
                lines.append(line)
        elif match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence) and not match.group(2).strip():
            fence = None
    return "".join(c for c in unicodedata.normalize("NFKD", " ".join(lines).casefold()) if not unicodedata.combining(c))


def complete_example_imports(answer: str, question: str, report: PythonValidation):
    """Repeat known numeric imports in independent generated examples, then revalidate."""
    if (report.blocks < 2 or report.context_blocks or not report.issues
            or any(i.kind != "name" or i.block == 1 for i in report.issues)
            or chr(96) * 3 in question or "~~~" in question):
        return answer, report
    # Preserve teaching examples about broken code, literal requests and reviews.
    prose = _request_prose(question) + " " + _request_prose(answer)
    if re.search(r"\b(?:erro\w*|error\w*|nameerror|proposital\w*|intencional\w*|incorrect\w*|"
                 r"incorret\w*|invalid\w*|analise|compare|explique por que|sem import\w*|"
                 r"sem corrigir|nao (?:corrija|altere|modifique)|literal\w*|transcreva|copie)\b", prose):
        return answer, report

    positions = []
    blocks = list(_python_blocks(answer, openings=positions))
    lines = answer.splitlines(keepends=True)
    edits = []
    earlier = set()
    for number, (code, _, _) in enumerate(blocks, 1):
        try:
            tree = ast.parse(code)
        except (SyntaxError, ValueError, RecursionError, MemoryError, OverflowError):
            return answer, report
        if any(i.block == number for i in report.issues):
            # Only simple expressions. Do not change scope, imports, or future directives.
            if not all(isinstance(stmt, (ast.Assign, ast.Expr)) for stmt in tree.body):
                return answer, report
            names = {n.value.id for n in ast.walk(tree)
                     if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}
            missing = names & earlier
            if not missing or any(isinstance(n, (ast.Lambda, ast.NamedExpr)) or
                                  (isinstance(n, ast.Name) and n.id in missing
                                   and not isinstance(n.ctx, ast.Load)) for n in ast.walk(tree)):
                return answer, report
            start = positions[number - 1]
            newline = "\r\n" if lines[start - 1].endswith("\r\n") else "\n"
            edits.append((start, "".join(f"import {m}{newline}" for m in sorted(missing))))
        # No inferred packages, aliases, conditionals, imports from other messages or model calls.
        earlier = {alias.name for stmt in tree.body if isinstance(stmt, ast.Import)
                   for alias in stmt.names if not alias.asname and alias.name in {"math", "statistics"}}
        earlier.difference_update(n.id for n in ast.walk(tree)
                                  if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load))

    for start, insertion in reversed(edits):
        lines.insert(start, insertion)
    candidate = "".join(lines)
    checked = validate_python_answer(candidate, question)
    if checked.blocks == report.blocks and checked.passed:
        return candidate, checked
    return answer, report


def requests_working_python_solution(question: str) -> bool:
    """Recognize a requested working deliverable independently of validation."""
    text = _request_prose(question)
    if re.search(r"\b(?:proposital\w*|intencional\w*|intentionally|deliberately|exemplo de erro|example of an error|sem corrigir|nao corrija|nao altere|do not (?:fix|correct)|without (?:fixing|correcting))\b", text):
        return False
    # An explicit request for a corrected deliverable is compatible with an explanation.
    if re.search(r"\b(?:corrija|conserte|fix|correct the code|(?:versao|codigo|programa|solucao)\s+(?:final\s+)?corrigid[oa]|corrected (?:version|code|program))\b", text):
        return True
    # Keep analysis-only requests and requests for broken examples out of repair.
    if re.search(r"\b(?:analise|compare|demonstre|por que|porque|incorret[oa]|invalid[oa]?|compare|analyze|analyse|demonstrate)\b", text):
        return False
    return bool(re.search(r"\b(?:crie|gere|escreva|implemente|desenvolva|faca|create|write|generate|implement)\b", text))


def may_repair_python(question: str, report: PythonValidation) -> bool:
    """Retry only a sufficiently clear, fully analyzable failing solution."""
    return (
        bool(report.issues)
        and (report.blocks == 1 or (
            report.blocks > 1 and report.context_blocks == tuple(range(1, report.blocks))
        ))
        and all(issue.kind != "unverified" for issue in report.issues)
        and requests_working_python_solution(question)
    )


def must_withhold_python_solution(question: str, report: PythonValidation) -> bool:
    """Do not publish a known failing requested solution even if retry is unavailable."""
    return (
        any(issue.kind != "unverified" for issue in report.issues)
        and requests_working_python_solution(question)
    )


def failed_python_solution(report: PythonValidation) -> str:
    """Do not publish a known-invalid solution with contradictory success claims."""
    return (
        "**Não foi possível validar uma solução Python correta.**\n\n"
        "A versão proposta contém problemas detectados pela análise estática:\n"
        + diagnostic_text(report)
        + "\n\nO código com diagnósticos pendentes não foi apresentado como solução validada. "
        "Não houve execução. Você pode solicitar uma nova tentativa."
    )


def diagnostic_text(report: PythonValidation) -> str:
    return "\n".join(
        f"- Bloco {issue.block}" + (f", linha {issue.line}" if issue.line else "") + f": {issue.detail}"
        for issue in report.issues
    )


# O modelo pode repetir uma nota de validação recebida no histórico. Essa
# nota é metadado da aplicação, não evidência de uma nova conferência.
_SUCCESS_FOOTER = re.compile(
    r"\n\n\*Validação estática \(Python 3\.\d{1,2}\): "
    r"(?:Nenhum problema detectado nas verificações disponíveis|Código revisado e revalidado)"
    r"\. Código não executado\.\*\s*\Z"
)


def strip_validation_footer(answer: str) -> str:
    """Remove apenas notas de sucesso conhecidas no fim, fora de blocos de código."""
    while match := _SUCCESS_FOOTER.search(answer):
        fence = None
        for line in answer[:match.start()].splitlines():
            marker = _FENCE.fullmatch(line)
            if marker is None:
                continue
            if fence is None:
                fence = marker.group(1)
            elif (marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence)
                  and not marker.group(2).strip()):
                fence = None
        if fence is not None:
            break
        answer = answer[:match.start()]
    return answer


def annotate_python_answer(answer: str, report: PythonValidation, *, repaired: bool = False) -> str:
    answer = strip_validation_footer(answer)
    if not report.blocks:
        return answer
    if report.context_blocks:
        scope = f"código final (bloco {report.blocks})"
        context_note = f"Trechos anteriores ({len(report.context_blocks)}) não validados como programas independentes."
        if report.issues:
            return (
                f"**Validação estática — {scope}: pontos de atenção.**\n"
                + diagnostic_text(report)
                + f"\n\n{context_note} Código não executado.\n\n"
                + answer
            )
        return answer + (
            f"\n\n*Validação estática ({report.target}) — {scope}: "
            f"nenhum problema detectado nas verificações disponíveis. "
            f"{context_note} Código não executado.*"
        )
    if report.issues:
        return (
            "**Validação estática Python — pontos de atenção:**\n"
            + diagnostic_text(report)
            + "\n\nA análise é limitada ao código apresentado; exemplos intencionalmente incorretos podem gerar avisos. O código não foi executado.\n\n"
            + answer
        )
    label = "Código revisado e revalidado" if repaired else "Nenhum problema detectado nas verificações disponíveis"
    return answer + f"\n\n*Validação estática ({report.target}): {label}. Código não executado.*"
