"""Mil mensagens sintéticas: backend real, provedor neural simulado.
As famílias têm oráculos independentes, não reproduzem as funções de produção.
"""
from contextlib import ExitStack
from datetime import date
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from collections import Counter

from offline_routes import OfflineRouteTestCase
from backend.api import routes
from backend.core import database
from backend.memory import sinapse
from scripts.validate_answers import seed_feedback


# Controles de sintaxe e identificadores especiais; NULL tem teste próprio.
# Palavras da documentação SQLite, não derivadas da lista de produção.
SQL_CONTROLS = """
rowid oid _rowid_ true false current_date current_time current_timestamp
select from where group order by having union intersect except distinct
table create drop alter index insert update delete into values join
inner outer left right cross natural on as and or not in is isnull notnull
between case when then else end cast collate exists escape like glob match
limit offset asc desc primary foreign references check unique constraint
default begin commit rollback transaction savepoint release pragma vacuum
with recursive view trigger before after instead each for database attach
detach explain query plan replace restrict cascade conflict
""".split()


def cases(i):
    """Dez perguntas por conversa. Números variados, não respostas decoradas."""
    start = i + 2
    # Cada média é i; a mediana dos quatro valores é i+1.
    return (
        ("media", f"Calcule a média de {i-3}, {i} e {i+3}.", (f"**{i}**",)),
        ("mediana", f"Calcule a mediana de {i+5}, {i-2}, {i+2} e {i}.", (f"**{i+1}**",)),
        ("hipotenusa", f"Calcule a hipotenusa com catetos {3*i} e {4*i}.", (f"**{5*i}**",)),
        ("raiz", f"Calcule a raiz quadrada inteira de {(i+1)**2-1}.", (f"**{i}**",)),
        ("range", f"Em Python, o que retorna list(range({start}, {start+7}, 3))?",
         (str([start, start+3, start+6]),)),
        ("unidades", f"Converta {i} GiB para MiB.", (f"**{1024*i} MiB**",)),
        ("count", f"Qual a diferença entre COUNT(*) e COUNT(campo_{i}) no SQLite?",
         ("**3 linhas**", "**2 valores**", f"COUNT(campo_{i})")),
        ("identificador", f"Qual a diferença entre COUNT(*) e COUNT(preço_{i}) no SQLite?", ()),
        ("sql_especial", f"Explique COUNT(*) e COUNT({SQL_CONTROLS[(i-1) % len(SQL_CONTROLS)]}) no SQLite"
         + ("?" if i <= len(SQL_CONTROLS) else "."), ()),
        ("fora_escopo", f"Tenho {i} mudas de feijão. Por que plantas precisam de luz?", ()),
    )


class SinapseScaleTests(OfflineRouteTestCase):
    def test_1000_messages_with_real_backend_and_independent_oracles(self):
        family_counts = Counter()
        failures = []
        with TemporaryDirectory() as folder, ExitStack() as stack:
            path = Path(folder) / "scale.sqlite3"
            database.initialize_database(path)
            stack.enter_context(patch.object(routes, "connect", partial(database.connect, path)))
            stack.enter_context(patch.object(sinapse, "INDEXES", Path(folder) / "indices"))
            stack.enter_context(patch.object(sinapse, "REVISION_STORE", Path(folder) / "revision-store"))
            stack.callback(sinapse._prepare.cache_clear)
            clock = stack.enter_context(patch.object(sinapse, "date", wraps=date))
            clock.today.return_value = date(2026, 12, 17)
            research = stack.enter_context(patch.object(routes, "execute_research",
                side_effect=AssertionError("Pesquisa não permitida no corpus.")))
            model = stack.enter_context(patch.object(routes, "generate_local_reply",
                return_value="Resposta simulada; sem avaliação neural."))
            seed_feedback()
            routes.update_config(routes.ConfigInput(mode="local", provider="local",
                feedback_learning_enabled=True, sinapse_enabled=True))
            questions = set()
            for i in range(1, 101):
                cid = routes.create_conversation()["conversation"]["id"]
                for position, (family, question, expected) in enumerate(cases(i), 1):
                    questions.add(question)
                    family_counts[family] += 1
                    model.reset_mock()
                    try:
                        result = routes.send_message(cid, routes.MessageInput(content=question))
                        self.assertEqual(result["user_message"], question)
                        self.assertIsNone(result["research_metadata"])
                        if expected:
                            self.assertEqual(result["source"], "sinapse")
                            model.assert_not_called()
                            for fragment in expected:
                                self.assertIn(fragment, result["assistant_message"])
                        else:
                            self.assertEqual(result["source"], "local")
                            model.assert_called_once()
                            prompt = model.call_args.args[0]
                            self.assertEqual(prompt[-1]["content"].splitlines()[0], question)
                            self.assertIn(prompt[-1]["content"].splitlines()[-1], ("/think", "/no_think"))
                            evidence = model.call_args.kwargs.get("local_evidence", "")
                            if family == "fora_escopo":
                                self.assertFalse(evidence)
                                self.assertNotIn("COUNT(", str(prompt))
                            else:
                                self.assertIn("sqlite-count", evidence)
                        with routes.connect() as db:
                            saved = db.execute("SELECT role,content FROM messages WHERE conversation_id=? ORDER BY id",
                                               (cid,)).fetchall()
                            self.assertEqual(len(saved), position * 2)
                            self.assertEqual(tuple(saved[-2]), ("user", question))
                            self.assertEqual(tuple(saved[-1]), ("assistant", result["assistant_message"]))
                    except Exception as exc:
                        # Continue a bateria para localizar todas as falhas.
                        failures.append((family, question, type(exc).__name__, str(exc)[:250]))
                if i % 10 == 0:
                    print(f"SINAPSE escala: {i*10}/1000; falhas={len(failures)}", flush=True)
            research.assert_not_called()
            self.assertEqual(sum(family_counts.values()), 1000)
            self.assertEqual(len(family_counts), 10)
            self.assertTrue(all(n == 100 for n in family_counts.values()))
            self.assertEqual(len(questions), 1000)
            with routes.connect() as db:
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        print("Falhas por família:", dict(Counter(f[0] for f in failures)), flush=True)
        self.assertFalse(failures, f"{len(failures)} falhas. Primeiras 15: {failures[:15]}")
