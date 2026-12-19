"""Synthetic SQLite, knowledge packs, route integrations and bounded workloads."""
import json
import shutil
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from datetime import date, timedelta
from pathlib import Path
from time import perf_counter_ns
from types import SimpleNamespace
from unittest.mock import patch

from backend.analysis.question_analyzer import analyze_question
from backend.api import routes
from backend.core import database
from backend.core.message_persistence import insert_completed_reply
from backend.memory import conversation_memory as memory
from backend.memory import knowledge_publication as publication
from backend.memory import sinapse, user_preferences
from backend.memory.knowledge_governance import approved_rows
from backend.research.cache import ResearchCache
from scripts.acceptance.checks import Mismatch, require
from scripts.acceptance.sinapse_cases import FIXTURE_DAY

DAY = date.fromisoformat(FIXTURE_DAY)


def integrity(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "integrity")
        require(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign_key")


@contextmanager
def isolated():
    with tempfile.TemporaryDirectory(prefix="alexia-accept-") as tmp:
        root = Path(tmp)
        packs = root / "packs"
        packs.mkdir()
        for area in sinapse.ROUTES:
            filename = area + ".json"
            shutil.copyfile(sinapse.PACKS / filename, packs / filename)
        with (patch.object(sinapse, "INDEXES", root / "indexes"),
              patch.object(sinapse, "PACKS", packs),
              patch.object(sinapse, "REVISION_STORE", root / "knowledge"),
              patch.object(sinapse, "date", wraps=date) as clock,
              patch.object(database, "DB_PATH", root / "app.sqlite3"),
              patch.object(database, "ensure_directories", lambda: None)):
            clock.today.return_value = DAY
            sinapse._prepare.cache_clear()
            try:
                database.initialize_database(database.DB_PATH)
                yield Environment(root)
                for path in root.rglob("*.sqlite3"):
                    integrity(path)
            finally:
                sinapse._prepare.cache_clear()


def _user(db, cid, text):
    return db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(?,'user',?)",
                      (cid, text)).lastrowid


def _project(db, x):
    first = f"Meu projeto se chama {x['first']}."
    last = f"O nome do meu projeto agora é {x['last']}, não {x['first']}."
    other = f"Meu projeto se chama {x['other']}."
    old = _user(db, 1, first)
    new = _user(db, 1, last)
    foreign = _user(db, 2, other)
    for cid, source, text in ((1, old, first), (2, foreign, other)):
        memory.persist_memory_from_history(db, cid, [], source, text)
    if x["mode"] in ("correct", "stale"):
        projection = memory.build_memory_context(db, 1, [], last)
        require(f"Nome do projeto: {x['last']}." in projection, "stale_projection")
        memory.persist_memory_from_history(db, 1, [], new, last)
        if x["mode"] == "stale":
            memory.persist_memory_from_history(db, 1, [], old, first)
        wanted = x["last"]
    elif x["mode"] == "foreign":
        memory.persist_memory_from_history(db, 1, [], foreign, other)
        wanted = x["first"]
    else:
        db.execute("DELETE FROM conversations WHERE id=1")
        wanted = None
        require(not db.execute("SELECT 1 FROM conversation_memory_events WHERE conversation_id=1").fetchall(),
                "orphan_event")
    a, b = [memory.build_memory_context(db, cid, [], "Qual o nome do projeto?") for cid in (1, 2)]
    require(x["other"] in b and x["first"] not in b and x["last"] not in b and x["other"] not in a,
            "scope_leak")
    require(f"Nome do projeto: {wanted}." in a if wanted else not a, "project_state")


def _preference(db, x):
    text = "Quero estabelecer uma preferência: " + x["instruction"]
    source = _user(db, 1, text)
    require(not user_preferences.persist_explicit_user_preference(db, source, x["instruction"]),
            "implicit_preference")
    require(user_preferences.persist_explicit_user_preference(db, source, text), "preference_not_saved")
    db.execute("DELETE FROM conversations WHERE id=1")
    stored = user_preferences.get_active_user_preferences(db)
    require(len(stored) == 1 and stored[0]["source_message_id"] is None, "preference_deleted")
    for scope in (x["scope"], None):
        context = user_preferences.build_user_preferences_context(db, SimpleNamespace(preference_scope=scope))
        require((x["instruction"] in context) == bool(scope), "preference_scope")


def _pack(value, count=1):
    return {"version": 1, "reviewed": FIXTURE_DAY, "expires": "2027-12-17",
            "records": [{"id": f"ref-{i}", "state": "approved", "keys": ["alpha", "beta"],
                         "note": "Exemplo sintético.", "source": "https://docs.python.org/3/",
                         "claim": f"test.claim{i}", "value": value} for i in range(count)]}


def _publish(folder, x):
    candidate, store = folder / "candidate", folder / "store"
    candidate.mkdir()
    areas = ("a", "b")
    mode = x["mode"]

    def write(area, value):
        (candidate / f"{area}.json").write_text(json.dumps(_pack(value, x["notes"])), encoding="utf-8")

    for name in areas:
        write(name, "original")
    initial = publication.publish_collection(store, candidate, areas, expected=None)
    write("a", x["value"])
    if mode != "conflict":
        write("b", x["value"])
    if mode == "rollback":
        second = publication.publish_collection(store, candidate, areas, expected=initial)
        require(initial != second and publication.inspect_active(store, areas) == second, "no_update")
        publication.activate_revision(store, initial, areas, expected=second)
    elif mode == "interrupted":
        with patch.object(publication, "_activate", side_effect=OSError("test")) as activate:
            try:
                publication.publish_collection(store, candidate, areas, expected=initial)
            except OSError:
                require(activate.call_count == 1, "wrong_interruption")
            else:
                raise Mismatch("activation_was_not_interrupted")
    else:
        try:
            publication.publish_collection(store, candidate, areas, expected=initial if mode == "conflict" else None)
        except publication.PublicationError:
            pass
        else:
            raise Mismatch("invalid_publication")
    require(publication.inspect_active(store, areas) == initial, "active_revision_changed")
    snapshot = publication.read_active_snapshot(store, areas)
    require(all(json.loads(snapshot[name]) == _pack("original", x["notes"]) for name in areas), "mixed_snapshot")


def _restart(path, mode, length):
    database.initialize_database(path)
    with database.connect(path) as db:
        db.execute("INSERT INTO conversations(id,title) VALUES(1,'test')")
        status = "pending" if mode == "rollback" else mode
        mid = db.execute("INSERT INTO messages(conversation_id,role,content,generation_status) "
                         "VALUES(1,'user',?,?)", ("x"*length, status)).lastrowid
        if mode == "rollback":
            db.commit()
            db.execute("BEGIN")
            require(insert_completed_reply(db, 1, mid, "partial") is not None, "reply_not_staged")
            db.rollback()
    database.initialize_database(path)
    with database.connect(path) as db:
        rows = db.execute("SELECT content,generation_status FROM messages").fetchall()
        require([tuple(row) for row in rows] == [("x"*length, "completed" if mode == "completed" else "failed")],
                "restart_state")
    integrity(path)


class Environment:
    def __init__(self, root):
        self.root = root
        self.path = root / "app.sqlite3"
        self.metrics = {}

    def memory(self, scenario, x):
        if scenario == "decision":
            items = memory.extract_user_memory_candidates(x["text"])
            actual = any(i.memory_key == "technology.database" and i.status == "confirmed" for i in items)
            require(actual == x["expected"], "hypothesis_as_decision")
            return
        with database.connect(self.path) as db:
            db.execute("INSERT INTO conversations(id,title) VALUES(1,'first'),(2,'second')")
            {"project": _project, "preference": _preference}[scenario](db, x)
            require(not db.execute("PRAGMA foreign_key_check").fetchall(), "memory_foreign_key")
            db.rollback()

    def governance(self, scenario, x):
        if scenario == "states":
            pack = _pack("ok", 4)
            for row, state in zip(pack["records"], x["states"]):
                row["state"] = state
            rows = approved_rows(json.dumps(pack).encode())
            require([r[0] for r in rows] == [f"ref-{i}" for i in x["expected"]], "state_leak")
        elif scenario == "malformed":
            pack = _pack("ok", 2)
            pack["records"][1][x["field"]] = x["value"]
            try:
                approved_rows(json.dumps(pack).encode())
            except ValueError:
                return
            raise Mismatch("invalid_pack_accepted")
        elif scenario == "validity":
            refs = sinapse.retrieve(x["question"], today=DAY + timedelta(days=x["delta"]))
            require([ref.key for ref in refs] == x["expected"], "validity_window")
        else:
            with tempfile.TemporaryDirectory(dir=self.root) as directory:
                if scenario == "publish":
                    _publish(Path(directory), x)
                elif scenario == "restart":
                    _restart(Path(directory) / "restart.sqlite3", **x)
                else:
                    raise ValueError(scenario)

    def integration(self, scenario, x):
        with database.connect(self.path) as db:
            cid = db.execute("INSERT INTO conversations(title) VALUES('synthetic')").lastrowid
        cfg = {"provider": "local", "mode": "local", "sinapse_enabled": str(scenario != "disabled").lower()}
        request = SimpleNamespace(headers={"x-alexia-session": "test"})
        with (patch.object(routes, "get_config", return_value=cfg),
              patch.object(routes.tab_sessions, "is_active_token", return_value=True),
              patch.object(routes, "generate_local_reply", return_value="Resposta sintética.") as model,
              patch.object(routes.python_executor, "status", return_value={"available": False}),
              patch.object(routes.python_executor, "execute", side_effect=Mismatch("worker_called")),
              patch.object(routes, "execute_research", side_effect=Mismatch("web_called"))):
            if scenario == "provider_error":
                model.side_effect = routes.LocalModelError("synthetic")
            try:
                result = routes.send_message(cid, routes.MessageInput(content=x["question"]), request)
            except routes.HTTPException as exc:
                require(scenario == "provider_error" and exc.status_code == 503, "unexpected_http")
                result = None
            require(model.call_count == int(scenario in ("evidence", "disabled", "provider_error")), "model_calls")
            with database.connect(self.path) as db:
                rows = db.execute("SELECT role,content,generation_status FROM messages WHERE conversation_id=? "
                                  "ORDER BY id", (cid,)).fetchall()
                db.execute("DELETE FROM conversations WHERE id=?", (cid,))
            if scenario == "provider_error":
                require(result is None and [tuple(r) for r in rows] == [("user", x["question"], "failed")],
                        "error_persistence")
                return
            answer = result["assistant_message"]
            require([tuple(r) for r in rows] == [("user", x["question"], "completed"),
                                                 ("assistant", answer, "completed")], "pair_persistence")
            if scenario == "direct":
                require(result["source"] == "sinapse" and x["expected"] in answer
                        and "SINAPSE" not in answer
                        and ("[hardware](https://" in answer) == ("GiB" in x["question"]), "direct_reply")
            elif scenario in ("disabled", "evidence"):
                evidence = model.call_args.kwargs.get("local_evidence", "")
                require(result["source"] == "local" and answer == "Resposta sintética.", "model_reply")
                require((x["expected"] in evidence and "https://" in evidence and len(evidence) <= 750)
                        if scenario == "evidence" else not evidence, "evidence_delivery")
            elif scenario == "local_only":
                meta = result["research_metadata"]
                require(meta and meta["status"] == "local_only" and not meta["sources"], "local_policy")
            elif scenario == "python_off":
                require("Não executei o código" in answer, "execution_claim")
            else:
                raise ValueError(scenario)


    def performance(self, scenario, x):
        """Measure only the operation under study, separate from setup and checks."""
        if scenario in ("cold", "warm"):
            question = x["question"]
            if scenario == "cold":
                sinapse._prepare.cache_clear()
                (sinapse.INDEXES / "matematica.sqlite3").unlink(missing_ok=True)
            else:
                sinapse.consult(question, analyze_question(question))
            start = perf_counter_ns()
            answer = sinapse.consult(question, analyze_question(question)).verified_answer
            self._sample(start)
            require(answer and x["expected"] in answer, "wrong_median")
        elif scenario == "bounded_cache":
            cache = ResearchCache(limit=x["limit"], ttl=900)
            start = perf_counter_ns()
            for i in range(x["writes"]):
                cache.put(str(i), SimpleNamespace(sources=({"index": i},)))
            self._sample(start)
            require(len(cache) == x["limit"] and cache.get("0") is None and
                    cache.get(str(i)).sources[0]["index"] == i, "unbounded_cache")
        elif scenario in ("lookup", "recovery"):
            with tempfile.TemporaryDirectory(dir=self.root) as directory:
                path = Path(directory) / "load.sqlite3"
                database.initialize_database(path)
                with database.connect(path) as db:
                    db.execute("INSERT INTO conversations(id,title) VALUES(1,'load')")
                    db.executemany("INSERT INTO messages(conversation_id,role,content,generation_status) "
                                   "VALUES(1,'user',?,?)",
                                   ((f"item-{i}!", "pending" if i <= x.get("pending", 0) else "completed")
                                    for i in range(1, x["rows"]+1)))
                self.metrics["database_bytes"] = path.stat().st_size
                if scenario == "lookup":
                    query = f"Recupere literalmente a mensagem #{x['offset']}."
                    with database.connect(path) as db:
                        start = perf_counter_ns()
                        value = routes.build_literal_message_reply(db, 1, query)
                        self._sample(start)
                    require(value and f"item-{x['offset']}!" in value, "lookup_error")
                else:
                    start = perf_counter_ns()
                    database.initialize_database(path)
                    self._sample(start)
                    with database.connect(path) as db:
                        counts = dict(db.execute("SELECT generation_status,COUNT(*) FROM messages "
                                                 "GROUP BY generation_status"))
                    require(counts == {"failed": x["pending"], "completed": x["rows"]-x["pending"]},
                            "recovery_error")
                integrity(path)
        else:
            raise ValueError(scenario)

    def _sample(self, start):
        self.metrics["operation_ms"] = (perf_counter_ns()-start)/1e6
