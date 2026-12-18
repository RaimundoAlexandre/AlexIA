"""Small, complete conversational requests with verifiable local answers."""
import ast
import builtins
import re


_PYTHON_RESULT_REQUEST = re.compile(
    r"em python,? (?:o que retorna|qual (?:e|é)?\s*o resultado de|"
    r"o que acontece ao chamar)\s+(.+?)\s*\?",
    re.IGNORECASE,
)
_LOWERCASE_BUILTINS = frozenset(
    name for name, value in vars(builtins).items()
    if name.isascii() and name.islower() and not name.startswith("_") and callable(value)
)


def python_builtin_case_reply(question: str, history=None) -> str | None:
    """Explain one case mismatch in a closed, simple Python call; never execute it.

    A spelling resembling a builtin is not proof of an undefined user name.
    State the clean-scope condition and abstain if the conversation mentions
    that exact identifier, or if the expression requires arbitrary analysis.
    """
    if len(question) > 180 or "\n" in question:
        return None
    match = _PYTHON_RESULT_REQUEST.fullmatch(question.strip())
    if not match:
        return None
    expression = match[1].strip()
    if expression.startswith("`") and expression.endswith("`"):
        expression = expression[1:-1]
    if not expression.isascii():
        return None
    try:
        tree = ast.parse(expression, mode="eval")
    except (SyntaxError, ValueError, RecursionError):
        return None
    mismatches = []
    node = tree.body
    if not isinstance(node, ast.Call):
        return None
    # Preserve evaluation order: a chain of calls with literal arguments,
    # never sibling calls or name arguments that may fail first.
    while isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.keywords:
            return None
        name = node.func.id
        canonical = name.lower()
        if canonical not in _LOWERCASE_BUILTINS:
            return None
        if name != canonical:
            mismatches.append((name, canonical))
        if len(node.args) == 1 and isinstance(node.args[0], ast.Call):
            node = node.args[0]
            continue
        if not all(isinstance(arg, ast.Constant) or (
            isinstance(arg, ast.UnaryOp) and isinstance(arg.op, (ast.UAdd, ast.USub))
            and isinstance(arg.operand, ast.Constant)
            and type(arg.operand.value) in {int, float, complex}
        ) for arg in node.args):
            return None
        break
    if len(mismatches) != 1:
        return None
    name, canonical = mismatches[0]
    if any(re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", str(item.get("content", "")))
           for item in (history or [])):
        return None
    return (f"Se `{name}` não foi definido no seu programa, essa expressão gera "
            f"`NameError`. Python diferencia maiúsculas de minúsculas: "
            f"o nome nativo é `{canonical}`, não `{name}`. "
            f"Se `{name}` tiver sido definido, o resultado depende dessa definição.")


def declared_name(message):
    # Only the speaker's own standalone declaration. Never infer identity
    # from the creator's name, a code block, an assistant reply or a question.
    if len(message) > 128 or "\n" in message:
        return None
    match = re.fullmatch(r"meu nome (?:é|e) ([^\W\d_]+(?:[ '-][^\W\d_]+){0,4})[.!]?",
                         " ".join(message.split()), re.I)
    if not match or re.search(r"\b(?:ou|talvez|nao|não|e|mas|agora|hoje)\b", match[1], re.I):
        return None
    return match[1]


def local_intent(text, raw):
    if len(text) > 180:
        return None
    if re.fullmatch(r"(?:interessante|in teressante|im ?teressante|que interessante)", text):
        return "acknowledgement"
    if re.fullmatch(r"(?:(?:vamos|vou|podemos) (?:encerrar|parar|ficar) por (?:aqui|hoje)"
                    r"(?:,? (?:ja )?estou (?:bem |muito )?cansad[oa](?: por hoje)?)?|"
                    r"ate amanha|por hoje e so|tchau)", text):
        return "farewell"
    if re.fullmatch(
        r"quem (?:desenvolveu|criou|treinou) (?:o )?(?:seu modelo(?: de ia)?|"
        r"modelo(?: de ia)? que (?:vc|voce) (?:usa|utiliza))", text
    ):
        return "model_origin"
    if re.fullmatch(r"qual (?:e )?(?:a )?minha (?:placa de video|placa grafica|gpu)(?: atual)?", text):
        return "local_gpu"
    if re.fullmatch(r"qual (?:e )?(?:a )?(?:sua ver[sc]ao(?: atual)?|ver[sc]ao(?: atual)? da alexia)", text):
        return "app_version"
    if re.fullmatch(r"quais (?:sao )?(?:as )?suas (?:limitacoes|capacidades)", text):
        return "app_capabilities"
    if re.fullmatch(r"(?:obviamente )?(?:eu )?(?:estava falando|falei|quis dizer|me referia) "
                    r"(?:(?:de|a) )?(?:um |o )?video (?:do|no) youtube", text):
        return "video_followup"
    if declared_name(raw):
        return "introduce_speaker"
    if re.fullmatch(r"(?:(?:(?:vc|voce) )?(?:me conhece|sabe quem eu sou|lembra (?:de mim|do meu nome))"
                    r"(?: agora)?|qual (?:e )?(?:o )?meu nome)", text):
        return "recall_speaker"
    return None


def speaker_reply(db, cid, before):
    rows = db.execute(
        "SELECT content FROM messages WHERE conversation_id=? AND id<? AND role='user' "
        "AND generation_status='completed' ORDER BY id DESC LIMIT 60", (cid, before))
    for row in rows:
        text = row[0]
        if re.search(r"\b(?:esque[cç]a|esquecer|apague|n[aã]o (?:use|lembre))\b.*\bmeu nome\b", text, re.I):
            break
        name = declared_name(text)
        if name:
            return f"Você me disse nesta conversa que seu nome é {name}."
        if re.match(r"^\s*meu nome\b", text, re.I):
            break
    return "Não encontrei seu nome nas mensagens recentes desta conversa. Como prefere que eu te chame?"
