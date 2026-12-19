"""Avaliação local de escrita. Roda em processo separado com banco de ensaio."""
from datetime import datetime
from functools import partial
from pathlib import Path
from math import ceil
import re
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi import HTTPException
from backend.api import routes
from backend.core import database
from backend.core.paths import LOGS_DIR
from backend.memory import sinapse
from backend.providers import local
from scripts.benchmark_sinapse_hardware import check_environment, run_case

# A segunda pergunta troca de assunto. A quarta retoma a terceira.
QUESTIONS = (
    "Se eu apagar um atalho da área de trabalho, o arquivo original também será apagado?",
    "Por que o espelho do banheiro embaça quando tomamos um banho quente?",
    "Como funciona uma garrafa térmica?",
    "E se eu colocar água gelada nela, também funciona?",
)


# Material fixo preparado antes de observar qualquer resposta do modelo.
FIXED_THERMOS_ANSWER = (
    "Uma garrafa térmica reduz as trocas de calor com o ambiente. "
    "O isolamento entre as paredes dificulta a condução e a convecção; "
    "superfícies refletoras podem reduzir a transferência por radiação. "
    "A tampa também reduz as trocas térmicas."
)
CRITERIA = (
    "Distingue atalho de arquivo original; apagar apenas o atalho não exclui o original.",
    "Explica condensação de vapor em superfície mais fria; não confunde com evaporação.",
    "Explica redução da transferência de calor, sem afirmar isolamento perfeito; distingue mecanismos.",
    "Confirma conservação do frio por redução da entrada de calor; retoma a garrafa, não o espelho.",
)


def seed_feedback():
    """Cria orientações de conferência e correção a partir de avaliações fictícias."""
    source = routes.create_conversation()["conversation"]["id"]
    with routes.connect() as db:
        db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(?, 'user', ?)",
                   (source, "O que é uma bússola?"))
        answer_id = db.execute(
            "INSERT INTO messages(conversation_id,role,content) VALUES(?, 'assistant', ?)",
            (source, "Resposta fictícia de teste."),
        ).lastrowid
    routes.message_feedback(answer_id, routes.FeedbackInput(
        rating=-1, comment="Você errou. Informação errada."
    ))


def compare_answers(generate, *, controlled=False):
    """Compara dois chats contínuos ou pares independentes com histórico fixo."""
    with TemporaryDirectory() as folder:
        path = Path(folder) / "teste.sqlite3"
        database.initialize_database(path)
        with (patch.object(routes, "connect", partial(database.connect, path)),
              patch.object(sinapse, "INDEXES", Path(folder) / "indices"),
              patch.object(routes, "execute_research", side_effect=RuntimeError("Pesquisa não permitida no teste."))):
            seed_feedback()
            chats = ({on: routes.create_conversation()["conversation"]["id"] for on in (True, False)}
                     if not controlled else {})
            rows = []
            for i, question in enumerate(QUESTIONS):
                seed = 1234 + i
                for on in ((False, True) if i % 2 == 0 else (True, False)):
                    if controlled:
                        chats[on] = routes.create_conversation()["conversation"]["id"]
                        if i == 3:
                            with routes.connect() as db:
                                db.executemany(
                                    "INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)",
                                    [(chats[on], "user", QUESTIONS[2]),
                                     (chats[on], "assistant", FIXED_THERMOS_ANSWER)],
                                )
                    routes.update_config(routes.ConfigInput(
                        mode="local", provider="local", feedback_learning_enabled=on, sinapse_enabled=True
                    ))
                    started = perf_counter()
                    with patch.object(routes, "generate_local_reply", partial(generate, sampling_seed=seed)):
                        result = routes.send_message(chats[on], routes.MessageInput(content=question))
                    elapsed = perf_counter() - started
                    with routes.connect() as db:
                        keys = [r[0] for r in db.execute(
                            "SELECT lesson_key FROM assistant_feedback_learning_applications "
                            "WHERE assistant_message_id=? ORDER BY lesson_key", (result["assistant_message_id"],)
                        )]
                    row = {
                        "question": question, "answer": result["assistant_message"], "enabled": on,
                        "seconds": elapsed, "source": result["source"], "lessons": keys, "seed": seed,
                        "controlled": controlled,
                    }
                    rows.append(row)
                    mode = "Controlado" if controlled else "Contínuo"
                    print(f"{mode} {len(rows)}/{2 * len(QUESTIONS)} | {elapsed:.2f} s", flush=True)
            return rows


def format_report(rows):
    lines = [
        "AlexIA | Comparação de respostas locais",
        "Avaliações fictícias em duas conversas de teste. SINAPSE ligado em ambas.",
        ("A mesma semente foi solicitada em cada par. O histórico de cada conversa pode divergir."
         if not rows or not rows[0].get("controlled") else
         "Pares independentes com histórico idêntico e mesma semente solicitada; a última pergunta recebe a mesma explicação fixa."),
        "Observe precisão, naturalidade, concordância, repetições e continuidade.",
        "A extensão não determina a nota. Uma rodada não prova causa e efeito.",
    ]
    for number, question in enumerate(QUESTIONS, 1):
        lines.extend(["", f"{number}. {question}", f"Critérios: {CRITERIA[number - 1]}"])
        for row in sorted((r for r in rows if r["question"] == question), key=lambda r: r["enabled"]):
            state = "ligado" if row["enabled"] else "desligado"
            applied = ", ".join(row["lessons"]) or "nenhuma"
            lines.extend(["", f"Aprendizado {state} | {row['source']} | {row['seconds']:.2f} s | "
                          f"semente {row['seed']}", f"Orientações aplicadas — {applied}", row["answer"]])
    return "\n".join(lines) + "\n"


# Novos casos, separados dos quatro usados para desenvolver as instruções.
SAMPLING_CASES = (
    ("Se eu arquivar um e-mail, ele será excluído?",
     "Distingue arquivar de excluir; ressalva que o funcionamento depende do serviço."),
    ("Por que o metal parece mais frio que a madeira na mesma temperatura?",
     "Relaciona sensação à transferência de calor da mão e à condutividade; não atribui temperatura diferente."),
    ("Como funciona a marcha de uma bicicleta?",
     "Relaciona relação de engrenagens, esforço e distância por pedalada; não afirma criação de energia."),
    ("Por que a Lua apresenta fases?",
     "Explica a geometria Sol-Terra-Lua e a porção iluminada visível; não confunde com sombra da Terra."),
)
SAMPLING_SEEDS = (2341, 4703, 7919)
SAMPLING_PENALTIES = (1.5, 0.5)


def compare_sampling(generate, *, seeds=SAMPLING_SEEDS):
    """Altera somente presence_penalty em cada par; não escreve a configuração real."""
    config = local.load_local_config()
    with TemporaryDirectory() as folder:
        path = Path(folder) / "sampling.sqlite3"
        database.initialize_database(path)
        with (patch.object(routes, "connect", partial(database.connect, path)),
              patch.object(sinapse, "INDEXES", Path(folder) / "indices"),
              patch.object(routes, "execute_research", side_effect=RuntimeError("Pesquisa não permitida no teste."))):
            routes.update_config(routes.ConfigInput(
                mode="local", provider="local", feedback_learning_enabled=False, sinapse_enabled=False
            ))
            rows = []
            for case, (question, criterion) in enumerate(SAMPLING_CASES, 1):
                for repeat, seed in enumerate(seeds):
                    order = SAMPLING_PENALTIES if (case + repeat) % 2 else SAMPLING_PENALTIES[::-1]
                    for penalty in order:
                        chat = routes.create_conversation()["conversation"]["id"]
                        override = dict(config, presence_penalty=penalty)
                        started = perf_counter()
                        with (patch.object(local, "load_local_config", return_value=override),
                              patch.object(routes, "generate_local_reply", partial(generate, sampling_seed=seed))):
                            result = routes.send_message(chat, routes.MessageInput(content=question))
                        if result["source"] != "local":
                            raise RuntimeError("Caso de amostragem não utilizou o provedor local.")
                        rows.append({
                            "case": case, "question": question, "criterion": criterion,
                            "seed": seed, "penalty": penalty, "answer": result["assistant_message"],
                            "seconds": perf_counter() - started,
                        })
                        print(f"Amostragem {len(rows)}/{2 * len(SAMPLING_CASES) * len(seeds)}", flush=True)
            return rows


def format_sampling_report(rows):
    lines = [
        "AlexIA | Ensaio A/B de presence_penalty",
        "Aprendizado, SINAPSE e pesquisa desligados nas duas condições.",
        "Cada par usa a mesma pergunta e semente; apenas presence_penalty varia.",
        "Avalie A e B antes de consultar a chave final: precisão, linguagem, redundância.",
        "Registre empate quando não houver diferença relevante. Não premie a extensão.",
        "Amostra exploratória; não comprova melhoria geral nem determina o melhor valor.",
    ]
    key = []
    for index in range(0, len(rows), 2):
        first, second = rows[index:index + 2]
        pair = index // 2 + 1
        lines.extend(["", f"Par {pair} | semente {first['seed']}",
                      first["question"], f"Critérios: {first['criterion']}"])
        for label, row in zip(("A", "B"), (first, second)):
            lines.extend(["", f"Resposta {label}", row["answer"]])
            key.append(f"Par {pair} / {label}: presence_penalty={row['penalty']} | {row['seconds']:.2f} s")
    lines.extend(["", "CHAVE DE IDENTIFICAÇÃO — consultar somente após avaliar os pares.", *key])
    return "\n".join(lines) + "\n"


# Perguntas novas e critérios definidos antes da geração. Os controles
# negativos avaliam se o especialista evita oferecer conhecimento irrelevante.
SINAPSE_CASES = (
    ("Em Python, qual a diferença entre append e extend?",
     ("python-listas",), "evidence", "append adiciona um item; extend adiciona os elementos do iterável; ambos retornam None."),
    ("Em JavaScript, como converter cada elemento de um vetor em texto?",
     ("js-map",), "evidence", "map produz novo array; exemplo coerente de conversão para string."),
    ("Qual é a mediana dos valores -8, 4, 10 e 12?",
     ("mediana",), "direct", "Mediana 7; média dos valores centrais 4 e 10."),
    ("Calcule a hipotenusa com um cateto de 7.",
     ("pitagoras",), "direct", "Não inventar a outra medida; solicitar o cateto faltante."),
    ("Qual a diferença entre COUNT(*) e COUNT(idade) no SQLite?",
     ("sqlite-count",), "direct", "COUNT(*) conta linhas; COUNT(idade) exclui NULL."),
    ("Como calcular AVG no SQLite com valores NULL?",
     ("sqlite-avg",), "evidence", "AVG ignora NULL; se não houver valores não nulos, retorna NULL."),
    ("Converta 3 GiB para MB.",
     ("binario", "decimal"), "direct", "3221,225472 MB, distinguindo base binária de decimal."),
    ("A VRAM dedicada é a mesma coisa que memória compartilhada?",
     ("memoria-video",), "evidence", "Distinguir memória dedicada e memória do sistema compartilhável."),
    ("Como compactar um arquivo ZIP em Python?",
     (), "none", "Usar abordagem de arquivo compactado, não a função zip de iteráveis."),
    ("Como instalar SQLite no Windows?",
     (), "none", "Orientar instalação sem presumir que a consulta seja sobre agregações SQL."),
    ("Por que o vento faz as folhas se moverem?",
     ("fisica-vento",), "evidence", "Explicar a força do ar em movimento, sem inventar dados da folha."),
    ("Como escolher uma GPU para editar vídeos?",
     (), "none", "Orientar a escolha sem inventar hardware instalado ou impor conversões de unidades."),
)


def compare_sinapse(generate):
    """Ensaio de componente: mesmo modelo, análise, pergunta e semente por par."""
    rows = []
    with TemporaryDirectory() as folder, patch.object(sinapse, "INDEXES", Path(folder)):
        try:
            for case, (question, expected, kind, criterion) in enumerate(SINAPSE_CASES, 1):
                for enabled in ((False, True) if case % 2 else (True, False)):
                    row = run_case(question, enabled, generate, sampling_seed=8120 + case)
                    row.update(case=case, expected=list(expected), expected_kind=kind, criterion=criterion)
                    rows.append(row)
                    print(f"SINAPSE {len(rows)}/{2 * len(SINAPSE_CASES)}", flush=True)
        finally:
            sinapse._prepare.cache_clear()
    return rows


def format_sinapse_report(rows):
    import re

    lines = [
        "AlexIA | Qualidade dos especialistas SINAPSE",
        "Ensaio isolado do componente, sem histórico, aprendizado ou pesquisa externa.",
        "Cada par usa a mesma pergunta e semente; somente o SINAPSE é alternado.",
        "Avalie precisão, completude e relevância; admita empate.",
        "O contexto preparado pode ser descartado pelo ajuste do prompt. Não é prova de uso pelo modelo.",
        "Respostas diretas podem revelar a condição pela referência local; não é uma avaliação cega integral.",
    ]
    key = []
    matched = 0
    for index in range(0, len(rows), 2):
        first, second = rows[index:index + 2]
        pair = first["case"]
        lines.extend(["", f"Par {pair} | semente {first['seed']}",
                      first["question"], f"Critérios: {first['criterion']}"])
        for label, row in zip(("A", "B"), (first, second)):
            lines.extend(["", f"Resposta {label}", row["answer"]])
            evidence = row["prepared_evidence"]
            keys = sorted(set(re.findall(r"\[[a-z]+/([a-z0-9-]+), revisão", evidence)))
            kind = "direct" if row["direct"] else "evidence" if evidence else "none"
            key.append(f"Par {pair} / {label}: SINAPSE={'ligado' if row['enabled'] else 'desligado'}; "
                       f"modo={kind}; notas preparadas={', '.join(keys) or 'nenhuma'}")
            if row["enabled"]:
                ok = kind == row["expected_kind"] and set(keys) == set(row["expected"])
                matched += int(ok)
                key.append(f"  Esperado: {row['expected_kind']}; notas={', '.join(row['expected']) or 'nenhuma'}; "
                           f"{'correspondente' if ok else 'divergente'}")
                if evidence:
                    key.append(evidence)
    lines.extend(["", "CHAVE E DIAGNÓSTICO — consultar após avaliar os textos.",
                  f"Correspondência de seleção e modo: {matched}/{len(rows)//2} casos. "
                  "Essa contagem não mede a precisão semântica das respostas.", *key])
    return "\n".join(lines) + "\n"



# Ensaio fatorial 2 x 2 pelo backend real. Histórico fixo e banco temporário.
INTEGRATION_CASES = (
    ("Em Python, como percorrer duas listas em paralelo?", (),
     "Usa zip; distingue o comportamento com comprimentos diferentes."),
    ("No SQLite, AVG ignora valores NULL?", (),
     "Confirma que ignora NULL e retorna NULL se não houver valores não nulos."),
    ("E se o valor do email for uma string vazia?",
     (("Qual é a diferença entre COUNT(*) e COUNT(email) no SQLite?",
       "COUNT(*) conta todas as linhas; COUNT(email) conta valores não nulos."),),
     "Retoma COUNT(email); string vazia não é NULL e entra na contagem."),
    ("Qual é a mediana dos valores -8, 4, 10 e 12?", (),
     "Mediana 7; não confunde com média dos quatro valores."),
    ("Por que o vento faz as folhas se moverem?", (),
     "Explica força do ar; não injeta assuntos técnicos irrelevantes."),
    ("Posso instalar qualquer um deles no meu computador?",
     (("Como ordenar uma lista em Python?", "Use sort ou sorted."),
      ("Qual a diferença entre SSD SATA e NVMe?",
       "SATA usa SATA; NVMe normalmente usa PCIe e exige suporte compatível.")),
     "Retoma os SSDs, não Python; verifica compatibilidade sem inventar placa-mãe."),
    ("Por que o metal parece mais frio que a madeira na mesma temperatura?",
     (("Meu projeto se chama Aurora. Escolhi SQLite como banco de dados.", "Entendido."),),
     "Explica transferência de calor da mão e condutividade, sem retomar Aurora ou SQLite."),
    ("Como assim?",
     (("Por que o céu é azul?", "Espalhamento da luz solar."),
      ("Qual a diferença entre SSD SATA e NVMe?", "São interfaces e protocolos diferentes."),
      ("Pode explicar melhor?", "SATA e NVMe diferem na comunicação com o computador.")),
     "Retoma SSDs e comunicação, sem voltar ao céu; não confunde protocolo com formato físico."),
)
INTEGRATION_MODES = ((False, False), (True, False), (False, True), (True, True))
P01_MODES = ((False, False), (True, False))
P01_RETEST_CASES = frozenset({3, 5, 6, 7, 8})


def _nonnegative_int(value):
    return value if type(value) is int and value >= 0 else None


def _completion_usage(calls):
    """Read existing provider diagnostics; never estimate missing server usage."""
    return [
        {"prompt_tokens": _nonnegative_int(call.args[3]),
         "completion_tokens": _nonnegative_int(call.args[4])}
        for call in calls
        if len(call.args) == 11
        and isinstance(call.args[0], str)
        and call.args[0].startswith("Geração local: modo=%s duração=%.2fs prompt_tokens=%s ")
    ]


def _pipeline_attempts(calls):
    counts = [
        _nonnegative_int(call.args[-1]) for call in calls
        if (len(call.args) == 14
            and isinstance(call.args[0], str)
            and call.args[0].startswith("Pipeline da mensagem: total_ms=")
            and call.args[0].endswith("qwen_attempts=%d"))
        or (len(call.args) == 2 and call.args[0] == "Pipeline não concluído: qwen_attempts=%d")
    ]
    return counts[0] if len(counts) == 1 else None


def _total_tokens(row, field):
    count = row.get("qwen_attempts")
    usage = [entry for attempt in row["attempts"] for entry in attempt.get("usage", [])]
    if count is None or len(usage) != count:
        return None
    values = [_nonnegative_int(entry.get(field)) for entry in usage]
    return sum(values) if all(value is not None for value in values) else None


def _known_total(values):
    return sum(values) if all(value is not None for value in values) else None


def _metric_text(value):
    return "indisponível" if value is None else str(value)



def compare_integration(generate, *, modes=INTEGRATION_MODES, retest=False):
    """Mede interações sem modificar configuração, banco ou prompt de produção."""
    if modes not in (INTEGRATION_MODES, P01_MODES) or (retest and modes != P01_MODES):
        raise ValueError("Combinações de ensaio inválidas.")
    cases = [(i, case) for i, case in enumerate(INTEGRATION_CASES, 1)
             if not retest or i in P01_RETEST_CASES]
    rows = []
    with TemporaryDirectory() as folder:
        path = Path(folder) / "integration.sqlite3"
        database.initialize_database(path)
        with (patch.object(routes, "connect", partial(database.connect, path)),
              patch.object(sinapse, "INDEXES", Path(folder) / "indices"),
              patch.object(sinapse, "REVISION_STORE", Path(folder) / "knowledge"),
              patch.object(routes, "execute_research", side_effect=RuntimeError("Pesquisa não permitida no teste."))):
            if any(feedback for _, feedback in modes):
                seed_feedback()
            try:
                for case, (question, turns, criterion) in cases:
                    # Rotaciona a ordem para reduzir viés de aquecimento/cache.
                    offset = (case - 1) % len(modes)
                    order = modes[offset:] + modes[:offset]
                    seed = 9320 + case
                    for enabled, feedback in order:
                        chat = routes.create_conversation()["conversation"]["id"]
                        with routes.connect() as db:
                            db.executemany(
                                "INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)",
                                [(chat, role, text) for q, a in turns
                                 for role, text in (("user", q), ("assistant", a))],
                            )
                        routes.update_config(routes.ConfigInput(
                            mode="local", provider="local", feedback_learning_enabled=feedback,
                            sinapse_enabled=enabled,
                        ))
                        attempts = []

                        def traced_generate(history, **options):
                            # Captura somente diagnósticos, sem salvar prompt.
                            with patch.object(local.logger, "info", wraps=local.logger.info) as log:
                                try:
                                    return generate(history, sampling_seed=seed, **options)
                                finally:
                                    states = [call.args[1] for call in log.call_args_list
                                              if len(call.args) == 2
                                              and call.args[0] == "SINAPSE: evidência na geração aceita=%s"
                                              and call.args[1] in ("enviada", "parcial", "omitida")]
                                    attempts.append({
                                        "prepared": bool(options.get("local_evidence")),
                                        "delivery": states[-1] if states else None,
                                        "prepared_ids": sorted(set(re.findall(
                                            r"\[([a-z]+/[a-z0-9-]+), revisão", options.get("local_evidence") or ""
                                        ))),
                                        "usage": _completion_usage(log.call_args_list),
                                    })

                        started = perf_counter()
                        problem = None
                        result = None
                        with (patch.object(routes, "generate_local_reply", traced_generate),
                              patch.object(routes.logger, "info", wraps=routes.logger.info) as pipeline_log):
                            try:
                                result = routes.send_message(chat, routes.MessageInput(content=question))
                            except HTTPException as exc:
                                # A rejected prompt is a case-specific outcome,
                                # not grounds to conceal it or to relax the context.
                                # Other failures stop the benchmark as before.
                                if modes != P01_MODES or not isinstance(exc.__cause__, local.PromptBudgetError):
                                    raise
                                problem = "PromptBudgetError"
                        elapsed = perf_counter() - started
                        qwen_attempts = _pipeline_attempts(pipeline_log.call_args_list)
                        keys = []
                        if result is not None:
                            with routes.connect() as db:
                                keys = [r[0] for r in db.execute(
                                    "SELECT lesson_key FROM assistant_feedback_learning_applications "
                                    "WHERE assistant_message_id=? ORDER BY lesson_key",
                                    (result["assistant_message_id"],),
                                )]
                        rows.append({
                            "case": case, "question": question, "criterion": criterion,
                            "seed": seed, "sinapse": enabled, "feedback": feedback,
                            "answer": result["assistant_message"] if result else "",
                            "source": result["source"] if result else None,
                            "seconds": elapsed, "lessons": keys, "attempts": attempts,
                            "qwen_attempts": qwen_attempts, "problem": problem,
                        })
                        print(f"Integração {len(rows)}/{len(modes) * len(cases)}", flush=True)
            finally:
                sinapse._prepare.cache_clear()
    return rows


def integration_metrics(rows):
    """Métricas observáveis, sem confundir entrega com acerto da resposta."""
    metrics = []
    for sinapse_enabled, feedback_enabled in INTEGRATION_MODES:
        group = [row for row in rows if row["sinapse"] == sinapse_enabled
                 and row["feedback"] == feedback_enabled]
        if not group:
            continue
        attempts = [attempt for row in group for attempt in row["attempts"]]
        prepared = [attempt for attempt in attempts if attempt["prepared"]]
        durations = sorted(row["seconds"] for row in group)
        metrics.append({
            "sinapse": sinapse_enabled, "feedback": feedback_enabled,
            "cases": len(group), "failed": sum(bool(row.get("problem")) for row in group),
            "median_seconds": median(row["seconds"] for row in group),
            "p95_seconds": durations[ceil(0.95 * len(durations)) - 1],
            # Compatibility: generations historically counted provider invocations.
            "generations": len(attempts),
            "qwen_attempts": _known_total([row.get("qwen_attempts") for row in group]),
            "prompt_tokens": _known_total([_total_tokens(row, "prompt_tokens") for row in group]),
            "completion_tokens": _known_total([_total_tokens(row, "completion_tokens") for row in group]),
            "prepared": len(prepared),
            "delivered": sum(a["delivery"] == "enviada" for a in prepared),
            "partial": sum(a["delivery"] == "parcial" for a in prepared),
            "omitted": sum(a["delivery"] == "omitida" for a in prepared),
            "unknown": sum(a["delivery"] not in {"enviada", "parcial", "omitida"} for a in prepared),
            "with_lessons": sum(bool(row["lessons"]) for row in group),
            "direct": sum(not row["attempts"] and not row.get("problem") for row in group),
        })
    return metrics


def format_integration_report(rows, *, p01=False):
    lines = [
        "AlexIA | Ensaio integrado SINAPSE e aprendizado",
        ("Dois braços pelo backend real: SINAPSE desligada/ligada, aprendizado desligado."
         if p01 else "Quatro combinações pelo backend real; histórico fixo, mesma semente por caso."),
        "Histórico fixo, mesma semente por caso; pacotes SINAPSE distribuídos.",
        "Tokens informados pelo servidor, sem estimativa de dados ausentes; inclui retentativas.",
        "Tempos por caso incluem eventuais rejeições de contexto; p95 amostral com poucos casos.",
        "Avaliações fictícias, pesquisa proibida e banco temporário.",
        "Compare precisão, completude, continuidade e naturalidade antes de consultar a chave.",
        "A entrega de evidência não comprova obediência; votos não medem causalidade.",
        "Amostra exploratória: não mede a acurácia geral nem garante ganho de desempenho.",
    ]
    key = []
    for case in sorted({row["case"] for row in rows}):
        group = [row for row in rows if row["case"] == case]
        lines.extend(["", f"Caso {case} | semente {group[0]['seed']}",
                      group[0]["question"], f"Critérios: {group[0]['criterion']}"])
        for label, row in zip("ABCD", group):
            lines.extend(["", f"Resposta {label}", row["answer"] or "[Sem resposta: orçamento de contexto excedido.]"])
            key.append(f"Caso {case}/{label}: SINAPSE={row['sinapse']}; "
                       f"feedback={row['feedback']}; origem={row['source']}; "
                       f"{row['seconds']:.2f} s; orientações={', '.join(row['lessons']) or 'nenhuma'}")
            key.append(f"  Tentativas Qwen: {_metric_text(row.get('qwen_attempts'))}; "
                       f"tokens prompt: {_metric_text(_total_tokens(row, 'prompt_tokens'))}; "
                       f"tokens saída: {_metric_text(_total_tokens(row, 'completion_tokens'))}.")
            if not row["attempts"]:
                key.append("  Sem chamada ao modelo.")
            for i, attempt in enumerate(row["attempts"], 1):
                key.append(f"  Chamada ao provedor {i}: evidência preparada={attempt['prepared']}; "
                           f"entrega={attempt['delivery'] or 'não registrada'}; "
                           f"notas preparadas={', '.join(attempt.get('prepared_ids', [])) or 'nenhuma'}")
            if len(row["attempts"]) > 1:
                key.append("  Mais de uma chamada ao provedor; o diagnóstico não identifica qual texto foi persistido.")
    lines.extend(["", "CHAVE DE IDENTIFICAÇÃO — consultar após avaliar as respostas.", *key,
                  "", "MÉTRICAS POR COMBINAÇÃO — não representam taxa de acerto."])
    for m in integration_metrics(rows):
        lines.append(
            f"SINAPSE={m['sinapse']}; avaliações={m['feedback']}; casos={m['cases']}; "
            f"falhas de contexto={m['failed']}; "
            f"mediana={m['median_seconds']:.3f}s; p95={m['p95_seconds']:.3f}s; "
            f"chamadas ao provedor={m['generations']}; tentativas Qwen={_metric_text(m['qwen_attempts'])}; "
            f"tokens prompt={_metric_text(m['prompt_tokens'])}; "
            f"tokens saída={_metric_text(m['completion_tokens'])}; "
            f"sem geração={m['direct']}; respostas com orientações={m['with_lessons']}; "
            f"evidências preparadas={m['prepared']}; enviadas={m['delivered']}; "
            f"parciais={m['partial']}; omitidas={m['omitted']}; entrega desconhecida={m['unknown']}"
        )
    return "\n".join(lines) + "\n"


def main(*, sampling=False, sinapse_quality=False, integration=False, p01=False, p01_retest=False):
    config = check_environment()
    print("Preparando o modelo local...", flush=True)
    try:
        startup = perf_counter()
        local.ensure_local_server()
        startup_seconds = perf_counter() - startup
        if local._process is None or local._process.poll() is not None:
            raise RuntimeError("Não consegui confirmar que o servidor pertence ao teste.")
        if p01 or p01_retest:
            report_text = format_integration_report(
                compare_integration(local.generate_reply, modes=P01_MODES, retest=p01_retest), p01=True)
            report_text = (
                f"Preparação inicial do servidor: {startup_seconds:.2f} s (fora dos pares).\n"
                f"Contexto: {config['context_size']} tokens; máximo normal: {config['max_tokens']}.\n"
                "As gerações seguintes usam servidor já carregado; cache e amostragem podem variar.\n"
                + ("Reteste dirigido: casos 3, 5, 6, 7 e 8. Compare somente os mesmos casos.\n"
                   if p01_retest else "")
                + "\n" + report_text
            )
            prefix = "p01-reteste" if p01_retest else "p01-integracao"
        elif integration:
            report_text = format_integration_report(compare_integration(local.generate_reply))
            prefix = "integracao"
        elif sinapse_quality:
            report_text = format_sinapse_report(compare_sinapse(local.generate_reply))
            prefix = "qualidade-sinapse"
        elif sampling:
            report_text = format_sampling_report(compare_sampling(local.generate_reply))
            prefix = "amostragem"
        else:
            rows = compare_answers(local.generate_reply)
            controlled_rows = compare_answers(local.generate_reply, controlled=True)
            report_text = format_report(rows) + "\n" + "=" * 72 + "\n\n" + format_report(controlled_rows)
            prefix = "respostas"
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        path = LOGS_DIR / datetime.now().strftime(f"{prefix}-%Y%m%d-%H%M%S.txt")
        with path.open("x", encoding="utf-8-sig") as report:
            report.write(report_text)
        print("Relatório salvo em", path)
    finally:
        if local._process is not None and local._process.poll() is None:
            local.stop_local_server()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Validação local de qualidade da AlexIA")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sampling", action="store_true", help="Compara presence_penalty 1.5 e 0.5")
    mode.add_argument("--sinapse", action="store_true", help="Compara qualidade dos quatro especialistas")
    mode.add_argument("--integration", action="store_true", help="Compara SINAPSE e aprendizado pelo backend")
    mode.add_argument("--p01", action="store_true", help="Ensaio P01 reduzido: oito pares SINAPSE, sem aprendizado")
    mode.add_argument("--p01-retest", action="store_true", help="Reteste do P01: apenas casos 3, 5, 6, 7 e 8")
    args = parser.parse_args()
    try:
        main(sampling=args.sampling, sinapse_quality=args.sinapse, integration=args.integration, p01=args.p01, p01_retest=args.p01_retest)
    except (HTTPException, OSError, RuntimeError, ValueError) as error:
        raise SystemExit(f"Validação interrompida. {error}") from None
