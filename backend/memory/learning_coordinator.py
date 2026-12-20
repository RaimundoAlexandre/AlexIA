"""One public-learning cycle per turn. Transport and model calls are injected.

Plan and read with a short-lived database connection. Research and verify
without an open transaction. Commit only inside the final message transaction.
"""
from dataclasses import dataclass, replace
from typing import Callable

from backend.memory import knowledge_open_batch as batch, knowledge_universal as knowledge
from backend.research.providers import registered_page, _same_requested_page


@dataclass
class Cycle:
    work: batch.Batch
    multiple: bool
    metadata: dict

    @property
    def verified(self):
        return any(i.status == "verified" for i in self.work.items)

    @property
    def private(self):
        return not self.multiple and self.work.items[0].status == "private"

    def reply(self):
        if self.multiple:
            return self.work.render()
        item = self.work.items[0]
        if item.status == "local" and self.work.recheck:
            return "Não consigo revalidar externamente neste modo. O registro disponível informa:\n" + self.work.render()
        if item.status == "offline":
            if item.diagnostic == "unverified_local_record":
                return "O registro local precisa de nova verificação. Não consigo confirmá-lo sem pesquisa externa."
            if self.work.recheck or item.plan.kind == "statement":
                return ("Não encontrei evidências locais verificadas para confirmar essa informação. "
                        "A pesquisa externa não está permitida neste turno.")
            return None
        if item.status == "not_supported":
            if self.metadata.get("registered_page_check") and item.diagnostic == "no_sources":
                message = "Não consegui obter conteúdo verificável da página indicada."
                return message + (" Mantive o registro anterior." if item.cached else "")
            return ("Não consegui confirmar esse conhecimento com evidências suficientes. "
                    "Não vou registrar uma informação incerta como fato.")
        if item.status == "unavailable":
            return "Não consegui concluir a verificação agora. Nenhuma alteração foi confirmada."
        if item.status == "private":
            return None
        return self.work.render()

    def commit(self, db):
        """Return any replacement required after actual SQLite decisions."""
        if not self.multiple and len(self.work.items[0].facts) > 1:
            # A single profile can contain several distinct properties. Isolate
            # failures per property just as for independent questions.
            item = self.work.items[0]
            self.work.items = [replace(item, facts=(f,)) for f in item.facts]
        batch.persist(db, self.work)
        trace = dict(searches=self.work.searches, recheck=self.work.recheck,
                     items=[dict(slot=i.slot, status=i.status, decision=i.decision,
                                 reason=i.diagnostic, fresh=i.fresh and i.searched)
                            for i in self.work.items])
        self.metadata["learning_cycle"] = trace
        if self.multiple:
            updated = self.work.audit_metadata()
            if self.metadata.get("correction_of"):
                updated["correction_of"] = self.metadata["correction_of"]
            self.metadata = dict(updated, learning_cycle=trace)
            return self.work.render()
        decisions = [item.decision for item in self.work.items if item.decision]
        if decisions:
            self.metadata["learning_decision"] = ",".join(decisions)
        if any(d in {"contested", "storage_error", "older_observation"} for d in decisions):
            self.metadata["factual_evidence_status"] = "withheld"
            return self.work.render()
        return None


@dataclass
class LearningCoordinator:
    connect: Callable
    propose: Callable
    search: Callable
    private: Callable
    conversation_id: int

    def interpret(self, text, context=None):
        if context:
            grounding = (context + " " + text).strip()
            if not knowledge.eligible(grounding, private=self.private):
                return knowledge.Interpretation(())
            prompt = (knowledge.INTERPRET_PROMPT +
                      "\nEntrada contém contexto de mensagens do usuário e pedido atual. "
                      "Interprete exclusivamente o pedido atual, resolva referências com o contexto. "
                      "Se o sujeito for ambíguo, inclua scope com o nome literal da obra, local ou "
                      "entidade que o identifica; para nomes curtos, scope é obrigatório. Nunca invente nomes nem fatos. Retorne um objeto JSON.")
            output = self.propose(prompt, "Contexto: " + context + "\nPedido atual: " + text)
            plan = knowledge.parse_plan(output, grounding, private=self.private)
            if plan and not plan.scope and knowledge._contains(text, plan.subject):
                # A named follow-up could refer to a different work or place.
                # Ask for clarification if the planner didn't identify its scope.
                return knowledge.Interpretation(())
            return knowledge.Interpretation((plan,)) if plan else knowledge.Interpretation(())
        recovered = batch.recover_clauses(knowledge.Interpretation(()), text, private=self.private)
        if recovered.plans:
            return recovered
        with self.connect() as db:
            prompt = knowledge.interpretation_prompt(db, text, private=self.private)
        return knowledge.parse_interpretation(self.propose(prompt, text), text, private=self.private)

    def run(self, text, *, allow_web, interpretation=None, pinned=None, page=None,
            recheck=False, explicit=False, correction_of=None, supplied=None, context=None):
        if not knowledge.eligible(text, private=self.private):
            return None
        if pinned:
            interpretation = knowledge.Interpretation((pinned,))
        elif not interpretation:
            interpretation = self.interpret(text, context)
        plans = interpretation.plans
        if not interpretation.multiple and (len(plans) != 1 or not plans[0]):
            return None
        if not plans and not interpretation.has_more:
            return None
        pages = tuple(page) if isinstance(page, (tuple, list)) else (page,) if page else ()
        if pages or supplied is not None:
            # Never fan out the evidence of a single page across other subjects.
            if interpretation.multiple or not allow_web:
                return None
            scope = " ".join(filter(None, (plans[0].subject, plans[0].scope)))
            pages = tuple(p for p in pages if registered_page(p, scope))[:batch.MAX_SEARCHES]
            if page and not pages:
                return None
        recheck = bool(recheck or page or correction_of)
        with self.connect() as db:
            work = batch.prepare(db, self.conversation_id, interpretation, allow_web=allow_web,
                                 explicit_search=explicit,
                                 recheck=recheck, private=self.private)
        cycle = Cycle(work, interpretation.multiple, {})
        if any(i.status == "pending" for i in work.items):
            def fetch(query, **options):
                if pages:
                    results, used = [], []
                    for requested in pages:
                        _, meta = self.search(query, **dict(options, requested_page=requested))
                        if not isinstance(meta, dict):
                            continue
                        results.append(meta)
                        used.extend(s for s in meta.get("sources") or []
                                    if isinstance(s, dict) and _same_requested_page(s.get("url"), requested))
                        if meta.get("status") in batch._STOP_STATUSES:
                            break
                    if len(pages) == 1:
                        meta = dict(results[0]) if results else {"status": "error"}
                        meta["sources"] = used
                    else:
                        meta = dict(next((m for m in results if m.get("sources")), results[0] if results else {}))
                        # Reassign citation IDs only after merging exact, scoped pages.
                        sources = [dict(s, citation_id=f"S{i:02d}", citation_number=i,
                                        shown_to_model=True) for i, s in enumerate(used, 1)]
                        meta.update(sources=sources, model_source_ids=[s["citation_id"] for s in sources],
                                    status="ok" if sources else meta.get("status", "no_results"),
                                    cache_status="api" if all(r.get("cache_status") == "api" for r in results) else "cache")
                        work.searches += max(0, len(results) - 1)
                    meta["registered_page_check"] = True
                    meta["checked_pages"] = len(results)
                elif supplied is None:
                    _, meta = self.search(query, **options)
                else:
                    meta = supplied
                meta = dict(meta) if isinstance(meta, dict) else {"status": "error"}
                if not cycle.multiple:
                    cycle.metadata = meta
                return "", meta

            batch.research(work, fetch, private=self.private, single=not cycle.multiple)
            if supplied is not None:
                work.searches = 0
            if any(i.status == "pending" for i in work.items):
                self.verify(cycle)
        if cycle.multiple:
            cycle.metadata = work.audit_metadata()
        else:
            item = work.items[0]
            if item.plan:
                cycle.metadata["universal_plan"] = item.plan.audit()
                if item.plan.scope:
                    cycle.metadata["learning_context"] = item.plan.subject + " " + item.plan.scope
            if item.status == "local":
                cycle.metadata.update(status="local_review" if recheck else "local_retrieved",
                                      sources=[], learning_decision="local_retrieved")
            elif item.status == "offline":
                cycle.metadata.update(status="offline", sources=[], learning_decision="offline",
                                      learning_reason=item.diagnostic or "offline")
            elif item.searched:
                cycle.metadata.setdefault("status", "error")
                cycle.metadata.setdefault("sources", [])
                if cycle.verified and cycle.metadata.get("status") == "insufficient_sources":
                    cycle.metadata["status"] = "ok"
                cycle.metadata.update(factual_evidence_status="corroborated" if cycle.verified else "withheld",
                                      learning_decision="pending" if cycle.verified else "not_supported",
                                      learning_reason=item.diagnostic or item.status,
                                      eligible_sources=item.eligible_sources)
        if correction_of:
            cycle.metadata["correction_of"] = correction_of
        return cycle

    def verify(self, cycle):
        work = cycle.work
        if cycle.multiple:
            packet = batch.verification_input(work)
            output = self.propose(batch.VERIFY_PROMPT, packet) if packet else None
            batch.verify(work, output, private=self.private)
            return
        item = work.items[0]
        output = self.propose(knowledge.VERIFY_PROMPT, knowledge.verification_input(item.plan, item.evidence))
        item.facts = knowledge.verified_facts(item.plan, output, item.evidence, private=self.private)
        item.status = "verified" if item.facts else "not_supported"
        if not item.facts:
            if not output:
                item.diagnostic = "model_unavailable"
                return
            try:
                rows = knowledge._structured_json(output)
            except (TypeError, ValueError, RecursionError):
                rows = None
            item.diagnostic = ("invalid_model_output" if not isinstance(rows, list)
                               else "invalid_proof" if rows else "no_claim")
