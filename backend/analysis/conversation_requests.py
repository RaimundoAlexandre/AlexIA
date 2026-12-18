"""Small, complete conversational requests with verifiable local answers."""
import re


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
