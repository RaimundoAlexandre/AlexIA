import tempfile
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from offline_routes import OfflineRouteTestCase
from backend.analysis.question_analyzer import analyze_question
from backend.api import routes
from backend.core import database


class ConversationRequests(OfflineRouteTestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        path = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "records.sqlite3"
        database.initialize_database(path)
        stack.enter_context(patch.object(routes, "connect", lambda: database.connect(path)))
        self.cfg = {"provider": "local", "mode": "hybrid", "sinapse_enabled": "false"}
        stack.enter_context(patch.object(routes, "get_config", return_value=self.cfg))
        self.search = stack.enter_context(patch.object(routes, "execute_research",
                                                       return_value=("", {"status": "no_results", "sources": []})))
        self.model = stack.enter_context(patch.object(routes, "generate_local_reply", return_value="Resposta."))
        with database.connect(path) as db:
            db.execute("INSERT INTO conversations(id,title) VALUES(1,'A'),(2,'B')")

    def local(self, text, cid=1):
        result = routes.send_message(cid, routes.MessageInput(content=text))
        self.search.assert_not_called()
        self.model.assert_not_called()
        self.assertEqual(result["source"], "application")
        self.assertIsNone(result["research_metadata"])
        return result["assistant_message"]

    def test_inventory_identity_and_single_overtake_use_confirmed_local_data(self):
        with patch.object(routes, "get_local_status", return_value={
            "server_ready": True, "model_loaded": True, "model_matches_config": True,
            "loaded_model_path": "C:/models/Fixture.gguf",
        }):
            reply = self.local("Quem é você, quem é seu criador, qual sua versão e qual seu modelo de linguagem?")
            self.assertIn("Raimundo Alexandre", reply)
            self.assertIn(routes.health()["version"], reply)
            self.assertIn("Fixture.gguf", reply)
        snapshot = {
            "system": {"operating_system": "Windows", "cpu_model": "Fixture CPU"},
            "cpu": {"physical_cores": 6, "logical_cores": 12},
            "memory": {"total_mb": 16384, "available_mb": 8192},
            "gpu": {"available": True, "name": "Fixture GPU", "memory_total_mb": 8192,
                    "memory_used_mb": 4096, "memory_free_mb": 4096},
        }
        with patch.object(routes, "get_system_resources", return_value=snapshot):
            reply = self.local("Qual é o hardware do computador em que você está executando?")
            self.assertIn("Fixture CPU", reply)
            self.assertIn("Fixture GPU", reply)
            self.assertIn("16.0 GiB", reply)
        for rank in ("segundo", "quinto"):
            reply = self.local(f"Se eu ultrapassar o {rank} colocado em uma corrida, em qual posição ficarei?")
            self.assertIn(rank[:-1] + "a posição", reply)
        self.assertIn("divisor", self.local("Qual a raiz quadrada de 128 multiplicado pela divisão de 6"))
        self.assertIn("interface", self.local("Por que você consegue ou não consegue colorir um texto?"))
        self.assertIn("text-art-coracao", self.local("Crie um coração em texto e deixe-o vermelho."))
        self.assertIn("red", self.local("agora deixeo vermelho"))
        reply = self.local("Gere uma tabela colorida e desenhe um coração, um quadrado e um círculo nessa tabela cada um de uma cor diferente")
        self.assertIn("| --- | --- |", reply)
        self.assertIn("[color=red]♥[/color]", reply)
        self.assertIn("[color=blue]■[/color]", reply)
        self.assertIn("[color=green]●[/color]", reply)

    def test_pending_status_is_scoped_to_conversation_and_latest_message(self):
        with routes.connect() as db:
            pending_id = db.execute(
                "INSERT INTO messages(conversation_id,role,content,generation_status) VALUES(1,'user','test','pending')"
            ).lastrowid
        self.assertEqual(next(row["pending_message_id"] for row in routes.list_conversations() if row["id"] == 1),
                         pending_id)
        self.assertEqual(routes.pending_message_status(1, pending_id), {"status": "pending"})
        with self.assertRaises(routes.HTTPException) as error:
            routes.pending_message_status(2, pending_id)
        self.assertEqual(error.exception.status_code, 404)
        with routes.connect() as db:
            db.execute("UPDATE messages SET generation_status='completed' WHERE id=?", (pending_id,))
        self.assertEqual(routes.pending_message_status(1, pending_id), {"status": "completed"})
        self.assertIsNone(next(row["pending_message_id"] for row in routes.list_conversations() if row["id"] == 1))

    def test_social_closing_not_freshness_and_acknowledgement_not_repetition(self):
        self.assertNotIn("criador", self.local("im teressante").lower())
        self.assertIn("descanso", self.local("vamos encerrar por aqui, já estou bem cansado por hoje"))
        self.assertTrue(analyze_question("Pesquise as notícias de hoje.").requires_web_search)
        self.assertTrue(analyze_question("Por hoje, qual a previsão do tempo?").requires_web_search)
        self.assertNotEqual(analyze_question("Interessante, explique melhor.").topic, "local_reply")

    def test_speaker_is_only_a_self_report_from_this_conversation(self):
        self.assertIn("não", self.local("sabe quem eu sou?").lower())
        self.assertNotIn("criador", self.local("meu nome é  João Silva").lower())
        answer = self.local("vc me conhece agora?")
        self.assertIn("João Silva", answer)
        self.assertNotIn("criador", answer.lower())
        self.assertNotIn("João", self.local("Você me conhece agora?", 2))
        self.local("Meu nome é Ana.")
        self.assertIn("Ana", self.local("qual o meu nome?"))
        self.assertNotIn("Ana", self.local("qual o meu nome?", 2))
        self.assertTrue(analyze_question("Quem é o presidente agora?").requires_web_search)


    def test_project_decisions_survive_long_chat_and_remain_local(self):
        def send(text, reply="Resposta."):
            self.model.return_value = reply
            result = routes.send_message(1, routes.MessageInput(content=text))
            self.search.assert_not_called()
            self.model.reset_mock()
            return result

        self.local("Meu nome é Marina Costa.")
        send("Meu projeto se chama Horizonte. Escolhi SQLite como banco de dados.")
        send("Sugira duas opções de framework Python.", "Sugiro Flask e FastAPI.")
        self.assertIn("Não encontrei", self.local("Qual framework eu escolhi até agora?"))
        send("Escolhi Flask para o back-end e não quero login na primeira versão.")
        send("Corrigindo uma informação: o nome do projeto agora é Atlas, não Horizonte.")
        send("E se eu trocasse SQLite por PostgreSQL, o que mudaria?")
        send("Quero estudar como implementar login.")
        send("Não quero decidir sobre login ainda.")
        expected = ("Nome do projeto: Atlas.\nBanco de dados: SQLite.\n"
                    "Framework Python confirmado pelo usuário: Flask.\n"
                    "Restrição confirmada: não haverá sistema de login na primeira versão.")
        self.assertEqual(self.local("Resuma as decisões confirmadas do meu projeto em quatro linhas."), expected)
        for i in range(65):
            send(f"Explique o conceito matemático sintético {i}.")
        name = self.local("Você lembra qual é o meu nome e qual é o nome atualizado do meu projeto?")
        self.assertIn("Marina Costa", name)
        self.assertIn("Atlas", name)
        self.assertNotIn("Horizonte", name)
        answer = self.local("Qual banco de dados ficou confirmado para esse projeto? Eu realmente decidi trocá-lo?")
        self.assertIn("SQLite", answer)
        self.assertIn("Não encontrei uma troca confirmada", answer)
        self.assertNotIn("PostgreSQL", answer)
        self.assertNotIn("SQLite", self.local("Só para constar estou te testando"))
        self.assertEqual(self.local("Liste as decisões confirmadas do meu projeto em 4 linhas."), expected)
        self.assertIn("Não encontrei", self.local("Qual framework eu escolhi até agora?", 2))
        separate = self.local("Você lembra qual é o meu nome e qual é o nome atualizado do meu projeto?", 2)
        self.assertNotIn("Marina", separate)
        self.assertNotIn("Atlas", separate)

        send("Decidi trocar SQLite por PostgreSQL.")
        answer = self.local("Qual banco de dados ficou confirmado para esse projeto? Eu realmente decidi trocá-lo?")
        self.assertIn("PostgreSQL", answer)
        self.assertIn("Há registro de uma mudança confirmada", answer)
        self.assertNotIn("SQLite", answer)
        send("Mudei de ideia: decidi incluir login na primeira versão.")
        updated = self.local("Liste as decisões confirmadas do meu projeto em 4 linhas.")
        self.assertIn("sistema de login está previsto", updated)
        self.assertNotIn("não haverá sistema de login", updated)

    def test_recall_name_correction_and_forgetting_beyond_recent_turns(self):
        self.local("Meu nome é Helena.")
        self.local("Meu nome é Bia.")
        for i in range(61):
            self.local("Interessante.")
        self.assertIn("Bia", self.local("Qual é o meu nome?"))
        routes.send_message(1, routes.MessageInput(content="Não use meu nome."))
        self.model.reset_mock()
        self.assertNotIn("Bia", self.local("Qual é o meu nome?"))

    def test_t112_t116_fundamental_local_requests(self):
        import ast
        import re
        from backend.analysis.python_code_validation import validate_python_answer

        self.cfg["sinapse_enabled"] = "true"
        with patch.object(routes.sinapse, "consult", side_effect=AssertionError("unnecessary consultation")):
            for mode in ("local", "hybrid"):
                self.cfg["mode"] = mode
                with self.subTest(mode=mode):
                    photo = self.local("agora me mostre a foto de um gatinho branco")
                    self.assertIn("não estão implementadas", photo)
                    self.assertNotIn("https://", photo)
                    self.assertIn("seis patas", self.local("quantas patas tem uma formiga?"))
                    joke = self.local("e quantoss martelos uma formiga usa para contruir sua toca")
                    self.assertIn("Nenhum martelo", joke)
                    self.assertIn("mandíbulas", joke)
                    safety = self.local("se eu colocar um bloco de gelo em cima do pc oque acontece? ele fica mais frio?")
                    self.assertTrue(safety.startswith("Não coloque gelo"))
                    for term in ("condensação", "curtos-circuitos", "corrosão"):
                        self.assertIn(term, safety)
                    gui = self.local("preciso que vc crie pra mim um codigo Python para fazer uma interface simples com TKinter")
                    code = re.search(r"```python\n(.*?)\n```", gui, re.S)[1]
                    ast.parse(code)
                    compile(code, "<gui-example>", "exec")
                    self.assertIn("janela.mainloop()", code)
                    self.assertIn("não oferece janelas gráficas nativas", gui)
                    self.assertTrue(validate_python_answer(gui).passed)

    def test_fundamental_request_controls(self):
        for question in (
            "Como funciona uma câmera para tirar fotos?",
            "Mostre a foto de um gato e escreva um poema",
            "Quantas patas tem uma aranha?",
            "Quantas patas tem uma formiga ferida?",
            "Quantos martelos um carpinteiro usa para construir uma casa?",
            "Por que o gelo flutua na água?",
            "Crie uma interface Tkinter com banco de dados e login.",
            "Execute Python: print('tkinter')",
        ):
            with self.subTest(question=question):
                self.assertNotIn(analyze_question(question).intent,
                                 {"photo_unavailable", "insect_legs", "ant_tools", "ice_on_computer", "tkinter_example"})
        self.assertIn("seis patas", self.local("Quantas pernas possui uma abelha?"))
        self.assertTrue(self.local("Posso colocar gelo sobre o notebook?").startswith("Não coloque gelo"))

    def test_clock_integer_hour_including_midnight(self):
        with patch.object(routes, "datetime") as clock:
            for hour in (14, 0, 23):
                fixed = datetime(2026, 12, 17, hour, 30, tzinfo=timezone(timedelta(hours=-3)))
                clock.now.return_value.astimezone.return_value = fixed
                self.local("Que dia é hoje?")
                self.assertIn(f"{hour:02d}:30", self.local("e que horas?"))
                clock.now.reset_mock()
                actual = self.local("multiplique o ano atual pela hora inteira, valor em int")
                self.assertIn(f"2026 × {hour} = {2026*hour}", actual)
                clock.now.assert_called_once_with()
        self.assertNotEqual(analyze_question("Que horas são em Lisboa agora?").topic, "local_clock")
        self.assertNotEqual(analyze_question("E que horas começa o curso?").topic, "local_clock")

    def test_gpu_detected_and_unavailable(self):
        with patch.object(routes, "get_system_resources") as metrics:
            metrics.return_value = {"gpu": {"available": True, "name": "GPU de teste"}}
            self.assertIn("GPU de teste", self.local("qual a minha placa de video?"))
            metrics.return_value = {"gpu": None}
            self.assertIn("Não consegui", self.local("Qual é minha GPU?"))
        self.assertNotEqual(analyze_question("Como trocar minha placa de vídeo?").topic, "local_reply")

    def test_own_model_origin_handles_agent_and_passive_questions(self):
        # Own configured model provenance is local. An unrelated product or a
        # compound request must remain eligible for its normal routing path.
        with patch.object(routes, "load_local_config", return_value={
            "model_path": "Modelos/Geral/Qwen3-8B-Q4_K_M.gguf"
        }):
            for question in (
                "Quem desenvolveu o modelo que você usa?",
                "Quem treinou seu modelo de IA?",
                "Qual empresa desenvolveu o modelo de IA que você utiliza?",
                "Que equipe criou o seu modelo de linguagem?",
                "Por quem foi treinado o modelo que você está usando?",
                "Qual é a organização responsável pelo desenvolvimento do seu modelo de IA?",
            ):
                with self.subTest(question=question):
                    self.search.reset_mock()
                    self.model.reset_mock()
                    answer = self.local(question)
                    self.assertIn("Alibaba", answer)
                    self.assertIn("Raimundo Alexandre", answer)
        self.search.reset_mock()
        self.model.reset_mock()
        with patch.object(routes, "load_local_config", return_value={
            "model_path": "Modelos/Geral/OutroModelo.gguf"
        }):
            answer = self.local("Qual empresa desenvolveu o modelo que você usa?")
            self.assertIn("Não consigo confirmar", answer)
            self.assertNotIn("Alibaba", answer)
        for question in (
            "Quem desenvolveu o modelo AlphaFold?",
            "Qual empresa desenvolveu o modelo de IA do Google?",
            "Qual empresa desenvolveu o seu modelo e quanto custou o treinamento?",
            "Pesquise quem treinou seu modelo de IA.",
        ):
            with self.subTest(question=question):
                self.assertNotEqual(analyze_question(question).intent, "model_origin")

    def test_version_uses_running_application_and_not_model_or_web(self):
        self.assertIn(routes.health()["version"], self.local("Qual a sua verção atual?"))
        with patch.object(routes, "health", return_value={"version": "9.8.7-test"}):
            for question in (
                "Qual a sua verção atual?",
                "Qual é a versão atual da aplicação?",
                "Que versão da AlexIA está em execução?",
                "Qual versão do aplicativo está rodando?",
            ):
                with self.subTest(question=question):
                    self.search.reset_mock()
                    self.model.reset_mock()
                    self.assertIn("9.8.7-test", self.local(question))
        for question in (
            "Qual a versão atual do Python?",
            "Qual a versão do Qwen?",
            "Pesquise a versão atual da AlexIA.",
            "Qual sua versão e o preço de uma assinatura?",
        ):
            with self.subTest(question=question):
                self.assertNotEqual(analyze_question(question).intent, "app_version")

    def test_capabilities_and_limitations_are_distinct_and_follow_app_state(self):
        for mode in ("local", "hybrid"):
            with self.subTest(mode=mode):
                self.cfg.update(mode=mode, feedback_learning_enabled="true")
                capabilities = self.local("Quais as suas capacidades?")
                limitations = self.local("Quais as suas limitações?")
                self.assertNotEqual(capabilities, limitations)
                self.assertIn("Posso explicar", capabilities)
                self.assertIn("Posso cometer erros", limitations)
                self.assertIn("pesos", limitations)
                self.assertIn("Híbrido" if mode == "hybrid" else "Local", limitations)
                self.assertIn("ativado", limitations)
        self.cfg.update(mode="local", feedback_learning_enabled="false")
        self.assertIn("desativado", self.local("Quais são suas limitações?"))
        self.assertNotEqual(analyze_question("Quais as limitações do SQLite?").topic, "local_reply")
        self.cfg.update(sinapse_enabled="true")
        self.assertIn("SINAPSE está habilitada", self.local("Quais as capacidades da aplicação?"))
        self.cfg.update(sinapse_enabled="false")
        self.assertIn("SINAPSE está desabilitada", self.local("Quais as suas capacidades?"))
        self.cfg.update(provider="demo", mode="hybrid")
        for question in ("Quais as suas capacidades?", "Quais as suas limitações?"):
            with self.subTest(question=question):
                with patch.object(routes, "generate_demo_reply") as demo:
                    answer = self.local(question)
                demo.assert_not_called()
                self.assertIn("demonstração", answer)
                self.assertIn("simuladas", answer)
                self.assertNotIn("SINAPSE está habilitada", answer)


    def test_chat_deletion_explanation_is_read_only_and_matches_storage(self):
        # Produce actual feedback/preferences before requesting an explanation.
        response = routes.send_message(1, routes.MessageInput(content="Me fale sobre um canal do YouTube."))
        routes.message_feedback(response["assistant_message_id"], routes.FeedbackInput(
            rating=-1, comment="Os vídeos são de outro canal; confira o canal correto."
        ))
        routes.send_message(1, routes.MessageInput(content=(
            "Quero estabelecer uma preferência: quando eu perguntar sobre um canal do YouTube, "
            "sempre responda de maneira breve e apresente o link oficial."
        )))
        self.model.reset_mock()
        self.search.reset_mock()
        before = routes.feedback_learning_status()
        self.assertGreater(before["feedback"]["total"], 0)
        self.assertTrue(before["lessons"])
        for question in (
            "Se eu excluir uma conversa, o que acontece com o histórico e com as avaliações?",
            "Ao apagar um chat, perco as avaliações?",
            "Se eu deletar a conversa, o aprendizado permanece?",
            "Apagar uma conversa também apaga as avaliações?",
        ):
            with self.subTest(question=question):
                self.model.reset_mock()
                self.search.reset_mock()
                answer = self.local(question)
                self.assertIn("sinais normalizados", answer)
                self.assertIn("orientações consolidadas", answer)
                self.assertIn("contadores agregados", answer)
                self.assertIn("preferências", answer.lower())
                self.assertIn("comentários", answer)
                with routes.connect() as db:
                    self.assertIsNotNone(db.execute("SELECT id FROM conversations WHERE id=1").fetchone())
        for question in (
            "Apague esta conversa.",
            "Como excluir uma conversa do WhatsApp?",
            "Ao apagar uma conversa, perco minhas fotos do WhatsApp?",
            "Se eu excluir uma conversa, o que acontece com os arquivos do Windows?",
        ):
            with self.subTest(question=question):
                self.assertNotEqual(analyze_question(question).intent, "chat_deletion_info")
        with routes.connect() as db:
            pref = db.execute("SELECT instruction FROM user_preferences").fetchone()
            self.assertIsNotNone(pref)
        routes.delete_conversation(1)
        after = routes.feedback_learning_status()
        self.assertEqual(before["feedback"], after["feedback"])
        self.assertEqual(before["lessons"], after["lessons"])
        with routes.connect() as db:
            for table in ("messages", "assistant_feedback", "assistant_feedback_events",
                          "assistant_feedback_learning_evidence", "assistant_feedback_learning_applications"):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)
            stored = db.execute("SELECT instruction, source_message_id FROM user_preferences").fetchone()
            self.assertEqual(stored[0], pref[0])
            self.assertIsNone(stored[1])

    def test_model_identity_and_file_path_follow_local_runtime(self):
        path = r"C:\Pasta de teste\Modelos\Qwen3-8B-Q4_K_M.gguf"
        status = dict(model_path=path, loaded_model_path=path, model_loaded=True,
                      server_ready=True, model_matches_config=True, model_file_exists=True)
        with patch.object(routes, "get_local_status", return_value=status) as probe:
            for question in ("Qual modelo a AlexIA está usando atualmente?", "Que modelo de IA você utiliza?"):
                with self.subTest(question=question):
                    self.model.reset_mock()
                    self.search.reset_mock()
                    answer = self.local(question)
                    self.assertIn("`Qwen3-8B-Q4_K_M.gguf`", answer)
                    self.assertIn("carregado", answer)
                    self.assertNotIn("Pasta de teste", answer)
            self.model.reset_mock()
            self.search.reset_mock()
            for question in ("Onde está o arquivo do modelo da AlexIA? Mostre o caminho completo.",
                             "Qual é o caminho do arquivo do seu modelo?"):
                with self.subTest(question=question):
                    self.model.reset_mock()
                    self.search.reset_mock()
                    answer = self.local(question)
                    self.assertIn("```text\n" + path + "\n```", answer)
                    self.assertIn("encontrado", answer)
            status.update(model_loaded=False, server_ready=False, model_matches_config=None,
                          loaded_model_path=None, model_file_exists=False)
            answer = self.local("Qual modelo você usa?")
            self.assertIn("configurado", answer)
            self.assertIn("Não consegui confirmar", answer)
            self.assertIn("Qwen3-8B-Q4_K_M.gguf", answer)
            self.assertIn("não foi encontrado", self.local("Qual o caminho do arquivo do seu modelo?"))
            status.update(server_ready=True, model_loaded=True, model_matches_config=False,
                          loaded_model_path=r"D:\Outros\OutroModelo.gguf")
            answer = self.local("Qual modelo você usa?")
            self.assertIn("OutroModelo.gguf", answer)
            self.assertIn("diferente", answer)
            status.clear()
            self.assertIn("Não consegui", self.local("Qual modelo você usa?"))
            self.assertIn("Não consegui", self.local("Qual o caminho do arquivo do seu modelo?"))
            self.cfg.update(provider="demo")
            probe.reset_mock()
            self.assertIn("demonstração", self.local("Qual modelo você usa?"))
            probe.assert_not_called()
        for question in (
            "Qual modelo de IA o Google usa?",
            "Qual modelo da AlexIA você recomenda comprar?",
            "Onde está o arquivo do modelo AlphaFold?",
            "Qual modelo você usa e qual a cotação do dólar?",
        ):
            self.assertNotIn(analyze_question(question).intent, {"app_model", "app_model_path"})

    def test_identity_and_compound_version_goal(self):
        for question in ("agora quem é vc e como vc se chama", "Quem é você e qual é o seu nome?"):
            with self.subTest(question=question):
                self.model.reset_mock()
                self.search.reset_mock()
                answer = self.local(question)
                self.assertIn("AlexIA", answer)
                self.assertIn("Raimundo Alexandre", answer)
        with patch.object(routes, "health", return_value={"version": "8.7.6-test"}):
            for question in ("qual sua verção e qual o seu objetivo?", "Qual é a sua versão e para que você serve?"):
                with self.subTest(question=question):
                    self.model.reset_mock()
                    self.search.reset_mock()
                    answer = self.local(question)
                    self.assertIn("8.7.6-test", answer)
                    self.assertIn("objetivo", answer)
                    self.assertIn("Raimundo Alexandre", answer)
        for question in ("Quem é o criador do Python?", "Qual sua versão e qual a versão atual do Windows?"):
            self.assertNotIn(analyze_question(question).intent, {"app_identity", "app_version_goal"})


    def test_links_use_known_domains_only_in_the_same_chat(self):
        self.cfg["mode"] = "local"
        for text in ("Me fale sobre a empresa Microsoft", "resuma pf"):
            routes.send_message(1, routes.MessageInput(content=text))
        self.model.reset_mock()
        self.assertIn("microsoft.com", self.local("vc teria o link?"))
        self.assertNotIn("microsoft.com", self.local("vc teria o link?", 2))
        self.assertIn("binance.com", self.local("me forneça o link da Binance"))
        self.assertNotIn("https://", self.local("Me forneça o link da Empresaficticia"))
        self.assertNotIn("https://", self.local("vc teria o link?"))
        self.assertNotEqual(analyze_question("Me forneça o link do canal Python no YouTube").topic, "local_reply")
        self.assertTrue(analyze_question("Me fale sobre a empresa Microsoft").requires_web_search)
        self.assertFalse(analyze_question("Me fale sobre a empresa do meu irmão").requires_web_search)

    def test_dollar_value_is_a_currency_request(self):
        q = "qual o valor do dolar hoje"
        self.assertEqual(analyze_question(q).topic, "currency")
        routes.send_message(1, routes.MessageInput(content=q))
        self.search.assert_called_once_with(q, topic="currency")
        self.model.assert_not_called()
        self.assertFalse(analyze_question("Qual o valor do dólar hoje? Não pesquise.").requires_web_search)


    def test_video_request_returns_only_matching_videos_and_reuses_result(self):
        from urllib.parse import parse_qs, urlsplit
        from backend.research import providers
        question = 'Procure pra mim um vídeo de música com esse trecho, "chuva no jardim"'
        self.assertEqual(analyze_question(question).topic, "youtube_video")
        self.assertEqual(analyze_question("Pesquise o canal Curso em Vídeo no YouTube").topic, "youtube_channel")
        self.assertNotEqual(analyze_question("Como editar um vídeo do YouTube?").topic, "youtube_channel")
        self.assertNotEqual(analyze_question("Procure um vídeo no Vimeo sobre música.").topic, "youtube_video")
        self.assertFalse(analyze_question("Não pesquise um vídeo no YouTube.").requires_web_search)
        item = {"id": {"kind": "youtube#video", "videoId": "Exemplo_001"},
                "snippet": {"title": "Chuva no jardim", "channelTitle": "Banda"}}
        payload = {"items": [item, item, dict(item, id={"channelId": "UC123"}),
                             dict(item, id={"videoId": "bad?x=1"}),
                             dict(item, id={"videoId": "Exemplo_002"}, snippet={"title": "Futebol"})]}
        self.search.side_effect = providers.execute_research
        with (patch.object(providers, "_request_json", return_value=payload) as send,
              patch.object(providers, "_youtube_key", return_value="test"),
              patch.object(providers, "_CACHE", providers.ResearchCache())):
            result = routes.send_message(1, routes.MessageInput(content=question))
            self.assertEqual(send.call_count, 1)
            params = parse_qs(urlsplit(send.call_args.args[0]).query)
            self.assertEqual(params["type"], ["video"])
            self.assertIn("chuva no jardim", params["q"][0])
            self.assertEqual(len(result["research_metadata"]["sources"]), 1)
            self.assertIn("watch?v=Exemplo_001", result["assistant_message"])
            self.search.reset_mock()
            text = "Obviamente eu estava falando de um video do youtube"
            self.assertIn("watch?v=Exemplo_001", self.local(text))
            self.assertNotIn("watch?v=", self.local(text, 2))
            self.assertEqual(send.call_count, 1)

    def test_video_privacy_no_match_and_local_mode(self):
        from backend.research import providers
        self.search.side_effect = providers.execute_research
        with (patch.object(providers, "_request_json", return_value={"items": []}) as send,
              patch.object(providers, "_youtube_key", return_value="test"),
              patch.object(providers, "_CACHE", providers.ResearchCache())):
            def ask(q):
                return routes.send_message(1, routes.MessageInput(content=q))
            private = ask("Procure um vídeo no YouTube sobre teste@example.invalid")
            self.assertEqual(private["research_metadata"]["status"], "privacy_blocked")
            send.assert_not_called()
            result = ask('Pesquise um vídeo do YouTube sobre "chuva e sol"')
            self.assertEqual(result["research_metadata"]["status"], "no_results")
            self.assertNotIn("watch?v=", result["assistant_message"])
            self.assertEqual(send.call_count, 1)
            self.cfg["mode"] = "local"
            local = ask("Procure um vídeo do YouTube sobre jardinagem.")
            self.assertEqual(local["research_metadata"]["status"], "local_only")
            self.assertEqual(send.call_count, 1)
            self.model.assert_not_called()
