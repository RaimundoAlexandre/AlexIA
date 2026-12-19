"""10.000 mensagens pelo backend real com geração neural simulada.
Não confundir aprovação de roteamento e verificação com acurácia semântica.
"""
from collections import Counter
from contextlib import ExitStack
from datetime import date
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from backend.api import routes
from backend.core import database
from backend.memory import sinapse
from scripts.acceptance.robustness_cases import base_groups, variant
from scripts.validate_answers import seed_feedback


class RobustnessCorpusTests(TestCase):
    def test_10000_messages(self):
        groups = tuple(base_groups())
        self.assertEqual(len(groups), 20)
        self.assertTrue(all(len(group) == 10 for _, group in groups))
        self.assertEqual(len({case[0] for _, group in groups for case in group}), 200)
        counts, sources, failures, examples = Counter(), Counter(), Counter(), {}
        distinct = set()
        with TemporaryDirectory() as folder, ExitStack() as outer:
            outer.enter_context(patch.object(sinapse, "INDEXES", Path(folder) / "indices"))
            outer.callback(sinapse._prepare.cache_clear)
            clock = outer.enter_context(patch.object(sinapse, "date", wraps=date))
            clock.today.return_value = date(2026, 12, 17)
            research = outer.enter_context(patch.object(routes, "execute_research",
                side_effect=AssertionError("Pesquisa não permitida no ensaio local.")))
            model = outer.enter_context(patch.object(routes, "generate_local_reply",
                return_value="Resposta simulada; qualidade semântica não avaliada."))
            for index in range(50):
                # Banco novo por apresentação: histórico de dez turnos por conversa,
                # sem acumular milhares de avaliações fictícias entre condições.
                path = Path(folder) / f"robust-{index}.sqlite3"
                database.initialize_database(path)
                with patch.object(routes, "connect", partial(database.connect, path)):
                    seed_feedback()
                    routes.update_config(routes.ConfigInput(mode="local", provider="local",
                        feedback_learning_enabled=True, sinapse_enabled=True))
                    for label, group in groups:
                        cid = routes.create_conversation()["conversation"]["id"]
                        previous = None
                        for position, (base, kind, fragments, criterion) in enumerate(group, 1):
                            question = variant(base, kind, index)
                            distinct.add(question)
                            counts[label] += 1
                            model.reset_mock()
                            try:
                                result = routes.send_message(cid, routes.MessageInput(content=question))
                                source = result["source"]
                                sources[source] += 1
                                self.assertEqual(result["user_message"], question, "texto alterado")
                                self.assertTrue(result["assistant_message"].strip(), "resposta vazia")
                                metadata = result["research_metadata"]
                                if metadata is not None:
                                    self.assertEqual(metadata.get("status"), "local_only",
                                                     "pesquisa externa")
                                    self.assertFalse(metadata.get("sources"), "fontes externas")
                                    self.assertIsNone(metadata.get("provider"), "provedor externo")
                                if metadata is not None:
                                    # O aviso sem geração é correto para consulta atual
                                    # remota, não para uma dúvida local ou conceitual.
                                    self.assertEqual(base, "Que horas são em Tóquio agora?",
                                                     "bloqueio indevido de pergunta local")
                                    self.assertEqual(source, "local")
                                    model.assert_not_called()
                                    self.assertIn("No modo Local, a AlexIA não consulta a internet.",
                                                  result["assistant_message"])
                                    self.assertIn("não vou apresentar referências",
                                                  result["assistant_message"])
                                elif source == "local":
                                    model.assert_called_once()
                                    prompt = model.call_args.args[0]
                                    self.assertEqual(prompt[-1]["content"].rsplit("\n", 1)[0], question,
                                                     "pergunta do modelo alterada")
                                    self.assertIn(prompt[-1]["content"].splitlines()[-1],
                                                  ("/think", "/no_think"))
                                    if kind == "social":
                                        self.assertEqual(len(prompt), 1, "saudação recuperou histórico")
                                        self.assertIn("Retribua apenas a saudação",
                                                      model.call_args.kwargs["memory_context"],
                                                      "saudação não reconhecida")
                                        self.assertNotIn("feedback_delivery", model.call_args.kwargs)
                                        self.assertFalse(model.call_args.kwargs.get("local_evidence"))
                                    if kind == "followup" and index < 15:
                                        self.assertIn(previous, [m["content"] for m in prompt[:-1]],
                                                      "retomada perdeu a pergunta anterior")
                                else:
                                    model.assert_not_called()
                                if kind == "direct":
                                    # Pontuação ou erro linguístico pode tornar a gramática
                                    # inconclusiva. Nunca aceitar resposta direta errada.
                                    self.assertIn(source, ("sinapse", "local"))
                                    if index == 0:
                                        self.assertEqual(source, "sinapse", "verificador perdeu caso-base")
                                    if source == "sinapse":
                                        for fragment in fragments:
                                            self.assertIn(fragment, result["assistant_message"],
                                                          "resultado determinístico incorreto")
                                elif kind in ("date", "time"):
                                    self.assertIn(source, ("application", "local"))
                                    self.assertEqual(source, "application", "relógio local não acionado")
                                elif kind == "application":
                                    self.assertIn(source, ("application", "local"))
                                    if index == 0:
                                        self.assertEqual(source, "application")
                                else:
                                    self.assertEqual(source, "local", "certificação indevida")
                                with routes.connect() as db:
                                    saved = db.execute(
                                        "SELECT role,content FROM messages WHERE conversation_id=? ORDER BY id",
                                        (cid,)).fetchall()
                                    self.assertEqual(len(saved), position * 2, "perda/duplicação no histórico")
                                    self.assertEqual(tuple(saved[-2]), ("user", question))
                                    self.assertEqual(tuple(saved[-1]), ("assistant", result["assistant_message"]))
                            except Exception as exc:
                                # Contabilizar casos, não número de asserções.
                                key = f"{kind}: {type(exc).__name__}: {str(exc).splitlines()[-1][:140]} | base={base}"
                                failures[key] += 1
                                examples.setdefault(key, (label, index, question, criterion))
                            previous = question
                    with routes.connect() as db:
                        self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
                if (index+1) % 5 == 0:
                    print(f"Robustez: {(index+1)*200}/10000; falhas={sum(failures.values())}", flush=True)
            research.assert_not_called()
        self.assertEqual(sum(counts.values()), 10000)
        self.assertTrue(all(n == 500 for n in counts.values()))
        print("Robustez: textos distintos =", len(distinct), "origens =", dict(sources), flush=True)
        print("Robustez: falhas por comportamento =", dict(failures), flush=True)
        print("Robustez: exemplos =", examples, flush=True)
        self.assertFalse(failures, f"{sum(failures.values())} casos reprovados: {dict(failures)}")
