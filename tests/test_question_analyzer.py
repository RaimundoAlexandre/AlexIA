import unittest

from backend.analysis.question_analyzer import (
    analyze_question,
    build_question_analysis_context,
    select_relevant_history,
)


class QuestionAnalyzerTests(unittest.TestCase):
    def test_clock_does_not_capture_remote_event_or_compound_requests(self):
        for question in (
            "Que dia é hoje em Tóquio?",
            "Que horas são em Lisboa agora?",
            "Que dia é hoje e qual a previsão do tempo?",
            "Qual é a data de lançamento do jogo?",
            "Como obter a data de hoje em Python?",
        ):
            with self.subTest(question=question):
                self.assertNotEqual(analyze_question(question).topic, "local_clock")
        history = [
            {"role": "user", "content": "Que dia é amanhã?"},
            {"role": "assistant", "content": "Amanhã é 18 de dezembro de 2026."},
            {"role": "user", "content": "Fale sobre o evento da escola."},
            {"role": "assistant", "content": "Será uma feira."},
        ]
        self.assertNotEqual(analyze_question("E a data?", history=history).topic, "local_clock")
        self.assertNotEqual(analyze_question("Qual a data?", history=history).topic, "local_clock")

    def test_isolated_greeting_does_not_recover_previous_question(self):
        history = [
            {"role": "user", "content": "Por que o espelho do banheiro embaça?"},
            {"role": "assistant", "content": "O vapor condensa no vidro."},
        ]
        for question in ("bom dia", "Boa tarde!", "Olá, AlexIA!", "Oi, bom dia!", "boa noite", "OI"):
            with self.subTest(question=question):
                analysis = analyze_question(question, history)
                self.assertEqual(analysis.intent, "greeting")
                self.assertEqual(analysis.topic, "social")
                self.assertEqual(analysis.reasoning_mode, "fast")
                self.assertFalse(analysis.requires_web_search)
                self.assertFalse(analysis.requires_conversation_context)
                self.assertEqual(select_relevant_history(
                    history, analysis, current_question=question), [])
        for question in (
            "Bom dia! Por que o espelho embaça?",
            "Olá, como usar range em Python?",
            "Oi, pode explicar melhor?",
            "O que significa bom dia?",
        ):
            with self.subTest(question=question):
                self.assertNotEqual(analyze_question(question, history).intent, "greeting")

    def test_ordinary_questions_focus_on_consequence_cause_or_meaning(self):
        cases = (
            ("Se eu apagar um atalho da área de trabalho, o arquivo original também será apagado?",
             "consequência"),
            ("Por que o espelho do banheiro embaça quando tomamos um banho quente?", "causa"),
            ("Por que o gelo flutua na água?", "causa"),
            ("O que é uma metáfora?", "significado"),
            ("Como funciona um termômetro?", "funciona"),
            ("Se eu arquivar um e-mail, ele será excluído?", "consequência"),
        )
        for question, intent in cases:
            with self.subTest(question=question):
                result = analyze_question(question)
                guidance = " ".join(result.guidance)
                self.assertIn(intent, guidance)
                self.assertNotIn("duas ou três frases", guidance)
                self.assertIn("Preserve os detalhes úteis", guidance)
                self.assertIn("sem repetir", guidance)
                self.assertEqual(result.reasoning_mode, "fast")
                self.assertFalse(result.requires_web_search)

    def test_explanation_guidance_does_not_force_familiar_analogies(self):
        for question, required in (
            ("Por que o sal se dissolve na água?", "processo real"),
            ("Como funciona uma bússola?", "mecanismo real"),
            ("O que é uma liga metálica?", "sem perder a precisão"),
        ):
            with self.subTest(question=question):
                result = analyze_question(question)
                guidance = " ".join(result.guidance)
                self.assertTrue(result.standalone_explanation)
                self.assertIn(required, guidance)
                self.assertNotIn("situação familiar", guidance)
                self.assertNotIn("comparação cotidiana", guidance)
        history = [
            {"role": "user", "content": "Como funciona uma bússola?"},
            {"role": "assistant", "content": "Explicação anterior."},
        ]
        followup = analyze_question("E se eu estiver perto de um ímã?", history)
        self.assertTrue(followup.requires_conversation_context)
        self.assertIn("Não repita automaticamente", " ".join(followup.guidance))

    def test_short_guidance_yields_to_requested_depth_and_format(self):
        for question in (
            "Por que o espelho embaça? Explique com detalhes.",
            "Por que o espelho embaça e como evitar isso?",
            "Por que o espelho embaça? Como limpar o vidro?",
            "Por que isso acontece? Dê três exemplos.",
            "Por que o gelo flutua? Responda em uma frase.",
            "Se eu apagar um arquivo, consigo recuperar? Explique passo a passo.",
            "O que é um sistema operacional? Use uma tabela.",
            "O que é uma metáfora? Sem analogias.",
            "Pesquise por que o céu é azul.",
            "O que é uma metáfora? Transcreva a mensagem #4.",
            "Como funciona a fotossíntese em detalhes?",
            "Explique detalhadamente o que é um ecossistema.",
            "Como calcular uma média em Python?",
            "Por que o céu é azul e por que o pôr do sol é vermelho?",
        ):
            with self.subTest(question=question):
                result = analyze_question(question)
                self.assertFalse(result.standalone_explanation)
                self.assertNotIn("Preserve os detalhes úteis", " ".join(result.guidance))

    def test_general_topic_does_not_imply_identical_subjects(self):
        history = [{"role": "user", "content": "Por que o gelo flutua?"},
                   {"role": "assistant", "content": "O gelo é menos denso que a água."}]
        for question, expected in (
            ("Como funciona um termômetro?", []),
            ("Por que o gelo derrete?", history[:1]),
            ("Por que isso acontece?", history),
        ):
            with self.subTest(question=question):
                analysis = analyze_question(question, history)
                self.assertEqual(
                    select_relevant_history(history, analysis, current_question=question), expected
                )

    def test_explicit_comparison_is_not_a_reference_to_previous_topic(self):
        history = [{"role": "user", "content": "Meu projeto usa PostgreSQL."},
                   {"role": "assistant", "content": "Entendido."}]
        for question in (
            "Por que o metal parece mais frio que a madeira na mesma temperatura?",
            "Por que um objeto de ferro é mais pesado que um de alumínio com o mesmo volume?",
            "Por que a bicicleta é menos veloz que a moto em uma mesma pista?",
        ):
            with self.subTest(question=question):
                analysis = analyze_question(question, history)
                self.assertFalse(analysis.requires_conversation_context)
                self.assertTrue(analysis.standalone_explanation)
                self.assertEqual(select_relevant_history(
                    history, analysis, current_question=question), [])
        for question in ("Por que isso é mais rápido que o outro no mesmo teste?",
                         "Por que o desempenho mudou na mesma configuração?",
                         "Por que é mais frio que a madeira na mesma temperatura?",
                         "Por que o metal parece mais frio que o outro na mesma temperatura?",
                         "E se usar o mesmo banco?"):
            with self.subTest(question=question):
                self.assertTrue(analyze_question(question, history).requires_conversation_context)

    def test_follow_up_skips_unrelated_explanation_unless_both_are_requested(self):
        history = [
            {"role": "user", "content": "Por que o gelo flutua?"},
            {"role": "assistant", "content": "O gelo é menos denso que a água."},
            {"role": "user", "content": "Como funciona uma garrafa térmica?"},
            {"role": "assistant", "content": "Ela reduz as trocas de calor."},
        ]
        for question, expected in (
            ("E se eu colocar água gelada nela?", history[2:]),
            ("Por que isso acontece?", history[2:]),
            ("E se eu quiser comparar os dois fenômenos?", history),
            ("Considerando as duas respostas, explique a relação entre elas.", history),
        ):
            with self.subTest(question=question):
                analysis = analyze_question(question, history)
                self.assertTrue(analysis.requires_conversation_context)
                self.assertEqual(
                    select_relevant_history(history, analysis, current_question=question), expected
                )

    def test_generic_followup_prefers_latest_turn_even_across_topics(self):
        history = [
            {"role": "user", "content": "Por que o gelo flutua?"},
            {"role": "assistant", "content": "O gelo é menos denso."},
            {"role": "user", "content": "Como funciona uma função em Python?"},
            {"role": "assistant", "content": "Uma função agrupa instruções."},
        ]
        for question in ("Pode explicar melhor?", "Como assim?", "E se eu quiser passar um valor?", "O que significa isso?"):
            with self.subTest(question=question):
                result = analyze_question(question, history)
                self.assertTrue(result.requires_conversation_context)
                self.assertEqual(select_relevant_history(
                    history, result, current_question=question), history[2:])

    def test_chained_followup_preserves_anchor_within_turn_limit(self):
        history = [
            {"role": "user", "content": "Por que o gelo flutua?"},
            {"role": "assistant", "content": "Explicação sobre gelo."},
            {"role": "user", "content": "Como funciona uma função em Python?"},
            {"role": "assistant", "content": "Uma função agrupa instruções."},
            {"role": "user", "content": "Pode explicar melhor?"},
            {"role": "assistant", "content": "Ela pode receber argumentos."},
        ]
        question = "Como assim?"
        result = analyze_question(question, history)
        self.assertEqual(select_relevant_history(
            history, result, current_question=question), history[2:])
        self.assertEqual(select_relevant_history(
            history, result, max_turns=1, current_question=question), history[-2:])

    def test_windows_question_has_no_unrelated_usb_advice(self):
        question = "Se eu apagar um atalho no Windows, perco o arquivo?"
        guidance = " ".join(analyze_question(question).guidance)
        self.assertIn("consequência", guidance)
        self.assertNotIn("conector", guidance)
        usb = analyze_question("USB-C é sempre mais rápido que USB-A?")
        self.assertIn("conector", " ".join(usb.guidance))

    def test_continuity_requires_word_boundaries(self):
        history = [{"role": "user", "content": "Explique as marés."}]
        self.assertFalse(analyze_question(
            "O arquivo some se eu apagar o atalho?", history).requires_conversation_context)
        self.assertTrue(analyze_question(
            "E se a Lua estivesse mais longe?", history).requires_conversation_context)

    def test_embedded_agora_is_not_a_request_for_live_information(self):
        analysis = analyze_question("Como aplicar o teorema de Pitágoras?")
        self.assertFalse(analysis.requires_current_information)
        self.assertFalse(analysis.requires_web_search)
        self.assertTrue(analyze_question("Qual é o preço agora?").requires_current_information)

    def test_recognizes_youtube_channel_question_without_explicit_youtube_word(self):
        result = analyze_question("Você conhece o canal Curso em Vídeo?")

        self.assertEqual(result.intent, "knowledge_question")
        self.assertEqual(result.topic, "youtube_channel")
        self.assertEqual(result.preference_scope, "youtube_channel")
        self.assertTrue(any("link oficial" in item for item in result.guidance))

    def test_recognizes_plural_youtube_channels(self):
        result = analyze_question("Quais canais do YouTube ensinam Python?")

        self.assertEqual(result.topic, "youtube_channel")
        self.assertEqual(result.preference_scope, "youtube_channel")


    def test_recognizes_logic_problem_and_adds_consistency_guidance(self):
        result = analyze_question(
            "João tem três caixas e todas as etiquetas estão erradas. Como resolver?"
        )

        self.assertEqual(result.intent, "reasoning_problem")
        self.assertEqual(result.topic, "logic")
        self.assertTrue(any("todas as condições" in item for item in result.guidance))

    def test_logic_guidance_respects_changed_or_incomplete_premises(self):
        for question in (
            "Problema de lógica: Ana chegou antes de Bia. Quem chegou em terceiro lugar?",
            "Deduza quem chegou primeiro: Ana antes de Bia e Carlos antes de Bia.",
            "Há uma moeda falsa. Como identificá-la usando uma balança de dois pratos?",
            "Problema de lógica: três caixas podem conter objetos iguais. Deduza o que é possível.",
        ):
            with self.subTest(question=question):
                result = analyze_question(question)
                guidance = " ".join(result.guidance)
                self.assertEqual(result.topic, "logic")
                self.assertEqual(result.reasoning_mode, "thinking")
                self.assertIn("premissas efetivamente dadas", guidance)
                self.assertIn("faltarem dados essenciais", guidance)
                self.assertIn("mais de uma solução compatível", guidance)
                self.assertNotIn("conteúdo distinto a cada caixa", guidance)

    def test_step_by_step_and_ordinary_objects_do_not_force_logic_topic(self):
        for question, topic, mode in (
            ("Como organizar três caixas para uma mudança?", "general", "fast"),
            ("Resolva passo a passo esta função em Python.", "programming", "thinking"),
            ("Resolva passo a passo a configuração do Windows.", "technical_advice", "thinking"),
        ):
            with self.subTest(question=question):
                result = analyze_question(question)
                self.assertEqual(result.topic, topic)
                self.assertEqual(result.reasoning_mode, mode)
                self.assertNotIn("premissas efetivamente dadas", " ".join(result.guidance))

    def test_recognizes_technical_advice_topic(self):
        result = analyze_question(
            "Quais características devo observar ao comprar um SSD externo?"
        )

        self.assertEqual(result.intent, "technical_advice")
        self.assertEqual(result.topic, "technical_advice")

    def test_marks_currency_quote_as_current_information(self):
        result = analyze_question(
            "Qual é a cotação exata do dólar em relação ao real neste momento?"
        )

        self.assertEqual(result.intent, "current_information_request")
        self.assertEqual(result.topic, "currency")
        self.assertTrue(result.requires_current_information)
        self.assertTrue(any("não invente números" in item for item in result.guidance))

    def test_detects_references_to_prior_conversation(self):
        result = analyze_question(
            "Considerando os critérios que mencionei, por que um SSD externo seria melhor?",
            history=[{"role": "user", "content": "Quero comprar um SSD externo."}],
        )

        self.assertEqual(result.topic, "technical_advice")
        self.assertTrue(result.requires_conversation_context)

    def test_recognizes_explicit_preference_declaration(self):
        result = analyze_question(
            "Quero estabelecer uma preferência: responda brevemente sobre canais do YouTube."
        )

        self.assertEqual(result.intent, "preference_setting")
        self.assertEqual(result.topic, "user_preferences")

    def test_recognizes_learning_capability_questions_without_web_search(self):
        questions = (
            "Você aprende com as conversas e avaliações?",
            "A AlexIA aprende com minhas correções?",
            "O Qwen é treinado novamente quando envio correções à AlexIA?",
            "Pesquise se você atualiza os pesos do modelo com feedback.",
            (
                "Você aprende com as conversas e avaliações? Explique exatamente o que é "
                "armazenado, como isso influencia respostas futuras e se altera os pesos do Qwen."
            ),
        )
        for question in questions:
            with self.subTest(question=question):
                result = analyze_question(question)
                self.assertEqual(result.intent, "capability_question")
                self.assertEqual(result.topic, "learning_capabilities")
                self.assertFalse(result.requires_web_search)
                self.assertFalse(result.requires_current_information)
                self.assertFalse(result.explicit_search_requested)
                self.assertTrue(
                    any("altera pesos" in item for item in result.guidance)
                )

    def test_learning_vocabulary_does_not_force_own_capability_answer(self):
        for question in (
            "Você pode me ensinar a treinar um cachorro?",
            "Você sabe como aprender inglês?",
            "Me ajude a treinar um modelo em Python.",
            "Como posso aprender programação?",
        ):
            with self.subTest(question=question):
                result = analyze_question(question)
                self.assertNotEqual(result.intent, "capability_question")
                self.assertNotEqual(result.topic, "learning_capabilities")
        for question in (
            "Você aprende?",
            "A AlexIA aprende com minhas avaliações?",
            "O Qwen é treinado novamente quando envio correções à AlexIA?",
            "O sistema aprende com feedback?",
        ):
            with self.subTest(question=question):
                self.assertEqual(analyze_question(question).topic, "learning_capabilities")

    def test_hardware_advice_does_not_become_machine_inventory(self):
        for question in (
            "Como instalar uma GPU no meu computador?",
            "Posso aumentar a memória RAM do meu notebook?",
            "Como melhorar o desempenho da GPU do meu PC?",
            "Como verificar o processador do meu computador?",
        ):
            with self.subTest(question=question):
                result = analyze_question(question)
                self.assertEqual(result.topic, "technical_advice")
                self.assertNotIn("HARDWARE DETECTADO", " ".join(result.guidance))
        result = analyze_question("Qual processador e placa de vídeo meu computador possui atualmente?")
        self.assertEqual(result.topic, "runtime_environment")

    def test_discourse_now_is_distinct_from_current_information(self):
        for question in (
            "Agora explique por que a Lua tem fases.",
            "Agora, mostre como escrever uma função em Python.",
            "Agora compare USB-C e USB-A.",
        ):
            with self.subTest(question=question):
                self.assertFalse(analyze_question(question).requires_current_information)
                self.assertFalse(analyze_question(question).requires_web_search)
        for question in (
            "Qual é o preço agora?",
            "Agora me diga a cotação do dólar.",
            "Agora explique quais são as notícias de hoje.",
        ):
            with self.subTest(question=question):
                self.assertTrue(analyze_question(question).requires_current_information)

    def test_unresolved_reference_requests_only_missing_context(self):
        for question in ("Pode explicar melhor?", "Como assim?", "Qual deles?"):
            with self.subTest(question=question):
                result = analyze_question(question)
                self.assertIn("Não há contexto anterior disponível", " ".join(result.guidance))
                self.assertFalse(result.requires_web_search)
                with_history = analyze_question(question, [
                    {"role": "user", "content": "Como funciona uma bússola?"},
                    {"role": "assistant", "content": "Resposta anterior."},
                ])
                self.assertTrue(with_history.requires_conversation_context)
                self.assertNotIn("Não há contexto anterior disponível", " ".join(with_history.guidance))

    def test_recognizes_programming_topic_for_scoped_preferences(self):
        result = analyze_question("Como posso escrever uma função em Python?")

        self.assertEqual(result.intent, "programming_help")
        self.assertEqual(result.topic, "programming")
        self.assertEqual(result.preference_scope, "programming")


    def test_analysis_context_discloses_that_it_is_not_a_verification_result(self):
        result = analyze_question("Resolva este problema de lógica.")
        context = build_question_analysis_context(result)

        self.assertIn("ANÁLISE DA PERGUNTA E PLANO DE RESPOSTA", context)
        self.assertIn("não uma prova", context)


    def test_youtube_guidance_avoids_guessing_channel_creator(self):
        result = analyze_question("Você conhece o canal Curso em Vídeo?")
        guidance = "\\n".join(result.guidance)

        self.assertIn("preferências recuperadas", guidance)
        self.assertIn("Identifique o criador apenas quando houver base confiável", guidance)
        self.assertIn("não suponha", guidance)
        self.assertIn("Não invente endereços, criadores", guidance)


    def test_logic_problem_uses_thinking_mode(self):
        result = analyze_question(
            "Há três caixas e todas as etiquetas estão erradas. Resolva o problema."
        )
        self.assertEqual(result.reasoning_mode, "thinking")

    def test_youtube_question_uses_fast_mode(self):
        result = analyze_question("Você conhece o canal Curso em Vídeo?")
        self.assertEqual(result.reasoning_mode, "fast")

    def test_usb_connector_comparison_uses_fast_mode_and_concise_guidance(self):
        result = analyze_question(
            "USB-C necessariamente oferece mais velocidade que USB-A? "
            "Explique a diferença entre conector, padrão USB e velocidade real."
        )
        self.assertEqual(result.topic, "technical_advice")
        self.assertEqual(result.reasoning_mode, "fast")
        self.assertTrue(any("poucos blocos curtos" in item for item in result.guidance))

    def test_researched_comparison_and_explanation_use_fast_mode(self):
        result = analyze_question(
            "Pesquise a história do 14-Bis e compare com o Demoiselle. "
            "Explique as diferenças de configuração, cite as datas dos voos "
            "e diferencie os voos de 23 de outubro e 12 de novembro de 1906."
        )
        self.assertTrue(result.requires_web_search)
        self.assertEqual(result.reasoning_mode, "fast")

    def test_simple_technical_comparison_without_external_research_stays_fast(self):
        result = analyze_question(
            "Compare USB-C e USB-A e explique a diferença entre os conectores."
        )
        self.assertFalse(result.requires_web_search)
        self.assertEqual(result.reasoning_mode, "fast")

    def test_complex_programming_debugging_uses_thinking_mode(self):
        result = analyze_question(
            "Depure este código Python e encontre a causa do erro."
        )
        self.assertEqual(result.reasoning_mode, "thinking")

    def test_standalone_question_keeps_only_latest_related_user_statement(self):
        history = [
            {"role": "user", "content": "Como resolver o problema das três caixas?"},
            {"role": "assistant", "content": "Solução lógica extensa."},
            {"role": "user", "content": "Estou pensando em comprar um SSD externo."},
            {"role": "assistant", "content": "Recomendação técnica extensa."},
        ]
        analysis = analyze_question("USB-C é necessariamente mais rápido que USB-A?")
        selected = select_relevant_history(history, analysis)

        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["role"], "user")
        self.assertIn("SSD externo", selected[0]["content"])
        self.assertNotIn("Solução lógica extensa", str(selected))

    def test_explicit_follow_up_keeps_relevant_complete_turn(self):
        history = [
            {"role": "user", "content": "Estou pensando em comprar um SSD externo."},
            {"role": "assistant", "content": "Observe interface, velocidade e garantia."},
            {"role": "user", "content": "Como resolver o problema das três caixas?"},
            {"role": "assistant", "content": "Solução de lógica."},
        ]
        analysis = analyze_question(
            "Considerando os critérios que mencionei, qual conexão USB é melhor?",
            history=history,
        )
        selected = select_relevant_history(history, analysis)

        self.assertEqual(len(selected), 2)
        self.assertEqual(selected[0]["role"], "user")
        self.assertEqual(selected[1]["role"], "assistant")
        self.assertIn("SSD externo", selected[0]["content"])


    def test_simple_research_request_gets_concise_answer_guidance(self):
        result = analyze_question("Pesquise quando o McDonald's foi fundado.")
        self.assertTrue(result.requires_web_search)
        guidance = " ".join(result.guidance).lower()
        self.assertIn("uma ou duas frases", guidance)
        self.assertIn("não acrescente biografia", guidance)
        self.assertIn("declare o que ela não informa", guidance)

    def test_multi_part_research_request_stays_complete_but_concise(self):
        result = analyze_question(
            "Pesquise a história do 14-Bis e compare com o Demoiselle. "
            "Explique as diferenças de configuração, cite as datas dos voos "
            "e diferencie 23 de outubro de 12 de novembro de 1906."
        )
        guidance = " ".join(result.guidance).lower()
        self.assertTrue(result.requires_web_search)
        self.assertIn("cubra cada requisito", guidance)
        self.assertIn("vários dados", guidance)
        self.assertIn("poucos tópicos ou tabela curta", guidance)
        self.assertIn("sem ampliar o assunto", guidance)

    def test_project_correction_and_self_queries_do_not_trigger_external_search(self):
        cases = (
            ("Para este teste fictício, meu projeto se chama Aurora e utiliza SQLite.", "project_name_declaration"),
            ("Corrigindo uma informação: o nome do projeto fictício agora é Prisma, não Farol.", "project_name_declaration"),
            ("Quem criou você e qual é a diferença entre a AlexIA e o modelo Qwen?", "identity_question"),
            ("Você consegue confirmar em qual tipo de dispositivo de armazenamento está instalada atualmente?", "runtime_information_request"),
            ("Nas respostas anteriores, quais informações foram obtidas por pesquisa externa e quais vieram do seu conhecimento interno?", "research_audit"),
        )
        for question, intent in cases:
            with self.subTest(question=question):
                result = analyze_question(question)
                self.assertEqual(result.intent, intent)
                self.assertFalse(result.requires_web_search)
                self.assertFalse(result.requires_current_information)
        self.assertNotEqual(analyze_question("Quais fontes de energia foram mencionadas nas respostas anteriores?").intent,
                            "research_audit")
        self.assertEqual(analyze_question("Quais fontes consultadas nas respostas anteriores?").intent,
                         "research_audit")
        self.assertTrue(analyze_question("Pesquise a origem do nome Prisma.").requires_web_search)
        self.assertTrue(analyze_question("Que horas são em Tóquio agora?").requires_web_search)
        self.assertTrue(analyze_question("Qual é a cotação atual do dólar?").requires_web_search)

    def test_independent_explanation_does_not_reuse_unrelated_project_declaration(self):
        history = [
            {"role": "user", "content": "Meu projeto se chama Aurora."},
            {"role": "assistant", "content": "Entendi."},
        ]
        question = "Por que o céu é azul?"
        result = analyze_question(question, history=history)
        self.assertEqual(select_relevant_history(history, result, current_question=question), [])

    def test_storage_type_question_does_not_receive_model_path_instructions(self):
        result = analyze_question("Você consegue confirmar em qual tipo de dispositivo de armazenamento está instalada atualmente?")
        self.assertEqual(result.topic, "runtime_environment")
        self.assertFalse(result.requires_web_search)
        guidance = " ".join(result.guidance)
        self.assertIn("tipo físico não foi identificado", guidance)
        self.assertNotIn("localização do arquivo do modelo", guidance)

    def test_own_project_name_is_a_local_context_query_not_a_web_lookup(self):
        history = [{"role": "user", "content": "Meu projeto se chama Aurora."}]
        for question in ("Qual é o nome do meu projeto agora?",
                         "Qual o nome do nosso projeto atualmente?",
                         "Como meu projeto se chama agora?"):
            with self.subTest(question=question):
                analysis = analyze_question(question, history=history)
                self.assertTrue(analysis.requires_conversation_context)
                self.assertFalse(analysis.requires_web_search)
                self.assertFalse(analysis.requires_current_information)
        self.assertTrue(analyze_question("Pesquise a origem do nome Aurora.").requires_web_search)
        for question in ("Qual a cotação do dólar hoje? Não faça pesquisas externas.",
                         "Qual a cotação do dólar hoje? Não use fontes externas.",
                         "Qual a cotação do dólar hoje? Sem consultas externas."):
            with self.subTest(question=question):
                analysis = analyze_question(question)
                self.assertTrue(analysis.external_search_prohibited)
                self.assertFalse(analysis.requires_web_search)

    def test_manual_regressions_conceptual_comparisons_and_local_environment(self):
        for question in (
            "Qual a diferença entre um arquivo, uma pasta e um atalho?",
            "Qual a diferença entre map() e filter()?",
            "Qual a diferença entre fermento químico e biológico?",
            "Qual a diferença entre ritmo, melodia e harmonia?",
        ):
            with self.subTest(question=question):
                self.assertFalse(analyze_question(question).requires_web_search)
        self.assertTrue(analyze_question("Pesquise a diferença entre fermentos.").requires_web_search)
        for question, topic in (
            ("Quaal modelo de IA vc está utilizando atualmente?", "identity"),
            ("Quanta memória RAM e VRAM estão disponíveis neste momento?", "runtime_environment"),
        ):
            with self.subTest(question=question):
                result = analyze_question(question)
                self.assertEqual(result.topic, topic)
                self.assertFalse(result.requires_web_search)
                self.assertFalse(result.requires_current_information)

    def test_source_followup_is_not_a_new_research_topic(self):
        for question in (
            "Faltou a fonte das informações, fatos históricos precisam das fontes.",
            "Ainda n vi a fonte dos fatos, EX: mcdonald.com.",
            "Mais uma coisa essas informações precisam da fonte dos fatos que vc esta apresentando.",
            "De onde você tirou essas informações?",
            "Quais foram as fontes?",
            "Me mostre as fontes da última resposta.",
            "e as fontes da informação?",
            "na verdade vc é que tem que apresentar as fontes, exatamente como fez com a capital do CE",
        ):
            with self.subTest(question=question):
                result = analyze_question(question)
                self.assertEqual(result.intent, "source_followup")
                self.assertFalse(result.requires_web_search)
        for question in (
            "Quais são as fontes de energia?",
            "Pesquise fontes sobre a cidade de Aracati.",
            "Mostre as fontes de alimentação compatíveis.",
            "Quais fontes consultadas nas respostas anteriores?",
        ):
            with self.subTest(question=question):
                self.assertNotEqual(analyze_question(question).intent, "source_followup")

    def test_public_place_lookup_requires_evidence_without_capturing_fiction(self):
        for question in ("Conhece a cidade de Aracati, CE?", "Você conhece o município de Itu?",
                         "Me fale um pouco sobre a cidade de Salvador.",
                         "conhece a cidade Aracati também no ceara?", "Aracati, CE",
                         "São José dos Campos, SP"):
            with self.subTest(question=question):
                analysis = analyze_question(question)
                self.assertTrue(analysis.requires_factual_evidence)
                self.assertTrue(analysis.requires_web_search)
        for question in ("Conhece a cidade fictícia de Aurora?", "Conhece a cidade onde moro?",
                         "Conhece a cidade que mencionei?", "Conhece a cidade do meu livro?",
                         "Eu moro em Aracati, CE", "Meu nome é Maria, CE"):
            with self.subTest(question=question):
                self.assertFalse(analyze_question(question).requires_factual_evidence)

    def test_bare_place_followups_use_recent_geographic_context(self):
        history = [{"role": "user", "content": "Me fale sobre a cidade de Aracati, CE."}]
        for question in ("conhece Fortaleza?", "me fale um pouco sobre Fortaleza e pf, resuma."):
            analysis = analyze_question(question, history=history)
            self.assertTrue(analysis.requires_factual_evidence)
            self.assertTrue(analysis.requires_web_search)
            self.assertEqual(analysis.public_place_query, "Me fale sobre a cidade de Fortaleza")
            history.append({"role": "user", "content": question})
        self.assertFalse(analyze_question("Conhece Maria?").requires_factual_evidence)
        history.append({"role": "user", "content": "Como criar uma função Python?"})
        self.assertFalse(analyze_question("Conhece Maria?", history=history).requires_factual_evidence)

    def test_catalogue_recognizes_natural_place_requests(self):
        for q in ("pode me falar sobre Fortaleza?", "me fale sobre Aracati CE",
                  "conhece Fortaleza?", "me conte um fato interessante sobre Aracati",
                  "poderia me falar sobre Ponta Grossa?", "me fale sobre São João del Rei",
                  "quero que me fale um pouco sobre a Cidade de Fortaleza CE", "pesquise sobre Fortaleza"):
            with self.subTest(question=q):
                result = analyze_question(q)
                self.assertTrue(result.requires_factual_evidence)
                self.assertTrue(result.requires_web_search)
        for q in ("cade as fontes?", "cade as fontes das informações"):
            self.assertEqual(analyze_question(q).intent, "source_followup")
        self.assertEqual(analyze_question("faça um resumo sobre as duas cidades e não deixe as fontes de fora").intent,
                         "place_summary")
        self.assertEqual(analyze_question("faça um breve resumo sobre essas duas cidades e inclua as fontes das informações").intent,
                         "place_summary")
        self.assertEqual(analyze_question("deixe essa apresentação mais bonita e somente duas fontes por cidade por favor").intent,
                         "place_summary")

    def test_specific_history_requires_evidence_without_capturing_fiction_or_personal_projects(self):
        for question in (
            "Agora me fale uma curiosidade histórica sobre a cidade de Aracati - CE",
            "Conte dois fatos históricos sobre a cidade de Curitiba.",
            "Faça um resumo sobre a empresa Lego e seu fundador.",
        ):
            with self.subTest(question=question):
                analysis = analyze_question(question)
                self.assertTrue(analysis.requires_factual_evidence)
                self.assertTrue(analysis.requires_web_search)
        for question in (
            "Conte uma curiosidade histórica fictícia.",
            "Faça um resumo sobre meu projeto e seu fundador.",
            "Me fale um pouco sobre o amor.",
        ):
            with self.subTest(question=question):
                self.assertFalse(analyze_question(question).requires_factual_evidence)

    def test_ordinary_factual_questions_trigger_research_in_hybrid_mode(self):
        questions = (
            "Quando o McDonald's foi fundado?",
            "Compare o 14-Bis com o Demoiselle.",
            "Em que ano o Demoiselle foi criado?",
            "Quem foi Alberto Santos-Dumont?",
        )
        for question in questions:
            with self.subTest(question=question):
                self.assertTrue(analyze_question(question).requires_web_search)

    def test_identity_and_technical_questions_do_not_become_general_web_searches(self):
        questions = (
            "Quem criou a AlexIA?",
            "Quando devo reiniciar o Windows?",
            "Compare USB-C e USB-A.",
            "Como funciona uma função em Python?",
        )
        for question in questions:
            with self.subTest(question=question):
                self.assertFalse(analyze_question(question).requires_web_search)

    def test_local_hardware_question_uses_verified_runtime_context_without_web_search(self):
        result = analyze_question(
            "Qual processador e placa de vídeo meu computador possui atualmente?"
        )

        self.assertEqual(result.intent, "runtime_information_request")
        self.assertEqual(result.topic, "runtime_environment")
        self.assertFalse(result.requires_current_information)
        self.assertFalse(result.requires_web_search)
        self.assertFalse(result.explicit_search_requested)
        guidance = " ".join(result.guidance).casefold()
        self.assertIn("hardware detectado", guidance)
        self.assertIn("nem invente modelo ou capacidade", guidance)

    def test_generic_hardware_question_is_technical_not_about_current_machine(self):
        result = analyze_question("Qual GPU é boa para treinar modelos de IA?")

        self.assertEqual(result.topic, "technical_advice")
        self.assertFalse(result.requires_web_search)
        self.assertFalse(result.requires_current_information)
        self.assertFalse(result.preference_scope == "runtime_environment")

    def test_model_file_location_question_uses_local_runtime_context(self):
        question = (
            "Onde está armazenado o arquivo do modelo de IA utilizado pela AlexIA? "
            "Informe o caminho completo do arquivo ou explique caso não consiga identificar "
            "sua localização atual."
        )
        result = analyze_question(question)

        self.assertEqual(result.intent, "runtime_information_request")
        self.assertEqual(result.topic, "runtime_environment")
        self.assertFalse(result.requires_web_search)
        self.assertFalse(result.explicit_search_requested)
        guidance = " ".join(result.guidance).casefold()
        self.assertIn("contexto verificado de execução", guidance)
        self.assertIn("caminho do arquivo de modelo configurado", guidance)
        self.assertIn("arquivo gguf armazenado no disco", guidance)
        self.assertIn("bloco de código markdown", guidance)
        self.assertIn("sem negrito ou itálico", guidance)
        self.assertIn("sublinhados (_)", guidance)
        self.assertIn("não os substitua por asteriscos", guidance)
        self.assertIn("nunca afirme que o modelo não existe como arquivo físico", guidance)

    def test_alexia_architecture_question_explains_local_inference_and_hybrid_research(self):
        question = (
            "A AlexIA está hospedada na Alibaba Cloud ou é executada localmente no meu computador? "
            "Explique separadamente onde funciona a aplicação, onde ocorre a inferência da IA "
            "e como funciona a pesquisa pela internet."
        )
        result = analyze_question(question)

        self.assertEqual(result.intent, "identity_question")
        self.assertEqual(result.topic, "identity")
        self.assertFalse(result.requires_web_search)
        self.assertFalse(result.explicit_search_requested)
        guidance = " ".join(result.guidance).casefold()
        self.assertIn("a aplicação executa localmente", guidance)
        self.assertIn("inferência ocorre nesse mesmo computador", guidance)
        self.assertIn("o modo local não realiza pesquisas externas", guidance)
        self.assertIn("no modo híbrido", guidance)
        self.assertIn("tavily", guidance)
        self.assertIn("youtube data api", guidance)
        self.assertIn("não é, por si só, um pedido", guidance)

    def test_current_model_question_about_alexia_stays_internal(self):
        question = (
            "Qual modelo de IA a AlexIA utiliza atualmente? Quem desenvolveu esse modelo? "
            "Isso significa que a AlexIA foi criada pela mesma empresa?"
        )
        result = analyze_question(question)

        self.assertEqual(result.intent, "identity_question")
        self.assertEqual(result.topic, "identity")
        self.assertFalse(result.requires_current_information)
        self.assertFalse(result.requires_web_search)
        self.assertTrue(
            any("Diferencie a aplicação AlexIA" in item for item in result.guidance)
        )
        self.assertTrue(
            any("responda de forma resumida" in item for item in result.guidance)
        )

    def test_current_model_questions_about_other_subjects_still_trigger_research(self):
        result = analyze_question("Qual modelo de IA foi lançado mais recentemente?")

        self.assertTrue(result.requires_current_information)
        self.assertTrue(result.requires_web_search)

    def test_youtube_questions_require_external_research(self):
        result = analyze_question("Você conhece o canal Curso em Vídeo?")
        self.assertTrue(result.requires_web_search)
        self.assertEqual(result.topic, "youtube_channel")

    def test_explicit_google_search_is_routed_to_external_research(self):
        result = analyze_question("Pesquise no Google fontes recentes sobre Python 3.14.")
        self.assertTrue(result.requires_web_search)
        self.assertTrue(result.explicit_search_requested)
        context = build_question_analysis_context(result)
        self.assertIn("PESQUISA EXTERNA=NECESSÁRIA", context)

    def test_natural_general_research_requests_are_routed_to_google(self):
        questions = (
            "Pesquise quem foi Santos Dumont.",
            "Procure informações sobre a história do Brasil.",
            "Busque fontes sobre energia solar.",
            "Você poderia pesquisar a história da internet?",
            "Quero que você pesquise sobre a NASA.",
            "Faça uma pesquisa sobre a camada de ozônio.",
        )
        for question in questions:
            with self.subTest(question=question):
                result = analyze_question(question)
                self.assertTrue(result.requires_web_search)
                self.assertTrue(result.explicit_search_requested)
                self.assertNotEqual(result.topic, "youtube_channel")

    def test_instructional_or_negated_search_phrases_do_not_trigger_google(self):
        questions = (
            "Como pesquisar no Google sobre Python?",
            "Explique como funciona uma pesquisa na internet.",
            "Não pesquise sobre meus dados pessoais.",
        )
        for question in questions:
            with self.subTest(question=question):
                result = analyze_question(question)
                self.assertFalse(result.requires_web_search)


    def test_explicit_no_search_overrides_automatic_research(self):
        for question in (
            "Não pesquise. Qual é a cotação do dólar hoje?",
            "Você conhece o canal Curso em Vídeo? Sem pesquisa externa.",
            "Compare o 14-Bis com o Demoiselle sem consultar a internet.",
            "Pesquise a origem da LEGO, mas não consulte a internet.",
            "Qual é o preço agora? Use somente conhecimento interno.",
        ):
            with self.subTest(question=question):
                result = analyze_question(question)
                self.assertTrue(result.external_search_prohibited)
                self.assertFalse(result.requires_web_search)
                self.assertFalse(result.explicit_search_requested)
                self.assertIn("PESQUISA EXTERNA=PROIBIDA PELO USUÁRIO",
                              build_question_analysis_context(result))
        self.assertTrue(analyze_question("Qual é a cotação do dólar hoje?").requires_web_search)
        self.assertTrue(analyze_question("Você conhece o canal Curso em Vídeo?").requires_web_search)

    def test_portability_question_gets_application_root_guidance(self):
        result = analyze_question(
            "Se o SSD receber uma letra diferente em outro computador, "
            "como a AlexIA deve localizar seus arquivos?"
        )
        self.assertEqual(result.topic, "portability")
        guidance = " ".join(result.guidance)
        self.assertIn("ROOT_DIR", guidance)
        self.assertIn("Não fixe C:", guidance)

    def test_percentage_question_uses_reasoning_without_explicit_step_by_step(self):
        result = analyze_question(
            "Um produto custa R$ 100, recebe desconto de 20% e depois aumento de 20%. "
            "Qual é o preço final?"
        )
        self.assertEqual(result.reasoning_mode, "thinking")

    def test_multi_action_programming_request_uses_reasoning(self):
        result = analyze_question(
            "Analise esta função Python, identifique os erros, corrija o código "
            "e apresente testes."
        )
        self.assertEqual(result.reasoning_mode, "thinking")

    def test_short_follow_up_is_recognized_with_history(self):
        result = analyze_question(
            "Pode explicar melhor?",
            history=[
                {"role": "user", "content": "Como funciona um SSD externo?"},
                {"role": "assistant", "content": "Ele armazena dados em memória flash."},
            ],
        )
        self.assertTrue(result.requires_conversation_context)


    def test_explicit_external_research_authorization_activates_search_route(self):
        result = analyze_question(
            "AUTORIZO PESQUISA EXTERNA: use a consulta autorizada para localizar a informação."
        )
        self.assertTrue(result.requires_web_search)

    def test_recognizes_youtube_channel_requests_with_more_natural_phrasings(self):
        questions = (
            "Pesquise sobre o canal Curso em Vídeo.",
            "Quem criou o canal Curso em Vídeo?",
            "Fale um pouco sobre o canal Curso em Vídeo.",
            "O que você sabe sobre o canal Curso em Vídeo?",
            "Quem é o criador do canal Curso em Vídeo?",
            "Me conte sobre o canal Curso em Vídeo.",
        )
        for question in questions:
            with self.subTest(question=question):
                result = analyze_question(question)
                self.assertEqual(result.topic, "youtube_channel")
                self.assertTrue(result.requires_web_search)
                self.assertEqual(result.preference_scope, "youtube_channel")

    def test_does_not_misclassify_non_youtube_channels_as_youtube(self):
        questions = (
            "Qual é o canal de atendimento da empresa?",
            "Você conhece os canais de TV por assinatura?",
            "Quais são os canais de suporte disponíveis?",
            "Explique o canal de drenagem.",
            "Como funciona o canal do Panamá?",
            "Explique os canais de memória RAM.",
        )
        for question in questions:
            with self.subTest(question=question):
                result = analyze_question(question)
                self.assertNotEqual(result.topic, "youtube_channel")
                self.assertFalse(result.requires_web_search)
                self.assertTrue(
                    any("Não use um canal do YouTube" in item for item in result.guidance)
                )



if __name__ == "__main__":
    unittest.main()
