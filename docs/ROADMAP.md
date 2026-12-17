# Roteiro de desenvolvimento da AlexIA

## 0.2 — concluída e testada
- Interface web responsiva.
- API FastAPI.
- Histórico SQLite.
- Preferências de modo e provedor.
- Provedor de demonstração identificado.

## 0.3 — base local funcional
- llama.cpp como servidor local.
- Qwen3 8B GGUF Q4_K_M.
- Instalador separado para runtime, DLLs CUDA e modelo.
- Download retomável e verificação SHA-256 do modelo.
- Inicialização sob demanda e encerramento do servidor local.
- Configuração de GPU, contexto e CPU.
- Comportamento generalista e adaptativo.
- Memória estruturada por conversa, com origem, evidências e estados de aprovação.
- Busca no histórico e navegação até mensagens por ID.
- Recuperação explícita de mensagens por `#ID`, restrita à conversa atual; reprodução literal diretamente do SQLite e envio ao modelo somente para análise, resumo ou comparação.
- Proteção contra respostas interrompidas: uma nova tentativa após `finish_reason=length` e recusa de persistência se a geração continuar incompleta.
- Renderização segura de Markdown.
- Monitoramento de CPU, RAM, GPU e VRAM com cache compartilhado.
- Meta flexível de reserva de 20% para recursos do sistema.

## Pendências da revisão de 17 de dezembro de 2026

A lista separa verificações no equipamento de uso de funções que ainda precisam ser implementadas. Os testes com respostas simuladas verificam o que chega ao modelo. A avaliação do texto produzido pelo Qwen exige o modelo local.

| Ordem | Situação | Próximo teste ou entrega |
| --- | --- | --- |
| 1 | Validação do texto e aprendizado | Primeira rodada com Qwen local executada em 17/12/2026 (16 respostas). Aprendizado chegou ao modelo, mas não demonstrou ganho consistente de qualidade. Detectados erros de física e linguagem e uma orientação de revisão de erros aplicada a continuidade sem correção. Corrigido o filtro dessa orientação; revalidar o comportamento e tratar precisão e naturalidade na etapa de inteligência. |
| 2 | Validação do SINAPSE | Comparar os quatro especialistas ligados e desligados em perguntas inéditas. Medir acerto, omissões, associações incorretas e latência. |
| 3 | Validação de pesquisa e histórico | Conferir fontes externas e canais homônimos com dados públicos; verificar recuperação do histórico e variações de acentos. |
| 4 | Nichos ainda não implementados | [Windows e informática cotidiana, depois física do dia a dia](SINAPSE.md#nichos-planejados). |
| 5 | Medição e otimização no Windows (adiada) | Após as demais melhorias, separar abertura até a interface, carga do modelo e primeira resposta. Conferir a meta de 5 s para o primeiro carregamento. Comparar NVMe e pendrive, RAM e VRAM durante a geração, em repouso e após fechar. |

O [executor Python em memória](#execução-segura-de-python-etapa-3-laboratório) segue em laboratório. A integração ao chat e a redução do custo de preparação em uma máquina nova continuam pendentes.

## Investigação da qualidade de geração (17/12/2026)

- A primeira avaliação real encontrou imprecisões conceituais, analogias inadequadas e palavras malformadas. As instruções geral e compacta foram revisadas para priorizar explicação direta; os testes de integração passaram, mas o ganho semântico ainda não foi medido.
- O cartão oficial do Qwen3-8B-GGUF recomenda temperature 0.7, top_p 0.8, top_k 20, min_p 0 e presence_penalty 1.5 no modo sem raciocínio; alerta que penalidades altas podem produzir mistura de idiomas e redução de desempenho. Os parâmetros de produção coincidem com a recomendação. Não há evidência de que a penalidade tenha causado os erros observados.
- Experimento exploratório opcional: `scripts/validate_answers.py --sampling`. Compara 1.5 (referência do fornecedor) e 0.5 (candidato experimental, não recomendação do fornecedor), quatro perguntas novas, três sementes pareadas, ordem alternada, histórico independente, aprendizado/SINAPSE/pesquisa desativados. Altera somente esse parâmetro dentro do processo de teste. Relatório com respostas A/B e chave ao final para avaliação sem identificação prévia. Avaliar precisão, naturalidade e redundância; admitir empate. Sem dependências novas, alteração de configuração ou juiz automatizado.
- Não generalizar 12 pares para a qualidade total do modelo; perguntas e sementes adicionais independentes serão necessárias antes de promover qualquer configuração experimental. Não confundir teste de amostragem com validação das mudanças no prompt.
- Referências: [Qwen3-8B-GGUF, Best Practices](https://huggingface.co/Qwen/Qwen3-8B-GGUF/blob/main/README.md#best-practices); [Anthropic, Effective context engineering for AI agents](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents); [OpenAI, Evaluation best practices](https://developers.openai.com/api/docs/guides/evaluation-best-practices); [Stanford DSPy, avaliação e otimização](https://github.com/stanfordnlp/dspy/blob/main/docs/docs/learn/optimization/overview.md); [Huang et al., ICLR 2024, limitações da autocorreção](https://proceedings.iclr.cc/paper_files/paper/2024/hash/8b4add8b0aa8749d80a34ca5d941c355-Abstract-Conference.html); [Zheng et al., NeurIPS 2023, vieses de avaliação](https://proceedings.neurips.cc/paper_files/paper/2023/hash/91f18a1287b398d378ef22505bf41832-Abstract-Datasets_and_Benchmarks.html).
- Procedimento para próximas mudanças: investigar documentação oficial, publicações e correções de especialistas, projetos comparáveis e histórico da AlexIA; registrar hipóteses, opções descartadas, riscos, critérios e resultados. Evitar autocorreção obrigatória sem evidência externa e novas dependências sem benefício demonstrado.
- Limpeza solicitada em 17/12/2026: remover `Executar_Benchmark_Local.bat`, `Medir_SINAPSE.bat`, `Validar_Respostas.bat` e `AlexIA_0.3_Modelo_Local_Revisada.zip` do repositório. Preservar os scripts Python, testes automatizados, lançadores de instalação/inicialização/encerramento e preparadores offline e do laboratório ainda em uso. Executar ensaios na raiz com a AlexIA fechada: `.\.venv\Scripts\python.exe -X utf8 scripts\validate_answers.py` (acrescentar `--sampling` para a comparação de amostragem), `.\.venv\Scripts\python.exe scripts\benchmark_sinapse_hardware.py` e `.\.venv\Scripts\python.exe scripts\benchmark_local_hardware.py --repeats 10`. Em instalações antigas, concluir a migração pelo iniciador antes dos ensaios. `.venv_antiga` é um ambiente local não encontrado no GitHub; ignorá-lo no Git e removê-lo localmente somente após confirmar que a `.venv` atual está funcional e que não contém dados exclusivos. Referência: https://docs.python.org/pt-br/3/library/venv.html.

## Referências de pesquisa do MIT e de Harvard

As pesquisas são referências para decisões e experimentos, não funcionalidades automaticamente incorporadas nem garantias de desempenho.

| Referência | Aplicação planejada e restrições |
| --- | --- |
| [MIT — avaliação de raciocínio em cenários contrafactuais](https://computing.mit.edu/news/reasoning-skills-of-large-language-models-are-often-overestimated/) | Variar premissas, objetos e condições; não reutilizar respostas de enigmas conhecidos. Primeira correção: a orientação de lógica não presume mais caixas nem conteúdos distintos. Solicitações passo a passo continuam podendo ativar raciocínio sem mudar indevidamente o assunto. |
| [Harvard Zitnik Lab — MT-InfoSeek](https://zitniklab.hms.harvard.edu/MT-InfoSeek/) | Distinguir dados suficientes, dados essenciais faltantes e múltiplas soluções; testar casos incompletos e completos, inclusive quando não se deve perguntar. A orientação atual não é um classificador validado de suficiência. |
| [MIT — DisCIPL](https://computing.mit.edu/news/enabling-small-language-models-to-solve-complex-reasoning-tasks/) | Separar planejamento, execução e verificação de restrições. Investigar aproveitamento da SINAPSE e ferramentas locais sem exigir múltiplos modelos carregados. |
| [MIT — seleção de estratégias de raciocínio](https://computing.mit.edu/news/reasoning-system-guides-llms-to-choose-the-best-problem-solving-strategy/) | Encaminhar tarefas para recursos apropriados; não acionar verificações adicionais indiscriminadamente. O sistema publicado usa modelos treinados e não foi integrado à AlexIA. |
| [MIT — RLCR](https://computing.mit.edu/news/teaching-ai-models-to-say-im-not-sure/) | Avaliar acerto e incerteza separadamente. Não interpretar confiança verbal como probabilidade calibrada; treinamento não previsto nesta etapa. |
| [Harvard CS50 — feedback humano](https://cs.harvard.edu/malan/publications/) | Curadoria de avaliações, revisão por evidência e avaliação independente; não transformar todo voto em fato nem alterar pesos automaticamente. |
| [Harvard — Inference-Time Intervention](https://vcg.seas.harvard.edu/publications/20230606-inference-time-intervention-eliciting-truthful-answers-from-a-language-model) | Investigar compatibilidade técnica em etapa futura; não presumir ganhos no Qwen GGUF. |
| [MIT HAN Lab — AWQ](https://github.com/mit-han-lab/llm-awq), [StreamingLLM](https://hanlab.mit.edu/projects/streamingllm), [TinyChatEngine](https://github.com/mit-han-lab/TinyChatEngine) | Referências para a etapa final de desempenho e portabilidade, sem substituição do runtime atual por hipótese. |

**Controle de pesquisa externa:** a proibição explícita reconhecida na mensagem atual prevalece sobre a necessidade de dados atuais, consultas factuais e a rota especializada do YouTube, inclusive no modo híbrido. Testes verificam ausência de chamadas à ferramenta de pesquisa nos dois modos do provedor local. Os padrões em português são conservadores e não garantem compreensão de todas as formulações; não substituem controles de privacidade e consentimento existentes. Referências: [OWASP — Sensitive Information Disclosure](https://genai.owasp.org/llmrisk/llm022025-sensitive-information-disclosure/) e [Anthropic — Building effective agents, routing](https://www.anthropic.com/research/building-effective-agents).

**Classificação e encaminhamento:** revisão conjunta de falsos positivos de aprendizado próprio, telemetria de hardware, informação atual e referências sem histórico. Critérios mais restritos evitam substituir pedidos de ensino por uma descrição interna ou recomendações técnicas por inventário do computador. `Agora` no início de uma instrução de explicação não implica dado atual. Referências curtas sem contexto recebem orientação de pedir apenas a informação faltante, não de inventar o assunto. Referências: [Larson et al., EMNLP 2019 — classificação de intenção e casos fora do escopo](https://aclanthology.org/D19-1131/), [Anthropic — routing](https://www.anthropic.com/research/building-effective-agents), [Harvard — MT-InfoSeek](https://zitniklab.hms.harvard.edu/MT-InfoSeek/). Testes determinísticos e de integração não comprovam que o Qwen seguirá a orientação em todos os casos; regras linguísticas continuam sendo aproximações.

**Seleção de contexto conversacional:** retomadas genéricas como `Pode explicar melhor?` priorizam a resposta imediatamente anterior, mesmo quando o classificador atribui à pergunta curta uma categoria diferente da anterior. Se o último turno também for uma retomada, conserva-se sua âncora dentro do limite existente. Comparações e referências explícitas a outros assuntos permanecem na seleção temática. Referências: [Elgohary, Peskov e Boyd-Graber, CANARD, EMNLP 2019](https://aclanthology.org/D19-1605/) e [Conversational question answering: a survey, seção 4.1](https://link.springer.com/article/10.1007/s10115-022-01744-y). Não se trata de reescrita neural ou resolução geral de referências; casos ambíguos e cadeias mais longas ainda precisam de avaliação. Nenhuma consulta externa recebe histórico adicional por essa mudança.

**Saudação em conversa existente (relato de 17/12/2026):** `bom dia` recebeu saudação acompanhada de uma explicação antiga sobre condensação no espelho. A classificação anterior tratava saudações como perguntas gerais, permitindo recuperar uma pergunta anterior da mesma categoria. A memória estruturada também podia oferecer registros não pertinentes. Saudações isoladas reconhecidas agora têm intenção social própria, sem histórico temático, memória factual ou orientações de aprendizado naquele pedido. Preferências globais explícitas e a persistência continuam disponíveis; o modelo redige a resposta normalmente. Mensagens com saudação e outro pedido não são tratadas como saudação isolada. Testes verificam o conteúdo enviado ao provedor e a conservação das mensagens. Confirmar com o Qwen real após atualizar. Referências: [Anthropic — Effective context engineering](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents) e [Rasa — Rules](https://legacy-docs-oss.rasa.com/docs/rasa/rules/). A classificação é restrita às formas reconhecidas, não uma compreensão social universal.

Validar separadamente o encaminhamento determinístico e a qualidade semântica das respostas reais. Nenhum algoritmo publicado foi transplantado nesta etapa. Preservar consultas gratuitas, privacidade e compatibilidade com o hardware de referência.

## Validação manual de 32 mensagens (17/12/2026)

As três saudações não retomaram assuntos antigos. A pergunta de continuidade sobre instalar um dos SSDs SATA/NVMe recuperou indevidamente a ordenação de listas Python. A consulta de data disparou pesquisa externa; a consulta de hora respondeu 14h35, quando o usuário informou que o horário correto era 08h48 de 17/12/2026. Corrigidos o reconhecimento de referências pronominais a opções anteriores e o encaminhamento de pedidos isolados de data/hora ao relógio civil local do computador. Não inferir fuso remoto nem garantir sincronização do relógio. Testes simulam uma data/hora fixa para verificar a origem da informação, não a precisão do relógio físico.

Pendências da amostra: conferir a duplicação do aviso de validação estática (sem pressupor que a origem seja o backend), inconsistências de contagem e SQL em exemplo com string vazia, explicações de magnetismo e dispersão da luz, generalizações sobre SSDs e refinamentos de linguagem. Distinguir erros da geração do Qwen de defeitos reproduzíveis da aplicação. Não acrescentar respostas fixas para perguntas gerais nem ampliar nichos antes da avaliação prevista.

## Bateria de 100 mensagens (17/12/2026)

O corpus `scripts/quality_cases.py` estabelece dez conversas com dez mensagens únicas em cada uma: três blocos temáticos de três perguntas, seguidos de saudação ou retomada. Inclui perguntas de controle, dados insuficientes, restrição de pesquisa, identidade e cálculos. As referências esperadas são critérios de revisão, não respostas fornecidas ao Qwen.

A suíte `tests/test_quality_corpus.py` exercita a rota de mensagens, SQLite temporário, memória incremental, feedback fictício, SINAPSE real, encaminhamento e ausência de pesquisa no modo local. Confere origem esperada, persistência, continuidade, isolamento de saudações e doze respostas determinísticas. Para o provedor neural, usa resposta simulada: não mede a precisão do Qwen, nem a qualidade das explicações, nem prova a eficácia do aprendizado. A primeira rodada percorreu 100 casos; a única falha foi uma asserção que exigia `**3**` em vez de `**3 linhas**` e foi ajustada sem alterar o resultado esperado. A confirmação semântica será feita em 30 perguntas manuais com o modelo instalado, em conversa separada. Não adicionar dependências nem baixar modelos na CI. Referência: [OpenAI — Evaluation best practices](https://developers.openai.com/api/docs/guides/evaluation-best-practices).

## Próximas etapas
- Auditoria de segurança, concorrência e integridade de dados (base concluída; revisões contínuas conforme novos recursos).
- Processamento incremental e mais generalista da memória.
- Otimização de consultas SQLite e busca textual.
- Redução de chamadas repetidas de tokenização e melhor gestão do contexto.
- Benchmarks reproduzíveis de qualidade, latência e consumo.
- Streaming, cancelamento e continuação de respostas.
- Ajustes adaptativos de CPU, RAM, VRAM e armazenamento.
- Processamento de tarefas longas com checkpoints e recuperação.
- RAG, embeddings e indexação de documentos.
- Seleção e gerenciamento de múltiplos modelos.
- Pesquisa web e integrações externas somente quando gratuitas, com consentimento para dados privados.
- Ferramentas autorizadas e execução controlada.
- Atualizações incrementais com aprovação, backup e rollback.
- Recursos de voz, imagens e documentos.
- Ampliar compatibilidade para CPU, Vulkan, AMD e outros sistemas.
- Preparar publicação pública e gratuita com revisão de licenças.

## Validação estática de código Python (etapa 2, validada no escopo previsto)
- Analisa blocos Markdown explicitamente marcados como Python antes de salvar e entregar respostas geradas pelo provedor local.
- Sintaxe e restrições de compilação com AST e compile, sem executar o objeto compilado; gramática da versão explícita do Python em caráter de melhor esforço.
- Pyflakes verifica nomes não definidos, sem importar os módulos do código gerado. Regras locais limitadas identificam algumas APIs removidas no Pillow 10 e tipos literais incompatíveis. Contratos de API documentados verificam argumentos obrigatórios, duplicação de argumentos obrigatórios e desempacotamento direto do retorno de ImageDraw.textbbox, multiline_textbbox e textlength. São verificações de receptores reconhecidos em vínculos simples no módulo, não uma análise de tipos completa; argumentos dinâmicos e escopos complexos não são inferidos. Referência: https://pillow.readthedocs.io/en/stable/reference/ImageDraw.html.
- Uma única revisão adicional pelo modelo pode ocorrer quando o usuário pede uma solução funcional ou corrigida e há diagnóstico concreto em um único bloco ou solução final inequívoca. Pedir uma explicação não impede a revisão. Exemplos intencionalmente incorretos e pedidos apenas de análise ficam fora dessa regra. Se a revalidação não passar, entrega um diagnóstico explícito, sem publicar o código defeituoso como solução. A análise estática não garante execução ou exatidão da explicação.
- Quando uma única solução final está explicitamente identificada no último bloco Python, os trechos anteriores são classificados como contexto e não verificados como programas independentes. O relatório informa essa limitação. Sem uma identificação inequívoca, todos os blocos continuam sujeitos à verificação.
- Perguntas comuns, recuperação literal de mensagens e respostas sem blocos Python não são modificadas.
- Não comprova comportamento, saída, segurança, disponibilidade de dependências, compatibilidade geral de APIs ou todos os tipos. Não instala bibliotecas do código gerado. A execução isolada é a etapa 3.
- Referências: https://docs.python.org/3/library/ast.html e https://pillow.readthedocs.io/en/stable/releasenotes/10.0.0.html.

- A orientação de migração de APIs de medição de texto diferencia o avanço escalar (`textlength`) das dimensões da caixa (`textbbox`/`multiline_textbbox`), fornece a chamada e a fórmula documentadas antes da geração e no diagnóstico de desempacotamento inválido. O deslocamento vertical antigo pode exigir tratamento próprio. Referência: https://pillow.readthedocs.io/en/stable/deprecations.html#font-size-and-offset-methods.

### Evidências prévias para revisão de código
- Em pedidos explícitos de revisão com blocos Python delimitados, analisa o original antes da geração e injeta diagnósticos limitados no contexto local.
- Para erro de dois-pontos indicado pelo compilador, tenta até três inserções em uma cópia temporária, apenas em cabeçalhos simples. Os diagnósticos posteriores são condicionais; se a recuperação falhar, a análise adicional não é presumida.
- Seleciona fatos documentados sobre operações e construções presentes na AST, com links para as seções oficiais correspondentes. São resumos locais condicionais, não consultas online nem inferência de tipos dinâmicos; o modelo deve respeitar a versão solicitada.
- A regra de entrega é independente da elegibilidade para revisão: diagnósticos concretos em uma solução solicitada não são ignorados por coexistirem com verificações inconclusivas ou blocos ambíguos. Uma verificação inconclusiva, isoladamente, não demonstra que o código seja inválido.
- Sem dependências novas ou segunda geração obrigatória. O benchmark offline mede a etapa isoladamente. Não substitui uma verificação semântica geral das explicações.
- Referências: https://docs.python.org/3.10/library/stdtypes.html, https://docs.python.org/3.10/library/functions.html, https://docs.python.org/3.10/reference/lexical_analysis.html.

### Migrações documentadas e meta de qualidade
- Migrações reconhecidas de APIs usam uma transformação determinística do código original, preservam as demais linhas, calculam dimensões pelas coordenadas documentadas e revalidam o resultado. O primeiro catálogo cobre a substituição de textsize/multiline_textsize em programas simples com fonte TrueType, texto literal, uma atribuição direta e alvo explícito Pillow 10 ou superior. Casos ambíguos continuam no fluxo normal. A transformação direta também se abstém quando as dimensões migradas são lidas por instruções posteriores, pois a métrica legada pode alterar o comportamento do programa. Não promete equivalência numérica com métricas legadas nem execução. Critério conservador inspirado na distinção entre correções seguras e potencialmente comportamentais do Ruff: https://docs.astral.sh/ruff/linter/#fix-safety.
- Níveis de qualidade do projeto: abaixo de 98% é insuficiente; 98% é o mínimo aceitável; 99% é bom; 99,9% é a meta ideal; 100% é excelência no conjunto avaliado. A taxa é a proporção de respostas integralmente corretas em um conjunto representativo de testes, com critérios por domínio e versão. Esses níveis não representam garantia de precisão para perguntas futuras. Registrar acertos, erros, respostas incompletas e abstenções separadamente; respostas não resolvidas não contam como acertos. Medir cobertura, latência e consumo de recursos. Não declarar que a meta foi atingida sem evidência experimental suficiente. Incluir regressões e perguntas inéditas, e não usar o conjunto de desenvolvimento como única validação.

## Execução segura de Python (etapa 3, laboratório)
- Primeira hipótese: Pydantic Monty, interpretador de um subconjunto de Python em Rust, com workers separados. Dependências opcionais e fixadas exclusivamente em requirements-execution-lab.txt. Não altera requirements.txt, inicializador, backend, interface ou Qwen.
- A validação estática da etapa 2 não é uma barreira de segurança. Monty é isolamento em nível de linguagem, não isolamento de sistema operacional; não executar código arbitrário de usuários ou modelos na aplicação até validação da arquitetura e de sua contenção. Sem fallback para exec(), eval(), subprocesso CPython comum ou shell.
- Laboratório scripts/test_execution_lab.py: somente casos fixos e conhecidos; executa cálculos, captura stdout/stderr, verifica erros, negação de leitura/escrita e ausência de módulos de rede/processos, limites de tempo, memória lógica do interpretador, saída e separação entre sessões. CI separado em Windows e Linux; testar também Windows com a versão de Python usada pelo projeto. Os limites não comprovam um teto de RSS do processo nem resistência a fugas da VM.
- Próximas fases, uma de cada vez: confirmar resultados reais e consumo de recursos; avaliar isolamento adicional (WASI/Wasmtime, AppContainer ou outra barreira adequada); definir contrato de execução, política de consentimento, armazenamento temporário e artefatos; só então integrar à aplicação. Bibliotecas nativas como Pillow, NumPy e pandas não devem ser presumidas compatíveis com Monty. Não instalar pacotes durante a execução.
- Referências: https://pydantic.dev/docs/monty/quickstart/python/ ; https://pydantic.dev/docs/monty/concepts/security/ ; https://pydantic.dev/docs/monty/concepts/resource-limits/ ; https://docs.wasmtime.dev/ ; https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-isolation ; https://peps.python.org/pep-0776/ .
- Metodologia: investigar documentação oficial, literatura técnica, especialistas e implementações existentes antes de desenvolver; comparar segurança, precisão, desempenho, licença, dependências e portabilidade; registrar limitações e validar antes de ampliar o escopo.

### Laboratório: medições e contenção de recursos
- Monty 1.7.0: nove testes fixos aprovados em Linux/Python 3.11, Windows/Python 3.11 e Windows/Python 3.15. Correção do teste Windows evita alterar o diretório de trabalho e verifica a remoção real do diretório temporário.
- Benchmark (30 execuções independentes por ambiente, GitHub Actions, commit 989c654): tempo mediano incluindo abertura/execução/fechamento de 8,593 ms (Linux 3.11), 10,217 ms (Windows 3.11) e 8,193 ms (Windows 3.15). RSS mediano amostrado dos workers: 18,758; 8,441; 8,434 MiB, respectivamente. Nenhum worker restante nos ciclos medidos. RSS é amostrado antes/depois do feed, não pico real ou limite rígido; não mede Qwen, VRAM ou hardware do usuário.
- Segunda barreira de recursos candidata: Job Objects no Windows. Laboratório fixo separado verifica limite de memória comprometida do grupo, limite de processos e encerramento de descendentes ao fechar o último handle. Atribuição confirmada antes de autorizar o teste. Sem fallback se a atribuição falhar; sem alteração do processo principal. Job Objects NÃO restringem permissões de arquivos, rede ou token de usuário. Não usar como sandbox única nem habilitar código arbitrário.
- Limitações do Monty: não oferece bibliotecas Python de terceiros de forma geral, não equivale ao CPython completo. A versão do Python do cliente não é a versão de semântica do guest. Manter diagnóstico explícito de capacidade não suportada; nunca substituir por CPython nativo sem contenção.
- Referências: https://pydantic.dev/docs/monty/concepts/security/ ; https://pydantic.dev/docs/monty/limitations/ ; https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects ; https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-jobobject_extended_limit_information ; https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-isolation ; https://docs.wasmtime.dev/examples-interrupting-wasm .

### Laboratório AppContainer (Windows)
- Job Objects aprovados em Windows/Python 3.11 e 3.15: memória comprometida do grupo, limite de processos e encerramento de descendentes. Não são barreira de permissões.
- Experimento nativo independente, baseado na documentação Microsoft e no projeto SandboxSecurityTools/LaunchAppContainer. Compilação estática do runtime C++ somente no CI Windows; sem compilador ou pacote adicional na AlexIA.
- Perfil e diretório temporários exclusivos; zero capacidades, sem herança de handles ou do ambiente do pai. Verifica token e SID antes de liberar o teste. Permite leitura/execução somente para o binário fixo e seu diretório de laboratório; arquivo sentinela com DACL protegida. Não altera ACLs do repositório ou arquivos pessoais.
- Controles positivos no processo normal: abertura do arquivo sentinela para leitura/escrita e conexão TCP loopback com servidor do próprio teste. Exige negação explícita no contêiner e limpeza do perfil e diretório. Resultado desconhecido ou timeout falha. Sem tráfego externo, execução arbitrária ou fallback.
- Testes pontuais não garantem contenção universal. Avaliar LPAC, artefatos, mitigação de processos, volumes sem ACL NTFS e integração com Job Objects antes de liberar o Monty. O executável de teste não é executor da aplicação.
- Referências: https://learn.microsoft.com/en-us/windows/win32/secauthz/implementing-an-appcontainer ; https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-isolation ; https://github.com/microsoft/SandboxSecurityTools/tree/main/LaunchAppContainer .

### Escopo revisado: execução em memória, sem arquivos do usuário (17/12/2026)
- Requisito atualizado: receber o código como texto em memória, executar sob demanda, devolver stdout/erros/resultados. Não salvar scripts, não conceder diretórios do host, rede, instalação dinâmica de pacotes, callbacks privilegiados ou persistência do guest. Não executar diretamente no CPython do computador. O código já mostrado na conversa continua sujeito à política existente de histórico; o executor não cria arquivo .py.
- Evitar acumular camadas desnecessárias. Monty permanece a referência leve, aprovada nos testes fixos, mas seu subconjunto de Python não fornece a compatibilidade científica desejada anteriormente. Avaliar CPython/WASI como alternativa única, não como mais uma camada obrigatória.
- AppContainer: compilação aprovada; o controle positivo do próprio laboratório retornou 99 (jobs 154041425507 e 154041461581), antes de comprovar a negação do contêiner. Experimento inconclusivo, não aprovado. Preservar scripts/appcontainer_lab.cpp e histórico; retirar sua compilação/execução do pipeline ativo por mudança de arquitetura, não considerar a falha corrigida. Job Objects continuam como referência de limites de recursos.
- Candidato WASI: wasi-python 0.1.8 (beta, publicado 12/12/2026, Apache-2.0, wheel 129,4 MB) e Wasmtime 51.0.0. Testes fixos opcionais no Windows/Python 3.15, em requirements-wasi-lab.txt, sem adicionar dependências ao ambiente principal. CPython 3.15 compilado para WebAssembly, com bibliotecas pré-integradas, não compatibilidade irrestrita com CPython nativo. Sem raiz do guest, grants, mounts, callbacks, cache em disco ou ferramentas do host. Limites experimentais: 256 MiB de memória linear, 10 s para execução, 16 KiB por saída. Não são limite total de RSS ou tempo de compilação. Testar cálculos, biblioteca padrão, NumPy/Pandas/Pillow, exceções, isolamento de arquivos/ambiente, módulos de rede/processos, limites e independência de chamadas.
- A versão candidata é recente e deve passar por auditoria de cadeia de suprimentos, licenças transitivas, segurança e desempenho antes de qualquer adoção. Não ativar execução automática na aplicação. Comparar a cobertura real com o Monty, tamanho instalado e tempo de inicialização; preferir uma única alternativa adequada ao escopo. 
- Referências: https://pypi.org/project/wasi-python/0.1.8/ ; https://pypi.org/project/wasmtime/51.0.0/ ; https://docs.wasmtime.dev/security.html ; https://claygendron.github.io/wasi-python/reference/python-api/ ; https://claygendron.github.io/wasi-python/reference/packages/ ; https://pydantic.dev/docs/monty/limitations/ .

### Benchmark WASI ampliado
- Testes fixos 10/10 aprovados no Windows/Python 3.15 (runs 49975972841 e 49975979076). Primeira execução observada 106.685,1 ms, seguintes simples aproximadamente 34–81 ms e caso científico 1.749,9 ms. Não atribuir todo o custo inicial à compilação sem instrumentação.
- scripts/benchmark_wasi_execution_lab.py mede três processos Python independentes, cada qual com uma chamada inicial, 30 cálculos e cinco execuções com NumPy, Pandas e Pillow (108 chamadas verificadas ao todo). Cronometra importação, primeira chamada, chamadas subsequentes, primeira/importações científicas, duração completa do processo; amostra RSS a cada 50 ms a partir do processo pai, registra pico de working set Windows quando disponível, RSS após carga e dois segundos ocioso, CPU acumulada, tamanho instalado dos dois pacotes de execução e processos remanescentes. Limite externo de seis minutos por processo; sem cache compilado em disco, sem arquivos do usuário, sem rede nem código externo.
- Separar primeira chamada de cada processo das chamadas seguintes; P95 de apenas três inícios é o máximo, não estimativa robusta. Reinício de processo não equivale a reinício do sistema. O limite de memória linear não limita a compilação ou RSS total. Não extrapolar CI para PC com Qwen carregado. Não habilitar o executor até selecionar arquitetura adequada.
