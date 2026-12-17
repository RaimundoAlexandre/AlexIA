"""Avaliação local de escrita. Roda em processo separado com banco de ensaio."""
from datetime import datetime
from functools import partial
from pathlib import Path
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
from scripts.benchmark_sinapse_hardware import check_environment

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


def main():
    check_environment()
    print("Preparando o modelo local...", flush=True)
    try:
        local.ensure_local_server()
        if local._process is None or local._process.poll() is not None:
            raise RuntimeError("Não consegui confirmar que o servidor pertence ao teste.")
        rows = compare_answers(local.generate_reply)
        controlled_rows = compare_answers(local.generate_reply, controlled=True)
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        path = LOGS_DIR / datetime.now().strftime("respostas-%Y%m%d-%H%M%S.txt")
        with path.open("x", encoding="utf-8-sig") as report:
            report.write(format_report(rows))
            report.write("\n" + "=" * 72 + "\n\n")
            report.write(format_report(controlled_rows))
        print("Relatório salvo em", path)
    finally:
        if local._process is not None and local._process.poll() is None:
            local.stop_local_server()


if __name__ == "__main__":
    try:
        main()
    except (HTTPException, OSError, RuntimeError, ValueError) as error:
        raise SystemExit(f"Validação interrompida. {error}") from None
