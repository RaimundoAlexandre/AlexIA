"""Fixed synthetic inputs and expectations. No imports from the application."""
from itertools import product

from scripts.acceptance.ledger import validate_manifest
from scripts.acceptance.sinapse_cases import build_cases

FLAGS = ("context_free", "literal_reply", "learning_reply", "research_attempted",
         "referenced_context", "python_review", "documented_migration")
REFERENCES = {
    "windows-atalho": "Se eu apagar um atalho da área de trabalho, o arquivo original também será apagado?",
    "windows-extensao": "Mudar a extensão de um arquivo converte seu formato?",
    "windows-fat32": "Qual o limite de tamanho de um arquivo FAT32?",
    "windows-ejecao": "Preciso ejetar o pendrive antes de desconectar?",
    "windows-reinicio": "Qual a diferença entre reiniciar e desligar o Windows?",
    "fisica-condensacao": "Por que o espelho do banheiro embaça após um banho quente?",
    "fisica-conducao": "Por que o metal parece mais frio que a madeira na mesma temperatura?",
    "fisica-espectro": "Qual tem maior comprimento de onda, luz vermelha ou violeta?",
    "fisica-vento": "Por que o vento faz as folhas se moverem?",
    "fisica-corrente": "O que significa corrente elétrica?",
}


def coordination():
    for local, hybrid, channel, literal, explicit, current, web, forbidden in product((False, True), repeat=8):
        expected = "none"
        if local and not forbidden and not literal:
            if hybrid and web:
                expected = "youtube" if channel else "web"
            elif not hybrid and (explicit or current):
                expected = "local_only"
        yield "route", dict(local=local, hybrid=hybrid, channel=channel, literal=literal,
                            explicit=explicit, current=current, web=web, forbidden=forbidden,
                            expected=expected)
    for switches in product((False, True), repeat=9):
        yield "gate", dict(local=switches[0], enabled=switches[1], flags=dict(zip(FLAGS, switches[2:])),
                           expected=switches == (True, True) + (False,) * 7)
    for length, mode in product(range(1, 65), ("full", "compact", "drop", "protected", "overflow",
                                             "old_turn", "malformed", "boundary")):
        yield "context", dict(length=length, mode=mode)
    for limit, calls, failure in product(range(1, 11), range(1, 12), (False, True)):
        yield "budget", dict(limit=limit, calls=calls, failure=failure, expected=min(limit, calls))


def memory():
    for i in range(100):
        for mode in ("correct", "stale", "foreign", "delete"):
            yield "project", dict(mode=mode, first=f"Farol-{i}", last=f"Prisma-{i}", other=f"Órbita-{i}")
        for scope, topic in (("programming", "Python"), ("technical_advice", "hardware"),
                             ("youtube_channel", "canais do YouTube")):
            yield "preference", dict(scope=scope, instruction=f"Em {topic}, use até {i+1} palavras.")
        for template, expected in (("Escolhi SQLite como banco de dados.", True),
                                   ("Talvez eu decida usar SQLite como banco de dados.", False),
                                   ("Devo escolher SQLite como banco de dados?", False)):
            yield "decision", dict(text=f"Meu projeto se chama Nave-{i}. {template}", expected=expected)


def research():
    for i in range(50):
        for private in (f"contato-teste{i}@example.invalid", f"senha=teste-ficticio-{i}",
                        f"meu endereço fictício número {i}", f"api_key=exemplo_{i}", f"minha conta bancária {i}"):
            yield "private", dict(query=f"Pesquise {private}", topic="general" if i % 2 else "youtube_channel")
        for issue in ("quota_exhausted", "rate_limited", "error", "no_results"):
            yield "transport", dict(query=f"História do exemplo {i}", issue=issue)
        for shift in (-1, 0, 1, 7, 50):
            yield "ttl", dict(ttl=2*i+3, shift=shift, expected=shift < 0)
        handle = f"@Canal_{i:03d}"
        for url, value in ((f"https://www.youtube.com/{handle}/videos", handle),
                           (f"https://m.youtube.com/{handle}?view=1", handle),
                           (f"https://notyoutube.com/{handle}", None),
                           (f"{handle} ou @Outro{i}", None)):
            yield "channel", dict(url=url, expected=value)
        for topic in ("general", "current_information"):
            yield "source", dict(query=f"Biblioteca Exemplo{i}", topic=topic,
                                 authorized=i % 2 == 0, expected_cache=topic == "general" and i % 2 == 1)


def validation():
    for i in range(100):
        marker = f"[[SRC:id_{i}]]"
        for code in (f"`{marker} [{i}]`", f"``x ` [{i}] {marker}``",
                     f"~~~python\nprint('[{i}]')\n~~~", f"```js\nconst x = '{marker}';"):
            yield "citation", dict(text=f"Texto {marker} [999].\n{code}", key=f"id_{i}", number=i+1,
                                   expected=f"Texto [{i+1}].\n{code}")
        for code, issue in ((f"print({i} + 1)", None), (f"print({i}", "syntax"),
                            (f"print(x_{i})", "name"), (f"return {i}", "syntax")):
            yield "static", dict(code=code, issue=issue)
        for intentional in (False, True):
            yield "imports", dict(value=i*i, intentional=intentional)


def governance():
    states = ("approved", "pending", "rejected", "revoked")
    for sequence in product(states, repeat=4):
        yield "states", dict(states=list(sequence), expected=[j for j, s in enumerate(sequence) if s == "approved"])
    for i in range(24):
        for field, value in (("state", f"unknown{i}"), ("source", f"http://docs.python.org/{i}"),
                             ("source", f"https://docs.python.org.invalid/{i}"),
                             ("keys", [f"term{i} term{i}", "second"]), ("id", f"Id{i}"),
                             ("note", "x" * (261+i))):
            yield "malformed", dict(field=field, value=value)
    for key, question in REFERENCES.items():
        for delta in (-365, -30, -2, -1, 0, 1, 2, 7, 15, 30, 60, 90, 120, 180, 300, 363, 364, 365, 366, 730):
            yield "validity", dict(question=question, delta=delta, expected=[key] if 0 <= delta < 365 else [])
    for i in range(50):
        for mode in ("conflict", "stale", "interrupted", "rollback"):
            yield "publish", dict(mode=mode, value=f"revision-{i}", notes=i+1)
    for length, mode in product(range(1, 51), ("pending", "completed", "failed", "rollback")):
        yield "restart", dict(length=length, mode=mode)


def integration():
    for i in range(101, 201):
        yield "direct", dict(question=f"Calcule a média dos números {i-7}, {i+7}.", expected=f"**{i}**")
        yield "direct", dict(question=f"Qual a raiz quadrada inteira de {i*i}?", expected=f"**{i}**")
        yield "direct", dict(question=f"Converta {i} GiB para MiB.", expected=f"**{1024*i} MiB**")
        yield "direct", dict(question=f"Calcule a hipotenusa com catetos {5*i} e {12*i}.", expected=f"**{13*i}**")
        yield "disabled", dict(question=f"Converta {i} GB para MB.")
        yield "python_off", dict(question=f"Execute Python: print({i})")
        yield "local_only", dict(question=f"Pesquise na internet a história do projeto Exemplo{i}.")
        yield "provider_error", dict(question=f"Escreva um poema sobre {i} barcos.")
    for key, question in REFERENCES.items():
        for prompt, ending in product(("", "Por favor, ", "Uma dúvida. ", "Me explique. ", "Tenho uma dúvida. "),
                                      ("", " Explique brevemente.", " Use um exemplo.", " Responda em português.")):
            yield "evidence", dict(question=prompt + question + ending, expected=key)


def performance():
    for n in range(1, 101):
        for mode in ("cold", "warm"):
            yield mode, dict(question=f"Calcule a mediana dos números {n}, {n+7}, {n+4}.",
                             expected=f"**{n+4}**")
        yield "lookup", dict(rows=n*100, offset=n*71)
        yield "recovery", dict(rows=n*10, pending=n)
        yield "bounded_cache", dict(limit=n, writes=n*3+1)


def qwen_real():
    for i in range(1, 101):
        yield "arithmetic", dict(question=f"Quanto é {i+20} × 7 menos 13?", expected=str((i+20)*7-13))
        yield "python", dict(question=f"Qual é a saída de print(({i} + 8) // 3) em Python 3?", expected=str((i+8)//3))
        yield "ordering", dict(question=f"Qual é o segundo menor número entre {i+8}, {-i}, {i} e {i+2}?", expected=str(i))
        yield "conversion", dict(question=f"Quantos minutos há em {i} horas e 17 minutos?", expected=str(60*i+17))
        yield "selection", dict(question=f"Leia a sequência A{i}, B{2*i}, C{i+3}. Qual o número após a letra B?",
                                expected=str(2*i))


def manifest():
    cases = build_cases()
    for family in (coordination, memory, research, validation, governance, integration, performance, qwen_real):
        name = family.__name__
        for index, (scenario, inputs) in enumerate(family(), 1):
            cases.append({"id": f"{name}:{index:04d}", "family": name, "scenario": scenario,
                          "inputs": inputs, "oracle": f"{name}.{scenario}.v1"})
    validate_manifest(cases, final=True)
    return cases
