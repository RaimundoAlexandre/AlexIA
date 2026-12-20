"""Small, complete conversational requests with verifiable local answers."""
import ast
import builtins
import re
from backend.analysis.fundamental_requests import fundamental_reply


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


# Match closed questions about the assistant's configured model, not products
# mentioned by name or requests with additional factual/research requirements.
_MODEL_KIND = r"modelo(?: de (?:ia|linguagem|inteligencia artificial))?"
_OWN_MODEL = (
    rf"(?:seu {_MODEL_KIND}|{_MODEL_KIND} que (?:vc|voce) "
    r"(?:usa|utiliza|esta usando|esta utilizando))"
)
_ORIGIN_ENTITY = r"(?:empresa|equipe|organizacao|instituicao|grupo|pessoa)"
_ORIGIN_AGENT = rf"(?:quem|(?:qual|que) {_ORIGIN_ENTITY})"
_MODEL_ORIGIN_REQUEST = re.compile(
    rf"(?:{_ORIGIN_AGENT} (?:desenvolveu|criou|treinou) (?:o )?{_OWN_MODEL}"
    rf"|por {_ORIGIN_AGENT} foi (?:desenvolvido|criado|treinado) (?:o )?{_OWN_MODEL}"
    rf"|(?:qual|que) (?:e )?(?:a |o )?{_ORIGIN_ENTITY} responsavel "
    rf"(?:pelo (?:desenvolvimento|treinamento)|pela criacao) do {_OWN_MODEL})"
)


# Information about deleting a chat is not authorization to delete one.
_CHAT_DELETE = r"(?:excluir|apagar|deletar|remover) (?:uma |a |um |o |esta |este )?(?:conversa|chat)"
_CHAT_STORED = r"(?:historico|mensagens|avaliacoes|feedback|aprendizado|preferencias|memoria)"
_CHAT_SUBJECT = rf"(?:o |a |os |as |meu |minhas |meus )?{_CHAT_STORED}"
_CHAT_DELETE_INFO = re.compile(
    rf"(?:(?:se (?:eu )?|ao ){_CHAT_DELETE},? "
    rf"(?:o que acontece com {_CHAT_SUBJECT}(?: e (?:com )?{_CHAT_SUBJECT})*"
    rf"|(?:eu )?perco {_CHAT_SUBJECT}(?: e {_CHAT_SUBJECT})*"
    rf"|{_CHAT_SUBJECT} (?:permanece[m]?|continua[m]?|e[m]? (?:apagado|excluido|removido)s?))"
    rf"|{_CHAT_DELETE} (?:tambem )?(?:apaga|exclui|remove) {_CHAT_SUBJECT})"
)


_APP_VERSION = (
    r"(?:e )?(?:qual|que) (?:e )?(?:a )?(?:sua ver[sc]ao(?: atual)?|"
    r"ver[sc]ao(?: atual)? (?:da (?:alexia|aplicacao)|do aplicativo))"
    r"(?: (?:atual|em execucao|esta em execucao|esta rodando))?"
)
_APP_MODEL = re.compile(
    rf"(?:qual|que) (?:e )?(?:o )?{_MODEL_KIND} "
    r"(?:a alexia|(?:voce|vc)) (?:usa|utiliza|esta usando|esta utilizando)"
    r"(?: atualmente| agora)?"
)
_OWN_MODEL_FILE = rf"(?:arquivo|ficheiro) (?:do seu {_MODEL_KIND}|do {_MODEL_KIND} da alexia)"
_APP_MODEL_PATH = re.compile(
    rf"(?:onde (?:esta|fica|foi armazenado) (?:o )?{_OWN_MODEL_FILE}"
    r"(?:[?.;,] ?(?:mostre|informe|forneca) (?:o )?caminho completo)?"
    rf"|(?:qual|que) (?:e )?(?:o )?caminho(?: completo)? (?:do )?{_OWN_MODEL_FILE})"
)
_APP_IDENTITY = re.compile(
    r"(?:agora )?quem (?:e|eh) (?:voce|vc)"
    r"(?: e (?:como (?:voce|vc) se chama|qual (?:e )?(?:o )?seu nome))?"
)


def local_intent(text, raw):
    basic = fundamental_reply(raw)
    if basic:
        return basic[0]
    if len(text) > 180:
        return None
    if re.fullmatch(r"(?:(?:otimo|perfeito|legal|ok|certo|beleza)[, !]+)?(?:muito )?obrigad[oa]"
                    r"|(?:eu )?(?:so |apenas )?(?:te )?agradeci(?: pela (?:resposta|informacao))?", text):
        return "thanks_only"
    if re.fullmatch(r"(?:interessante|in teressante|im ?teressante|que interessante)", text):
        return "acknowledgement"
    if re.fullmatch(r"(?:(?:vamos|vou|podemos) (?:encerrar|parar|ficar) por (?:aqui|hoje)"
                    r"(?:,? (?:ja )?estou (?:bem |muito )?cansad[oa](?: por hoje)?)?|"
                    r"ate amanha|por hoje e so|tchau)", text):
        return "farewell"
    if re.fullmatch(r"(?:fim d[oa]s? testes?(?: manua(?:l|is))?|"
                    r"(?:encerrei|finalizei|terminei|conclui) (?:os |meus )?testes(?: manuais)?)", text):
        return "test_completion"
    # An isolated topic transition is not a request to erase memory or
    # solve the previous problem. Compound messages still need normal routing.
    if re.fullmatch(
        r"(?:(?:vamos|podemos|quero|prefiro) (?:passar (?:para|pra) (?:outro assunto|outra (?:situacao|cituacao|coisa))"
        r"|mudar de assunto|trocar de assunto|falar (?:de|sobre) outra coisa)"
        r"|(?:vamos|podemos) (?:ao|para o) proximo assunto|mude(?:mos)? de assunto)"
        r"(?: agora)?", text
    ):
        return "topic_transition"
    if re.fullmatch(r"(?:so para constar,? )?(?:eu )?estou te testando", text):
        return "testing_acknowledgement"
    if re.fullmatch(r"(?:voce |vc )?lembra qual (?:e )?o meu nome e qual (?:e )?o nome "
                    r"(?:atualizado |atual )?do meu projeto", text):
        return "recall_speaker_project"
    if re.fullmatch(r"qual (?:foi o |e o )?framework (?:python )?(?:eu )?escolhi(?: ate agora)?", text):
        return "recall_framework"
    if re.fullmatch(r"qual banco de dados (?:ficou confirmado|eu escolhi|esta confirmado)"
                    r"(?: para (?:esse|este|meu|nosso) projeto)?"
                    r"(?:\? (?:eu )?realmente decidi troca-lo)?", text):
        return "recall_database"
    if re.fullmatch(r"(?:resuma|liste) as decisoes confirmadas do meu projeto em "
                    r"(?:uma|duas|tres|quatro|cinco|seis|sete|oito|nove|[1-9]) linhas?", text):
        return "recall_project_summary"
    if _MODEL_ORIGIN_REQUEST.fullmatch(text):
        return "model_origin"
    if _CHAT_DELETE_INFO.fullmatch(text):
        return "chat_deletion_info"
    if re.fullmatch(r"qual (?:e )?(?:a )?minha (?:placa de video|placa grafica|gpu)(?: atual)?", text):
        return "local_gpu"
    if _APP_MODEL.fullmatch(text):
        return "app_model"
    if _APP_MODEL_PATH.fullmatch(text):
        return "app_model_path"
    if identity_detail_fields(raw):
        return "app_identity_details"
    if re.fullmatch(r"qual (?:e )?(?:o )?hardware (?:do|deste) computador "
                    r"(?:em que|no qual|onde) (?:voce|vc|a alexia) (?:esta |est[a-z]+ )?"
                    r"(?:executando|rodando|funcionando)", text):
        return "hardware_inventory"
    if _APP_IDENTITY.fullmatch(text):
        return "app_identity"
    if re.fullmatch(
        rf"{_APP_VERSION} e (?:qual (?:e )?(?:o )?seu objetivo|para que (?:voce|vc) serve)", text
    ):
        return "app_version_goal"
    if re.fullmatch(_APP_VERSION, text):
        return "app_version"
    capability = re.fullmatch(
        r"quais (?:sao )?(?:as )?(?:suas (limitacoes|capacidades)|"
        r"(limitacoes|capacidades) (?:da (?:alexia|aplicacao)|do aplicativo))", text
    )
    if capability:
        kind = capability[1] or capability[2]
        return "app_limitations" if kind == "limitacoes" else "app_capabilities"
    if re.fullmatch(r"(?:obviamente )?(?:eu )?(?:estava falando|falei|quis dizer|me referia) "
                    r"(?:(?:de|a) )?(?:um |o )?video (?:do|no) youtube", text):
        return "video_followup"
    if declared_name(raw):
        return "introduce_speaker"
    if re.fullmatch(r"(?:(?:(?:vc|voce) )?(?:me conhece|sabe quem eu sou|lembra (?:de mim|do meu nome))"
                    r"(?: agora)?|qual (?:e )?(?:o )?meu nome)", text):
        return "recall_speaker"
    return None


def speaker_name(db, cid, before):
    rows = db.execute(
        "SELECT content FROM messages WHERE conversation_id=? AND id<? AND role='user' "
        "AND generation_status='completed' "
        "AND lower(content) LIKE '%meu%nome%' ORDER BY id DESC", (cid, before))
    for row in rows:
        text = row[0]
        if re.search(r"\b(?:esque[cç]a|esquecer|apague|n[aã]o (?:use|lembre))\b.*\bmeu nome\b", text, re.I):
            break
        name = declared_name(text)
        if name:
            return name
        if re.match(r"^\s*meu nome\b", text, re.I):
            break
    return None


def speaker_reply(db, cid, before):
    name = speaker_name(db, cid, before)
    if name:
        return f"Você me disse nesta conversa que seu nome é {name}."
    return "Não encontrei seu nome nesta conversa. Como prefere que eu te chame?"


def identity_detail_fields(raw):
    """Recognize compositions of closed self-identity questions, in any order."""
    import unicodedata
    text = "".join(c for c in unicodedata.normalize("NFKD", raw.casefold())
                   if not unicodedata.combining(c)).strip(" ?!.")
    clauses = re.split(r"[,;?]+\s*(?:e\s+)?|\s+e\s+(?=quem|qual)", text)
    patterns = {
        "identity": r"quem (?:e|eh) (?:voce|vc|a alexia)",
        "creator": r"quem (?:e|eh) (?:o )?seu criador|quem te criou|quem criou a alexia",
        "version": r"qual (?:e )?(?:a )?(?:sua versao|versao da alexia)(?: atual)?",
        "model": r"qual (?:e )?(?:o )?(?:seu modelo(?: de linguagem)?|modelo (?:de linguagem )?da alexia)(?: atual)?",
    }
    if not 2 <= len(clauses) <= 4:
        return ()
    fields = []
    for clause in clauses:
        key = next((key for key, pattern in patterns.items()
                    if re.fullmatch(pattern, clause.strip(" .?!"))), None)
        if key is None or key in fields:
            return ()
        fields.append(key)
    return tuple(fields)


def hardware_inventory_reply(snapshot):
    """Format only measurements actually returned by the existing monitor."""
    system = snapshot.get("system") or {}
    cpu = snapshot.get("cpu") or {}
    memory = snapshot.get("memory") or {}
    gpu = snapshot.get("gpu") or {}
    def label(value):
        return " ".join(str(value).split())[:180] if value is not None and str(value).strip() else "não identificado"
    def gib(value):
        return f"{value / 1024:.1f} GiB" if type(value) in (int, float) and 0 <= value < 1e12 else "indisponível"
    lines = [
        "Hardware do computador onde a AlexIA está executando (leitura recente):",
        f"- **Sistema:** {label(system.get('operating_system'))}; versão/build {label(system.get('operating_system_version'))}; arquitetura {label(system.get('machine'))}.",
        f"- **Processador:** {label(system.get('cpu_model'))}; {label(cpu.get('physical_cores'))} núcleos físicos e {label(cpu.get('logical_cores'))} lógicos.",
        f"- **RAM:** {gib(memory.get('total_mb'))} total; {gib(memory.get('available_mb'))} disponível.",
    ]
    if gpu.get("available"):
        lines.append(f"- **GPU:** {label(gpu.get('name'))}; VRAM {gib(gpu.get('memory_total_mb'))} total, {gib(gpu.get('memory_used_mb'))} usada e {gib(gpu.get('memory_free_mb'))} livre.")
    else:
        lines.append("- **GPU/VRAM:** monitoramento indisponível nesta leitura; não significa ausência de GPU.")
    return "\n".join(lines)
