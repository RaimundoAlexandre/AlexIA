# Roteiro de desenvolvimento da AlexIA

## Ordem oficial da P04 — revisão aprovada em 20/12/2026

Esta ordem substitui as prioridades anteriores da P04; as seções históricas
abaixo preservam o registro das intervenções. Segurança e privacidade são
requisitos transversais, não etapas adiáveis.

| Ordem | Prioridade | Situação |
| --- | --- | --- |
| 1 | Padronizar e controlar categorias e subcategorias da SINAPSE. | Catálogo inicial e controle de destinos implementados e validados (954 testes locais); encaminhamento automático será integrado ao aprendizado. |
| 2 | Implementar aprendizado contínuo, autônomo e persistente, incluindo verificação, autocorreção, atualização e recuperação de conhecimentos. | Em andamento. Ciclo histórico auditado; expansão inicial para relações públicas nas 13 categorias, com recuperação offline e evidência entregue ao Qwen. Identificação inicial de afirmações espontâneas completas, consulta prévia, pesquisa neutra e validação por fontes implementadas. Interpretação semântica seletiva com Qwen para quatro relações verificáveis, orçamento compartilhado e proteção de candidatos implementada. Lotes de até três afirmações independentes, com deduplicação e no máximo duas chamadas de pesquisa por turno, implementados. Regressões de perfis públicos, URLs municipais e preferência entre chats tratadas com 8 testes dirigidos; novo relato manual demonstrou falhas persistentes, pendentes de diagnóstico e correção na retomada. Painel de auditoria SINAPSE aprovado como apoio à validação do aprendizado. Relações adicionais (incluindo origem/estúdio de obras), desambiguação ampla e validação real pendentes. Ver [auditoria da implementação e pendências](P04_LEARNING_AUDIT.md). |
| 3 | Auditar a SINAPSE e a memória geral, identificando redundâncias. | Pendente: auditoria completa. |
| 4 | Garantir integração e sincronia entre Qwen, SINAPSE e aprendizado. | Pendente: validação integrada real. |
| 5 | Corrigir os demais erros identificados. | Pendente; preservar correções já realizadas. |
| 6 | Otimizar desempenho e consumo de hardware. | Pendente: medição final. |
| 7 | Realizar testes automatizados e os 100 testes manuais. | Testes direcionados a cada mudança; validação final pendente. |

- **Revisão estrutural da prioridade 2:** abandonar a expansão por relações
  específicas como estratégia principal. Implementar um protocolo generalista
  de interpretação, identificação, verificação, correção e recuperação
  fundamentado em fatos atômicos abertos, usando Qwen, Python e a SINAPSE
  existente. A primeira integração está em andamento; os caminhos legados
  continuam ativos até migração validada. Priorizar desambiguação, evidência
  competente, correções reais, múltiplas afirmações e reutilização semântica.
  Comprovar persistência e recuperação com assuntos inéditos em ambos os
  modos, após exclusão do chat e reinício, antes de aprovar aprendizagem.
  Ver auditoria P04; painel SINAPSE permanece como apoio prioritário.
  Migração incremental: registros abertos têm precedência, pesquisa existente
  reaproveitada, projeção anterior compatível substituída mediante prova,
  contestação contextual vinculada ao plano auditado e validade sob demanda.
  Adaptadores determinísticos de alta precisão mantidos para eficiência até
  validação equivalente. Múltiplos assuntos abertos: integração inicial
  de até três planos, duas buscas sob demanda, interpretação e verificação
  em lote pelo mesmo Qwen, provas independentes por item, persistência
  seletiva e recuperação Local; correções ambíguas exigem identificar o
  item. Aliases de entidades e validação real com Qwen/Tavily permanecem
  pendentes. Não considerar prioridade 2 concluída por testes simulados.
- Coordenador central implementado para fatos públicos abertos, incluindo
  perguntas, afirmações, lotes, correções e reaproveitamento de pesquisa.
  A leitura de retorno e o evento aceito são exigidos antes de confirmar.
  Próximo passo da prioridade 2 é aprovar o ciclo com Qwen e Tavily reais
  e conferir a recuperação local em outro processo. Treinamento suspenso.
- Novos diálogos orgânicos reprovaram continuidade, correções, páginas
  fornecidas, homônimos e texto longo. Corrigidos encaminhamento para
  verificação, qualificação de entidades, pesquisa limitada de páginas
  exatas e reuso de recomendações verificadas. 1.115 regressões passaram;
  falta validação real de títulos alternativos e diálogos inéditos.
- Reteste real de 10h26: página oficial e recuperação de Python
  aprovadas; lote inicial e contestação de Python reprovados antes
  da pesquisa, Linux ausente. Corrigidas rejeições de planos por elipse
  e rótulo conhecido, retomada nominal de plano não resolvido, tamanho
  do prompt contextual e isolamento da regressão Windows. Repetir a
  validação real e examinar os novos motivos de rejeição; treinamento
  continua bloqueado. Painel SINAPSE permanece planejado.
- Validação de 09h43 reprovada parcialmente. Python aprendido, revalidado
  e recuperado sem histórico, modelo ou rede. Linux sem confirmação semântica
  e página oficial sem trecho elegível. Seleção de frases e referências
  revisada; repetir validação de campo. Treinamento permanece suspenso.
- Validações de 09h21 e 09h37 reprovadas. Python aprendido e revalidado
  às 09h37, depois suspenso por página sem resultados. Linux sem segunda
  evidência elegível. Corrigidos tratamento de ausência, seleção e leitura
  da página cadastrada. Pendente repetir com Qwen e Tavily reais e confirmar
  recuperação dos dois fatos em outro processo. Treinamento bloqueado.
- Validador de campo disponível em scripts/validate_learning_live.py.
  Conferir o JSON da execução real no Windows antes de aprovar a P04.
  Procedimento e limites em docs/P04_LEARNING_AUDIT.md.
- Integridade do aprendizado aberto revisada em 20/12. Referências por frase,
  recuperação de perguntas explícitas pela chave gravada, rechecagem por
  página de um item do lote e correção de resposta unitária em lista. Pendente
  validação orgânica da seleção de frases com o Qwen instalado.
- Reteste prioritário do chat 130 após as correções de 20/12. Conferir
  página oficial exata, correção seletiva e leitura em outro chat após
  reinício. Exigir evento aceito, fato verificado e recuperação sem busca.
  Conferir por item os motivos de recusa no log. Ver P04_LEARNING_AUDIT.md.
- Aprendizado: consultar SINAPSE, pesquisar somente se necessário e permitido,
  validar, consolidar e reutilizar offline. Não criar outro banco de conhecimento
  nem alterar pesos do Qwen; aproveitar governança, índices e publicação existentes.
  Python controla decisões determinísticas; Qwen interpreta quando necessário.
- Corrigir a integração da autocorreção (primeiro trabalho da retomada,
  dentro da prioridade 2, aprovado pelo proprietário): conectar a detecção
  de contestação à resposta anterior e à identificação do fato, consultar
  SINAPSE, investigar com fontes pertinentes quando permitido, validar,
  corrigir, persistir e recuperar o resultado. Remover exclusões indevidas
  de correções e URLs indicadas do fluxo de aprendizado, preservando
  privacidade e evidência. Ampliar relações verificáveis e consultas
  semânticas além dos quatro tipos atuais. Revisar a espera obrigatória de
  outro dia para corrigir fatos contestados quando já houver evidência
  suficiente e independente. Consultar conhecimento local pertinente
  antes da pesquisa e comprovar sua aplicação pelo Qwen. Repetir os
  casos manuais nos modos Local e Híbrido, incluindo reinício e comparação
  de registros SQLite. Usar as melhorias de pesquisa e o painel SINAPSE
  como apoio à verificação desse ciclo. Diagnóstico detalhado na auditoria.
  Implementação inicial do ciclo de contestação concluída: revalidação
  fresca de fato público reconhecido, correção no mesmo dia mediante
  evidências, histórico e recuperação entre chats nos modos Local e
  Híbrido; autoria de software, estúdio de animação e fatos municipais
  delimitados foram acrescentados. Preferência explícita de cinco linhas,
  URL municipal indicada e seleção de fontes ajustadas. Validação real
  com Qwen/Tavily, cobertura semântica ampla, demais relações e painel
  permanecem pendentes. Ver auditoria.
- Paridade de aprendizado e recuperação nos modos Local e Híbrido
  (requisito reafirmado pelo proprietário em 20/12/2026): ambos, com
  SINAPSE ativada e modelo local, devem identificar, classificar, consultar,
  recuperar e aplicar conhecimentos persistidos. O Híbrido deve consultar
  a SINAPSE primeiro e pesquisar apenas quando necessário e permitido,
  verificar, corrigir e atualizar com evidências e persistir resultados
  válidos para uso em ambos os modos. O Local não acessa a Internet:
  aproveita evidências locais, não confirma fatos novos sem suporte e
  informa limitações. A mudança de modo não deve invalidar nem duplicar
  conhecimento. Testar os dois modos e a transição após reinício; não
  considerar aprovação offline suficiente para aprovar o Híbrido.
- Validação seletiva: fonte oficial competente pode bastar para sua própria
  informação; reproduções da mesma origem não são evidências independentes.
  Deduplicar antes de pesquisar, não reaprender respostas geradas, impedir
  contaminação por conteúdo externo, preservar versões e atomicidade, limitar
  tentativas e usar revalidação sob demanda (sem varreduras periódicas).
  Reutilizar Tavily e YouTube quando permitidos; avaliar alternativas gratuitas.
- Pesquisa e seleção de fontes (melhorias aprovadas para avaliação em
  20/12/2026): simplificar e testar a formulação das consultas e o
  ranqueamento; preferir fontes pertinentes em português, principalmente
  oficiais, quando disponíveis, sem excluir fontes estrangeiras
  competentes. Evitar termos adicionais em inglês sem necessidade e
  apresentar páginas legíveis, não endpoints que retornam JSON/código.
  Preservar critérios de verificação, independência, deduplicação,
  orçamento de consultas e privacidade. Investigar primeiro a resposta
  do provedor e a seleção local; medir qualidade, latência e consumo
  antes/depois. Integrar à prioridade 2, sem alterar a ordem aprovada.
- Painel de auditoria da SINAPSE (aprovado em 20/12/2026; planejado):
  visualizar conhecimentos registrados por categoria/subcategoria, assunto,
  valor, fontes, data de verificação, validade e estado de confiança
  conforme os metadados disponíveis; histórico de correções e contestações;
  recuperar evidências de uso em novas conversas, distinguindo resposta
  direta da SINAPSE, contexto entregue ao Qwen e pesquisa externa.
  Não atribuir aprendizado a uma resposta correta sem persistência e
  recuperação observáveis. Proposta inicial: leitura local, filtros,
  paginação e atualização sob demanda, usando o SQLite existente e
  telemetria mínima sem conteúdo privado, sem pesquisa automática nem
  custos adicionais de inferência. Excluir dados pessoais e memória
  privada do painel de conhecimento geral. Planejar cobertura e
  instrumentação faltantes como apoio à prioridade 2 e à validação
  integrada, sem alterar a ordem aprovada. Nenhuma implementação iniciada.
- Abastecimento inicial da SINAPSE (aprovado em 20/12/2026): somente após
  consolidar e validar o mecanismo de aprendizado, utilizar o próprio
  pipeline para importar progressivamente conhecimentos públicos prévios,
  reutilizáveis e validados de fontes confiáveis. Priorizar ciências,
  matemática, tecnologia, história, geografia, língua portuguesa e
  entretenimento, expandindo para as demais categorias aprovadas.
  Deduplicar contra os pacotes existentes, preservar origem, validade e
  histórico; recusar itens sem comprovação e dados pessoais. Limitar
  tamanho, processamento e cotas, permitir uso offline e não introduzir
  banco físico, treinamento do modelo, serviços pagos ou coleta em massa.
  Nenhuma importação iniciada; esta etapa não altera a ordem P04.
- Memória pessoal: separação provisória do conhecimento geral. Preferências
  explícitas permitidas e projetos particulares ficam privados; personalização
  inferida fica para o futuro. Documentos pessoais, endereços, telefones,
  e-mails, credenciais e dados bancários sensíveis somente em contexto
  temporário; impedir persistência em histórico, logs, caches e aprendizado,
  e transmissão automática a serviços externos. Proteções parciais no chat e nas avaliações. Cobertura global e validação ainda pendentes.
- Manter 4096 tokens, 16 GB RAM, 8 GB VRAM, 40 GB totais, portabilidade,
  funcionamento offline e ausência de serviços pagos. CI permanece conforme
  o estado existente; não executar bateria de 10 mil testes. Banco oficial
  no GitHub, treinamento e personalização adaptativa ficam adiados.
- Revisão futura das avaliações (solicitação de 20/12/2026, não prioritária):
  simplificar a interface para somente **Útil / Não útil**, sem comentários
  ou categorização exigidos do usuário. O sistema deverá diagnosticar e
  verificar a resposta avaliada, sem tratar voto como prova factual nem
  iniciar inferência/pesquisa indiscriminada. Revisar o fluxo de avaliações
  após consolidar o aprendizado; preservar os dados existentes até a
  auditoria/migração explícita. Nenhuma alteração de avaliação nesta etapa.
- Não alterar a ordem sem aprovação do proprietário. Validar com Qwen real
  antes de declarar qualidade integrada comprovada.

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

## Integração e viabilidade de ajuste fino (17/12/2026)

A AlexIA é um único assistente. Qwen interpreta e redige, SINAPSE fornece conhecimento e verificações, ferramentas fornecem dados locais, memória e avaliações orientam o comportamento. Respostas determinísticas completas (por exemplo, data, hora, cálculos inequívocos) podem dispensar inferência. Para tarefas de interpretação, a resposta deve integrar evidências e contexto, sem apresentar uma personalidade separada.

Auditoria: a consulta SINAPSE é atualmente excluída em continuidades, pesquisa externa e revisão do código original; a montagem do prompt pode descartar evidência local integralmente para preservar o histórico e fontes externas. A nota preparada não demonstra que foi enviada ou seguida. Uma revisão estática posterior não preservava a evidência local: a mesma evidência passa a ser oferecida nessa revisão, sujeita ao orçamento existente. O feedback registra orientações enviadas na geração aceita, mas os votos avaliam a resposta inteira, não a contribuição causal de cada mecanismo. Não há validação semântica universal. Antes de mudar o roteamento, comparar casos pareados e medir a passagem de evidências, a relevância da retomada e a correção final; impedir que cálculos de perguntas anteriores sejam certificados para uma nova solicitação. Não tornar o Qwen obrigatório em consultas determinísticas, nem introduzir uma segunda inferência universal.

Treinamento: [relatório Qwen3](https://arxiv.org/abs/2505.09388), [guia Qwen/Unsloth](https://qwen.readthedocs.io/en/latest/training/unsloth.html), [QLoRA](https://proceedings.neurips.cc/paper_files/paper/2023/hash/1feb87871436031bdc0f2beaa62a049b-Abstract.html), [PEFT](https://huggingface.co/docs/peft/main/developer_guides/quantization), [requisitos Unsloth](https://unsloth.ai/docs/get-started/fine-tuning-for-beginners/unsloth-requirements), [Colab](https://research.google.com/colaboratory/faq.html), [conversão LoRA GGUF](https://github.com/ggml-org/llama.cpp/blob/master/convert_lora_to_gguf.py). QLoRA/SFT é hipótese experimental para adaptar comportamento, não para gravar data/hora, fatos mutáveis ou substituir verificadores. Usar Qwen3-8B original compatível e preservar GGUF de produção. Unsloth lista mínimos genéricos de 6 GB (QLoRA 8B) e 22 GB (LoRA 16 bits 8B); 8 GB da RTX 3070 Ti não garantem treinamento estável. Colab gratuito tem disponibilidade variável. Nenhum treinamento, instalação ou envio de dados foi feito. Antes de aprovar: corpus sintético revisado com casos de evidência, abstinência, continuidade, português e uso de ferramentas, preservação de capacidades gerais e ambos os modos de raciocínio; separar treino, validação e teste por famílias de perguntas. Comparar modelo original e adaptado na mesma arquitetura, quantização e configuração com casos inéditos, medir qualidade, regressões e recursos. Manter adaptador opcional e reversível, converter para GGUF e validar a compatibilidade do runtime local; não incorporar ferramentas de treinamento na distribuição nem usar conversas privadas sem autorização. **Posição na fila (decisão do usuário):** estudo de viabilidade e eventual ajuste fino são pendência futura, após concluir as correções e as implementações já planejadas; não antecipar treinamento. Preservar a etapa final de otimização de desempenho. Ganhos a investigar: adesão às diretrizes, fluência, uso de evidência, precisão, abstenção e continuidade. Riscos: sobreajuste, perda de capacidades gerais (inclusive com LoRA, [Scaling Laws for Forgetting](https://arxiv.org/abs/2401.05605)), viés, degradação dos modos de raciocínio, incompatibilidade após conversão/quantização, estouro de VRAM e interrupção de sessões gratuitas. Mitigar com treino incremental em checkpoints, dados diversificados e revisados, conjunto de teste por famílias independentes, teste A/B com configurações equivalentes, monitoramento de memória e reversão para o modelo original. Primeiro comprovar viabilidade em ensaio pequeno; somente ampliar a intensidade se o ganho marginal compensar recursos e não provocar regressões relevantes. Não há previsão confiável de duração, ganho percentual ou consumo sem medir. Treinamento não corrige defeitos de roteamento, relógio ou persistência. Não iniciar treinamento nem mudar o modelo em produção nesta fase.

## Validação manual de 32 mensagens (17/12/2026)

As três saudações não retomaram assuntos antigos. A pergunta de continuidade sobre instalar um dos SSDs SATA/NVMe recuperou indevidamente a ordenação de listas Python. A consulta de data disparou pesquisa externa; a consulta de hora respondeu 14h35, quando o usuário informou que o horário correto era 08h48 de 17/12/2026. Corrigidos o reconhecimento de referências pronominais a opções anteriores e o encaminhamento de pedidos isolados de data/hora ao relógio civil local do computador. Não inferir fuso remoto nem garantir sincronização do relógio. Testes simulam uma data/hora fixa para verificar a origem da informação, não a precisão do relógio físico.

A duplicação de avisos de validação foi reproduzida ao anexar a nota de sucesso de uma resposta anterior a uma nova resposta. A anotação agora remove as notas finais de sucesso reconhecidas fora de blocos de código antes de emitir o diagnóstico atual. Isso não demonstra que essa foi a única causa da duplicação observada na interface. A referência SQLite existente explica que strings vazias são não nulas; o especialista confere a contagem 4/3 com uma consulta fixa em memória, incluindo `NULL`, duplicatas e texto vazio. Um controle confirma que `IN (..., NULL)` não seleciona a linha nula. Fontes: [agregações SQLite](https://www.sqlite.org/lang_aggfunc.html) e [expressões SQLite](https://www.sqlite.org/lang_expr.html). O prompt geral e o de explicações foram refinados para conferir unidades e consistência dos exemplos, sem geração adicional. A melhoria de respostas reais ainda exige nova avaliação. Pendências: erros de magnetismo (geodínamo no núcleo externo líquido, orientação pelo campo local, [USGS](https://www.usgs.gov/programs/geomagnetism/introduction-geomagnetism)), dispersão da luz (vermelho tem comprimento de onda maior que violeta, [NASA](https://science.nasa.gov/ems/09_visiblelight/)), generalizações sobre SSDs e demais refinamentos de linguagem. Manter os nichos planejados e não criar regras individuais para toda pergunta errada. Distinguir erros da geração do Qwen de defeitos reproduzíveis da aplicação. Não acrescentar respostas fixas para perguntas gerais nem ampliar nichos antes da avaliação prevista.

## Bateria de 100 mensagens (17/12/2026)

O corpus `scripts/quality_cases.py` estabelece dez conversas com dez mensagens únicas em cada uma: três blocos temáticos de três perguntas, seguidos de saudação ou retomada. Inclui perguntas de controle, dados insuficientes, restrição de pesquisa, identidade e cálculos. As referências esperadas são critérios de revisão, não respostas fornecidas ao Qwen.

A suíte `tests/test_quality_corpus.py` exercita a rota de mensagens, SQLite temporário, memória incremental, feedback fictício, SINAPSE real, encaminhamento e ausência de pesquisa no modo local. Confere origem esperada, persistência, continuidade, isolamento de saudações e doze respostas determinísticas. Para o provedor neural, usa resposta simulada: não mede a precisão do Qwen, nem a qualidade das explicações, nem prova a eficácia do aprendizado. A primeira rodada percorreu 100 casos; a única falha foi uma asserção que exigia `**3**` em vez de `**3 linhas**` e foi ajustada sem alterar o resultado esperado. A confirmação semântica será feita em 30 perguntas manuais com o modelo instalado, em conversa separada. Não adicionar dependências nem baixar modelos na CI. Referência: [OpenAI — Evaluation best practices](https://developers.openai.com/api/docs/guides/evaluation-best-practices).

## Revisão integrada e prevenção de regressões (17/12/2026)

A AlexIA deve evoluir como um único assistente. Os recursos são complementares e acionados apenas quando úteis; não criar um segundo modelo, uma segunda inferência obrigatória ou uma regra fixa para cada erro. Preservar os 40 GB totais, 18 GB de margem e a reserva flexível de 20%, sem ampliar a janela ou trocar o modelo por hipótese.

| Prioridade | Etapa | Critério de aceitação |
| --- | --- | --- |
| 1 | Integração SINAPSE, Qwen, memória e avaliações | Distinguir evidência preparada, efetivamente enviada e utilizada corretamente; medir omissões, continuidades, conflitos e latência. |
| 2 | Revalidar correções das 32 mensagens e qualidade geral | Reutilizar a regressão de 100 mensagens e avaliar casos inéditos com o Qwen real. Preservar saudações, relógio local, contexto, cálculos, privacidade e persistência. |
| 3 | Implementações já planejadas | Manter os nichos Windows/informática e física, pesquisa/histórico, executor Python seguro e demais itens no escopo existente; não antecipar por conveniência. |
| 4 | Atualizações incrementais em Update | Verificar pacote, versão, integridade, aprovação, backup, aplicação e rollback; preservar dados, modelo, runtime e preferências. Não executar pacotes não autenticados. |
| 5 | Iniciador executável Windows com identidade AlexIA | Substituir os BAT de uso cotidiano somente após reproduzir instalação/migração, modo offline, reutilização de processos, abertura, encerramento e erros; sem caminhos absolutos, privilégios desnecessários ou perda de portabilidade. Manter scripts internos úteis e fallback até aprovação. |
| 6 | Viabilidade de QLoRA e eventual treinamento | Após correções e implementações já planejadas; comparar modelo original e adaptado; não substituir o original nem iniciar treinamento nesta fase. |
| 7 | Otimização global | Medir tempo frio/quente, RAM, VRAM, armazenamento e portabilidade no hardware de referência. Toda etapa anterior também deve evitar regressões relevantes. |

A primeira alteração desta revisão registra no provedor local se o bloco de evidências SINAPSE chegou ao prompt da geração aceita, inclusive após recuperação, sem registrar seu texto nem o das mensagens. O teste cobre entrega e descarte por orçamento. O registro demonstra passagem de dados, não comprova que o modelo seguiu a evidência. A consulta em continuidades e a prioridade de descarte continuam inalteradas até comparação controlada. Avaliar isoladamente os componentes (inclusive SINAPSE/feedback em quatro combinações) e o fluxo completo com os dois ligados. Não usar os testes simulados como medida de acurácia do Qwen.

Referências metodológicas: [Anthropic, engenharia de contexto](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents), [OpenAI, avaliações contínuas](https://developers.openai.com/api/docs/guides/evaluation-best-practices), [Liu et al., Lost in the Middle, TACL 2024](https://aclanthology.org/2024.tacl-1.9/). Não dependem de integrar serviços pagos ou SDKs externos.

### Ensaio integrado de qualidade (SINAPSE × avaliações)

`scripts/validate_answers.py --integration` compara as quatro combinações ligado/desligado de SINAPSE e aprendizado pelo backend real, usando seis casos (24 respostas), uma semente solicitada por caso, conversas independentes, histórico fixo nos dois casos de continuidade, banco temporário e avaliações fictícias. Inclui cálculo direto, referências especializadas, continuidade após mudança de assunto e controle fora dos nichos. A ordem das condições é rotacionada para reduzir viés de cache. O relatório local contém critérios prévios, respostas e chave ao final; distingue evidência preparada, enviada/omitida na geração concluída e ausência de inferência. Quando houver mais de uma geração, não atribui automaticamente a última à resposta persistida. Não registra prompts integrais nem lê o histórico real. A duração inclui o fluxo de mensagem, não é benchmark isolado de inferência. Sem alteração do modelo, configuração real, dependências ou política de contexto.

Teste de integração com HTTP do modelo simulado confere condições, sementes, histórico relevante, passagem de evidência e descarte forçado pelo orçamento; não comprova qualidade textual do Qwen. A comparação com o modelo instalado continua pendente. Usar os resultados para decidir se a seleção/prioridade das evidências precisa mudar, em vez de expandir automaticamente a janela. Referências: [NIST — Full factorial designs](https://itl.nist.gov/div898/handbook/pri/section3/pri333.htm), [Anthropic — Effective context engineering](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents). Amostra exploratória, sem garantia de causalidade geral ou avaliação cega completa (respostas diretas podem expor a condição).

### Bateria de 1.000 mensagens e correção de verificadores (17/12/2026)

`tests/test_sinapse_scale.py` executa 100 conversas de dez mensagens, com 1.000 textos distintos e dez famílias de 100 casos. Inclui 700 respostas determinísticas com critérios numéricos/textuais independentes, 200 controles SQLite e 100 controles fora dos nichos. Exercita rota real, SINAPSE, memória/feedback fictício, persistência e integridade de SQLite; o provedor neural é simulado nos 300 casos encaminhados a ele. Sem rede, sem modelo baixado na CI, sem leitura do banco pessoal. Trata-se de regressão dirigida, com famílias correlacionadas, não de uma amostra representativa da inteligência geral.

- Antes da correção ([CI 50052012937](https://github.com/RaimundoAlexandre/AlexIA/actions/runs/50052012937)): 806/1.000 aprovados; 100 falhas de preservação de identificadores acentuados e 94 de identificadores especiais/palavras-chave SQLite. São manifestações de dois defeitos, não 194 causas independentes.
- Após a correção ([CI 50052127315](https://github.com/RaimundoAlexandre/AlexIA/actions/runs/50052127315)): 1.000/1.000 aprovados; suíte geral 508 testes aprovada e job Windows aprovado. Os 700 casos determinísticos continuam usando o especialista. Os controles encaminham ao modelo sem certificar resultados que dependem do esquema; as referências SQLite continuam disponíveis para a geração.
- Alterações: preservar a pergunta original antes da verificação; não interpretar como coluna genérica uma palavra-chave, constante, alias de ROWID ou identificador cuja grafia foi alterada pela normalização. A lista conservadora de palavras-chave não afirma que todas sejam inválidas em qualquer contexto. Não executar identificadores do usuário como SQL. `COUNT(NULL)` continua tratado separadamente. Sem alteração do modelo, janela, dependências, política de pesquisa ou estrutura dos índices.
- Referências: [SQLite — agregações](https://www.sqlite.org/lang_aggfunc.html), [palavras-chave](https://www.sqlite.org/lang_keywords.html), [ROWID](https://www.sqlite.org/rowidtable.html), [OpenAI — avaliação contínua](https://developers.openai.com/api/docs/guides/evaluation-best-practices).
- Pendência: avaliar semanticamente as respostas encaminhadas ao Qwen e o efeito conjunto de SINAPSE/feedback, incluindo continuidades e descarte de contexto. Não interpretar encaminhamento seguro como prova de correção do texto gerado, nem ampliar regras/nichos antes de medir benefício.

### Revisão após 100 respostas reais — integração e lógica (17/12/2026)

A avaliação manual anterior classificou 54 respostas integralmente corretas, 27 parciais, 17 reprovadas e duas pendentes de confirmação. Sete respostas exibiram o indicador SINAPSE e foram aprovadas; isso não prova causalidade nem cobertura universal. Não confundir as taxas com os 10.000 casos de regressão com provedor neural simulado.

- Corrigidos encaminhamentos de comparações conceituais, identificação do modelo na segunda pessoa e pedidos de RAM/VRAM disponível. Preservadas consultas explicitamente solicitadas e históricas reconhecidas. Retomadas como explicação do resultado e comparação com a última operação priorizam o turno pertinente.
- SINAPSE pode herdar um domínio explicitamente estabelecido nas duas perguntas consecutivas anteriores, exclusivamente quando uma operação técnica da pergunta atual permite associação inequívoca. A seleção temática do histórico não comprova adjacência; consultar as duas perguntas realmente anteriores no SQLite apenas quando houver candidato. Não copiar argumentos, números ou afirmações do modelo anterior, não certificar uma operação contextual como cálculo independente. Excluir linguagens concorrentes e Git; não alterar a pergunta original, orçamento de evidência ou configuração do modelo.
- Memória estruturada: evitar promover perguntas, menções e hipóteses a decisões confirmadas; não inventar HTML/CSS quando o usuário selecionou apenas JavaScript. Revalidar registros confirmados de origem usuário pela mensagem original quando identificada, sem excluir histórico, votos ou registros anteriores. A extração permanece conservadora e restrita a padrões existentes; mensagens mistas podem exigir recuperação literal. Não representa memória semântica geral nem resolve toda correção de projeto fictício.
- CI [50065130060](https://github.com/RaimundoAlexandre/AlexIA/actions/runs/50065130060): 514 testes gerais aprovados, 10.000/10.000 casos de robustez aprovados, Windows aprovado; inclui os novos testes de encaminhamento e SINAPSE contextual. A revalidação posterior da memória é uma etapa separada ([50065788468](https://github.com/RaimundoAlexandre/AlexIA/actions/runs/50065788468)). Não declarar ganhos semânticos até nova execução com o Qwen real.
- Nichos futuros: manter Windows/informática cotidiana e física cotidiana como primeiras expansões planejadas, conforme erros observados. Investigar ampliação de referências existentes em Python, SQLite, JavaScript e unidades antes de introduzir outros especialistas. Biologia, química, geografia e música são candidatos condicionados a necessidade observada, fontes confiáveis e benefício medido, não um compromisso de implementação imediata.

**Critério de encerramento antes de avançar:** revisar fluxos de classificação, contexto, evidências, memória, avaliações, verificação, pesquisa, concorrência, persistência, segurança, inicialização/encerramento e portabilidade. Identificar defeitos de lógica reproduzíveis, corrigir com regressões específicas e preservar funcionalidades já aprovadas. Distinguir defeitos da aplicação, limitações do modelo e funcionalidades não implementadas. Continuam pendentes a verificação semântica, erros factuais e contradições, exemplos de código, pesquisa externa e qualidade real do Qwen; não iniciar treinamento, novos nichos ou otimização geral por conveniência antes de concluir as correções prioritárias. Não presumir aprovação de uma auditoria integral pela passagem dos testes simulados.

### Revalidação da memória e próxima avaliação manual (17/12/2026)

A regressão no benchmark de memória da CI 50065788468 foi causada pela rejeição de uma declaração afirmativa de planejamento futuro ("O back-end da aplicação será desenvolvido em Python e usará SQLite."). A regra foi corrigida, preservando a distinção entre declaração e pergunta; o benchmark original foi mantido e um teste específico foi acrescentado.

CI [50066243481](https://github.com/RaimundoAlexandre/AlexIA/actions/runs/50066243481), revisão 3b3438132fdd6ca89b572d8ebb9d1d91fcd160ad: 517 testes gerais aprovados, 10.000/10.000 casos de robustez (9.760 textos distintos), 1.000/1.000 casos de escala SINAPSE, benchmark de pipeline aprovado, Windows e interface Chromium aprovados. Laboratório WASI não executado; avisos de descontinuação do Node.js/punycode não resolvidos nesta etapa. Nenhuma dessas métricas substitui avaliação semântica do Qwen real.

Próxima validação solicitada: 50 mensagens manuais em cinco blocos temáticos, incluindo memória explícita e hipóteses, correções de projeto fictício, retomada após reinicialização, SINAPSE em continuidade, unidades e incerteza, identidade/telemetria, comparação conceitual em modo híbrido e pesquisa externa. Preservar a ordem dos turnos, registrar modo e revisão instalados, copiar respostas e fontes e distinguir testes extras. Uma conversa antiga com falsa confirmação só pode ser reavaliada manualmente se ainda existir; a regressão automatizada já exercita um registro legado controlado sem apagar dados. Não exigir manipulação do banco pessoal. A aprovação da CI permite iniciar a avaliação manual, mas não encerra a auditoria geral nem prova eficácia de aprendizado/qualidade neural.

### Revisão de avaliações e pesquisa adaptativa (17/12/2026)

Diretriz do usuário: não exigir que quem desconhece um assunto forneça a resposta correta para avaliar negativamente. Separar satisfação, diagnóstico, evidência factual e aprendizado; manter comentário e categoria opcionais, incluindo "Não sei identificar o problema". O backend já aceita comentário vazio e categoria padrão other (FeedbackInput); record_feedback_learning preserva votos, converte motivos reconhecidos em orientações e exige suporte para ativação. Voto genérico sozinho não identifica a causa. Revisar a experiência da interface e o mecanismo de promoção das orientações, sem confundir aprovação da resposta com sua veracidade.

Proposta para avaliação após a rodada manual: registrar voto e origem da resposta; permitir revisão solicitada sem obrigar explicação; usar verificadores determinísticos, referências SINAPSE e dados locais quando pertinentes, e pesquisa externa somente quando autorizada pelo modo e pela política de privacidade. Se a evidência for insuficiente, marcar como inconclusivo; não inventar correção nem alterar fatos/pesos do Qwen. Registrar revisão, evidência, versão e resultado separadamente; prevenir reforço de erros e repetições; manter correções voluntárias, reversibilidade e persistência independente do chat conforme política existente. Não iniciar inferência adicional a cada voto nem transmitir dados privados automaticamente. Medir taxa de correção verificada, reincidência, promoções falsas, latência e uso de recursos; comparar casos inéditos e controles positivos/negativos. Aprendizado comportamental não equivale a atualização dos pesos.

Pesquisa: a auditoria de routes.py confirma que as rotas de pesquisa são decididas antes de consultar SINAPSE; quando a pesquisa produz metadados, a consulta SINAPSE fica excluída no fluxo atual. question_analyzer.py ainda usa marcadores de fatos objetivos (datas, autoria, história, comparações explícitas) como gatilhos. Investigar decisão adaptativa de recuperação, distinguindo pesquisa explícita, dados atuais/remotos, fatos estáveis, consultas ao ambiente local, lacunas de evidência e proibição de rede. Priorizar recursos locais adequados; não realizar pesquisa automática apenas por palavras-chave nem confiar em autoconfiança verbal do modelo como probabilidade calibrada. Pesquisa explícita autorizada e informação necessariamente atual podem ir diretamente à ferramenta para evitar duas inferências. Se pesquisa implícita falhar, considerar resposta local delimitada com aviso e sem fontes inventadas quando a tarefa permitir; não afirmar dados atuais ou fatos que dependam de verificação ausente. Quando faltar um dado que só o usuário possui, pedir esclarecimento em vez de pesquisar. Não enviar histórico, arquivos ou dados privados sem consentimento.

Avaliar por casos pareados: necessidade de pesquisa, pesquisa desnecessária, omissão de pesquisa necessária, qualidade e cobertura de fontes, factualidade, privacidade, tempo e tokens. Preservar modo Local e proibições explícitas. Preferir uma geração normal e reavaliar apenas casos em que o benefício esperado justifique o custo; não introduzir segunda inferência universal, modelos adicionais ou dependências por hipótese. Referências: [OpenAI — feedback e dados](https://help.openai.com/en/articles/5722486-how-your-data-is-used-to-improve-model-performance), [Anthropic — routing](https://www.anthropic.com/research/building-effective-agents), [ACL 2025 — Adaptive Retrieval Without Self-Knowledge?](https://aclanthology.org/2025.acl-long.319/), [EMNLP 2023 — Active Retrieval Augmented Generation](https://aclanthology.org/2023.emnlp-main.495/). São referências metodológicas, não funcionalidades integradas.

Manter a revisão de produção aprovada em 3b3438132fdd6ca89b572d8ebb9d1d91fcd160ad durante a bateria manual de 50 perguntas e extras; registrar esta proposta sem alterar comportamento nessa rodada. Implementar e validar separadamente após análise dos resultados, sem antecipar treinamento ou novos nichos.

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
- AppContainer: compilação aprovada; o controle positivo do próprio laboratório retornou 99 (jobs 154041425507 e 154041461581), antes de comprovar a negação do contêiner. Experimento inconclusivo, não aprovado. Preservar `experiments/archive/appcontainer_lab.cpp` e histórico; retirar sua compilação/execução do pipeline ativo por mudança de arquitetura, não considerar a falha corrigida. Job Objects continuam como referência de limites de recursos.
- Candidato WASI: wasi-python 0.1.8 (beta, publicado 12/12/2026, Apache-2.0, wheel 129,4 MB) e Wasmtime 51.0.0. Testes fixos opcionais no Windows/Python 3.15, em requirements-wasi-lab.txt, sem adicionar dependências ao ambiente principal. CPython 3.15 compilado para WebAssembly, com bibliotecas pré-integradas, não compatibilidade irrestrita com CPython nativo. Sem raiz do guest, grants, mounts, callbacks, cache em disco ou ferramentas do host. Limites experimentais: 256 MiB de memória linear, 10 s para execução, 16 KiB por saída. Não são limite total de RSS ou tempo de compilação. Testar cálculos, biblioteca padrão, NumPy/Pandas/Pillow, exceções, isolamento de arquivos/ambiente, módulos de rede/processos, limites e independência de chamadas.
- A versão candidata é recente e deve passar por auditoria de cadeia de suprimentos, licenças transitivas, segurança e desempenho antes de qualquer adoção. Não ativar execução automática na aplicação. Comparar a cobertura real com o Monty, tamanho instalado e tempo de inicialização; preferir uma única alternativa adequada ao escopo. 
- Referências: https://pypi.org/project/wasi-python/0.1.8/ ; https://pypi.org/project/wasmtime/51.0.0/ ; https://docs.wasmtime.dev/security.html ; https://claygendron.github.io/wasi-python/reference/python-api/ ; https://claygendron.github.io/wasi-python/reference/packages/ ; https://pydantic.dev/docs/monty/limitations/ .

### Benchmark WASI ampliado
- Testes fixos 10/10 aprovados no Windows/Python 3.15 (runs 49975972841 e 49975979076). Primeira execução observada 106.685,1 ms, seguintes simples aproximadamente 34–81 ms e caso científico 1.749,9 ms. Não atribuir todo o custo inicial à compilação sem instrumentação.
- scripts/benchmark_wasi_execution_lab.py mede três processos Python independentes, cada qual com uma chamada inicial, 30 cálculos e cinco execuções com NumPy, Pandas e Pillow (108 chamadas verificadas ao todo). Cronometra importação, primeira chamada, chamadas subsequentes, primeira/importações científicas, duração completa do processo; amostra RSS a cada 50 ms a partir do processo pai, registra pico de working set Windows quando disponível, RSS após carga e dois segundos ocioso, CPU acumulada, tamanho instalado dos dois pacotes de execução e processos remanescentes. Limite externo de seis minutos por processo; sem cache compilado em disco, sem arquivos do usuário, sem rede nem código externo.
- Separar primeira chamada de cada processo das chamadas seguintes; P95 de apenas três inícios é o máximo, não estimativa robusta. Reinício de processo não equivale a reinício do sistema. O limite de memória linear não limita a compilação ou RSS total. Não extrapolar CI para PC com Qwen carregado. Não habilitar o executor até selecionar arquitetura adequada.

## Expansão SINAPSE — Windows e informática cotidiana (17/12/2026)
- Branch independente baseada no commit a81de26b1f5af5a71b53ba031af5883e647b04a1, aprovado localmente em 534 testes. Reformulação binária de avaliações preservada na branch própria, sem mesclagem nesta etapa.
- Novo pacote Windows: atalhos, extensões de arquivos, FAT32/exFAT/NTFS, ejeção segura, reinício e Inicialização Rápida, paginação e otimização de volumes. Hardware recebe referência de compatibilidade M.2/SATA/NVMe. Fontes oficiais Microsoft e documentação técnica Kingston, registradas por item.
- Combinações de pistas conservadoras em português; consulta por índice local, no máximo duas referências e 750 caracteres. Sem nova inferência, execução de comandos, acesso à configuração real ou novos pesos. Omissões são preferíveis a fornecer evidência de outro assunto.
- Critérios: seleção correta em nove perguntas positivas, abstenção em onze controles negativos, validade temporal, uma geração local com evidência pertinente e nenhuma pesquisa externa. Aprovação do texto do Qwen depende de avaliação real. Próxima expansão planejada: física cotidiana, após verificar a seleção de Windows.

## Diagnóstico CI e expansão de física — 17/12/2026
- CI preservada em fix/ci-diagnostics. Teste independente diagnostics/ci-clean-start, run 50103818609, tentativas 1 e 2: runner_id=0, nenhuma etapa, encerramento em segundos, logs indisponíveis. Workflow ativo; repositório privado. Verificar anotações, franquia e faturamento via interface, sem autorizar gastos. Causa específica ainda desconhecida; não tratar como aprovação de testes.
- Expansão de física baseada na branch Windows, mantendo as avaliações experimentais e a reconfiguração de CI em branches distintas. Sete notas: condensação, sensação térmica por condução, mecanismos de transferência de calor, espectro visível, força do vento, polos magnéticos e corrente elétrica.
- Fontes: USGS Water Science School e OpenStax College Physics 2e, citadas individualmente. Sem modelo extra, dependência nova ou resposta determinística. Mantidos os limites de duas referências e 750 caracteres. O caso anterior de vento usado como controle negativo passa a exigir a referência pertinente; novos controles negativos preservam a abstenção. Validação local e CI ainda pendentes. Próxima etapa: pesquisa e recuperação de informações, conforme planejamento.

## Implementações sequenciais e validação pendente (17/12/2026)

| Etapa | Branch | Escopo |
| --- | --- | --- |
| Pesquisa/histórico | feature/history-search-pagination | Busca literal local por páginas de 50, cursor por ID, filtro por conversa e ajuste Unicode; pesquisa externa e política de privacidade preservadas. |
| Executor Python | feature/python-executor-integration | Integração manual experimental via WASI opcional, token de aba, limite de saída, tempo e memória linear, sem fallback nativo. Desativada por padrão; auditoria de segurança e testes no Windows ainda necessários. |
| Atualizações incrementais | feature/incremental-update | CLI offline, hash confiável fornecido pelo operador, manifesto, versões, caminhos permitidos, confirmação, backup e rollback; sem atualização automática ou assinatura digital. |
| Iniciador | feature/windows-launcher | Fonte .NET e script de publicação do EXE Windows x64; BAT preservado como fallback. Compilação, tamanho e testes reais pendentes. |
| Otimização | feature/runtime-efficiency | Cache de identidade estática do sistema e suspensão do timer de monitoramento em aba oculta; métricas dinâmicas não são congeladas. Medições integrais de Qwen, portabilidade e encerramento continuam necessárias no hardware real. |

Branches cumulativas a partir de feature/sinapse-everyday-physics, sem integrar a reformulação experimental de avaliações ou a reconfiguração da CI. Master não alterada. Não iniciar treinamento do Qwen. As etapas não equivalem a certificação de release; validar os novos contratos em cópia descartável antes de habilitar executor ou aplicar pacotes reais. Referências: https://www.sqlite.org/rowvalue.html ; https://docs.wasmtime.dev/security.html ; https://theupdateframework.io/docs/security/ ; https://learn.microsoft.com/en-us/dotnet/core/deploying/single-file/.

#### Transição do laboratório semântico v7
- [x] Preservar versão v7 aprovada no laboratório (20/20 critérios reais, commit 0b029f3c).
- [x] Integrar caminho opt-in do coordenador v7 ao backend original em branch independente; conservar 4096 tokens, regras de privacidade, modo local/híbrido e taxonomia.
- [ ] Validar integração no PC com Qwen3.5-4B e Tavily reais, corrigir regressões antes da ativação padrão.
- [ ] Unificar as projeções SINAPSE sem perda do acervo anterior; medir custo de recuperação em escala e testar conversas orgânicas, demais ferramentas e painel SINAPSE.
- [ ] Somente após aprovação, promover a integração à branch principal de desenvolvimento.
- [x] Corrigir suspensão prematura na integração v7: revisão inconclusiva preserva evento válido; correção comprovada atualiza. Regressão de recuperação offline e contestação sem evidência.
- [ ] Repetir a validação real na branch de integração com o GGUF 4B existente; distinguir revalidação comprovada de preservação inconclusiva.

- [x] Validação real da integração anterior: 6/6 critérios (relatório 022406).
- [x] Unificação gradual do acervo dinâmico: migração conservadora, transacional, deduplicação, diário original preservado e recuperação v7/FTS incremental; regressões de migração e rollback.
- [ ] Validar sétimo critério de recuperação do acervo legado em banco descartável com Qwen real; depois testar conversas orgânicas e concluir a transição das rotas residuais.
- [ ] Backup e validação do banco original antes de ativar o v7 por padrão. Não apagar tabelas legadas.

#### Promoção P04 e ativação no PC
- [x] Aprovação real da unificação no banco descartável: 7/7 critérios (relatório 024040).
- [x] Preparar promoção da integração à branch de desenvolvimento P04, sem alterar master; script de backup, ensaio e ativação local.
- [ ] Executar `scripts/activate_semantic_v7.py` na pasta original AlexIA, validar backup e migração do banco real. Manter as versões de referência até confirmação.
- [ ] Testes orgânicos Local/Híbrido, rotas residuais, painel SINAPSE e avaliação de desempenho. Treinamento e conclusão global somente após validação.

- [x] Backup real e integridade do SQLite confirmados pelo operador: 21 tabelas, 233 registros legados; nenhuma conversa ou fato aprendido no banco pré-ativação; Qwen3.5-4B ativado.
- [x] Validação real pós-ativação controlada: 7/7 critérios.
- [ ] Regressão orgânica de continuidade: contexto limitado, esclarecimentos repetidos e pesquisa não acionada. Correção generalista implementada; executar `validate_semantic_integration.py --contexto` e confirmar as novas métricas antes de declarar aprovação.

- [x] Diagnóstico de campo contextual v7-context-2: 8/12, sete critérios anteriores preservados. Implementadas retomada exata da pesquisa, resolução de atributo, equivalência literal de escopo e validação individual de trechos.
- [ ] Validar v7-context-3 no PC: 12 critérios reais; pesquisar com escopo correto, aprender atributo e recuperar o mesmo evento após reinício. Não declarar aprovação sem relatório.
- [x] Diagnóstico real v7-context-3: 5/12, interpretação contextual aprovada mas perda de cinco critérios anteriormente aprovados; simplificada seleção de provas e categorias, recuperação de categoria por escopo e busca complementar limitada; 1.237 regressões automatizadas aprovadas.
- [ ] Validar v7-context-4 com Qwen3.5-4B/Tavily reais: executar os mesmos 12 critérios juntos, sem reduzir os critérios nem alterar banco original. Tratar qualquer regressão antes de novos recursos ou treinamento.

- [x] Validação real v7-context-4 (relatório 035522): 10/12; todos os sete critérios originais e três de interpretação contextual aprovados; contestação revalidada. Preservar essa versão (commit funcional `0036f33`).
- [ ] Próxima sessão: corrigir exclusivamente a cobertura/relevância de provas em pesquisa contextual, que impediu aprendizado e recuperação do atributo. Diagnosticar busca restrita e alternativa sem elegíveis; preservar validação de fonte, rejeição de cópias, privacidade e todos os 10 critérios já aprovados. Revalidar os 12 juntos com Qwen/Tavily reais, antes de treinamento e outras funcionalidades.
- [x] Implementar v7-context-5: descoberta de fontes primárias por atribuição independente, seleção por escopo e filtragem editorial, consulta complementar focada; 1.244 regressões aprovadas.
- [ ] Validar v7-context-5 na mesma branch com Qwen3.5-4B e Tavily reais: manter os dez critérios aprovados e comprovar aprendizado e recuperação contextual. Caso a fonte não possa ser validada, não consolidar conhecimento incerto.

- [x] Diagnóstico real v7-context-5 (relatório 093347): 11/12 nominais, 10/12 efetivos; falso positivo no aprendizado de atributo e perda de escopo na recuperação após reinício.
- [x] Implementar v7-context-6: validação da relação propriedade/valor, bloqueio e reparo limitado de valores tautológicos, recuperação do escopo explícito verificado, teste de aprendizado mais rigoroso; 1.252 regressões automatizadas aprovadas.
- [ ] Validar os 12 critérios em conjunto no PC com Qwen3.5-4B/Tavily reais usando `validate_semantic_integration.py --contexto`. Não declarar aprendizado contextual aprovado até comprovar atributo correto persistido e recuperação após reinício, mantendo os dez critérios anteriores. Sem treinamento ou novos recursos antes da aprovação.

- [x] Relatório v7-context-6 (094429): 8/12; regressões no lote e contestação, aprendizado e recuperação contextual pendentes; demais oito preservados.
- [x] Implementar v7-context-7: revisão semântica única por fonte, prompts enxutos, reparo explícito de valor inválido e nova prova após fallback sem pesquisar consulta repetida. Preservar critérios de confiabilidade e limite de 4096 tokens; 1.255 regressões automatizadas aprovadas.
- [ ] Reexecutar os 12 critérios juntos com Qwen3.5-4B/Tavily reais na branch P04, verificar evidência e eventos persistidos; não aprovar resultados simulados como prova de campo.

- [x] Auditar v7-context-7 (6/12 no relatório 095315) contra v7-context-4 (10/12, `0036f33`). Duas falhas de validação impediram gravações e afetaram seis critérios. Diagnóstico completo em `P04_LEARNING_AUDIT.md`.
- [x] v7-context-8 recupera o contrato de lote da v4 e exige evidência literal por fonte em atributos com escopo. Confirmação de grafias alternativas, melhor seleção de trechos e isolamento de lotes mistos. 1.265 regressões aprovadas, incluindo os 12 critérios juntos com serviços simulados.
- [x] Preservar v7-context-8 em `11fdc14`. O teste real 100631 aprovou 10/12. A extração de outra propriedade impediu o aprendizado e a recuperação contextual.
- [x] v7-context-9 isola a extração por fonte após rejeição integral do atributo. Os dois cenários controlados passaram nos 12 critérios, com 1.272 regressões aprovadas no total.
- [x] Relatório v7-context-9 (101835): 10/12 nominais. O cadastro da entidade regrediu e a extração focalizada não foi executada após a rejeição do valor tautológico. Preservar v9 em `70bf9a7`.
- [x] v7-context-10: unificar o reparo dos atributos com escopo, exigir persistência da entidade e continuidade verificada no teste, registrar trechos públicos usados na extração contextual apenas no relatório de validação. 1.275 testes aprovados, 153 semânticos.
- [x] Relatórios reais v7-context-10 (102720 e 102938): 9/12, com persistência da entidade exigida. Evidência corroborante foi encontrada na busca alternativa, mas a reprodução literal de citações falhou. Preservar v10 em `e4d293c`.
- [x] v7-context-11: seleção de segmentos numerados por Python e revisão semântica com os originais; extração inicial, reparo e alternativa usam o mesmo contrato com escopo. Reprodução controlada dos trechos do relatório 102938 e 1.282 testes aprovados (160 semânticos).
- [ ] Validar v7-context-11 com Qwen3.5-4B e Tavily reais via `validate_semantic_integration.py --contexto`. Confirmar 12/12, persistência da entidade, atributo comprovado e mesmo evento recuperado offline.
- [x] Relatório real v7-context-11 (104211): 11/12 nominais; preservar `cfe74d2`. A entidade não foi persistida porque os IDs apoiados pelo revisor ficaram sem confirmação explícita da equivalência semântica.
- [x] v7-context-12: confirmação semântica estritamente condicionada, com os mesmos trechos numerados e a prova original; 1.284 regressões aprovadas (162 semânticas), incluindo os 12 critérios juntos em ambiente controlado.
- [ ] Validar v7-context-12 com Qwen3.5-4B/Tavily reais via `validate_semantic_integration.py --contexto`, mantendo os 11 critérios anteriormente aprovados e confirmando persistência e continuidade da entidade. Não avançar para treinamento sem validação de campo.
- [x] Relatório real v7-context-12 (105256): 11/12 nominais, sem regressão dos critérios; referência `fad21c0`. A confirmação semântica validou somente um publicador apesar de haver outro trecho corroborante no segundo.
- [x] v7-context-13: preservar a evidência confirmada e selecionar trecho novo no publicador ainda não corroborado, com prova integral e sem nova consulta nessa etapa. 1.286 regressões aprovadas (164 semânticas), 12/12 no cenário de confirmação parcial simulado.
- [ ] Validar v7-context-13 com Qwen3.5-4B/Tavily reais via `validate_semantic_integration.py --contexto`; verificar persistência da entidade e recuperação contextual, preservando os 11 critérios e os controles de confiabilidade.
- [x] Relatório real v7-context-13 (110134): 12/12 aprovados; preservar o checkpoint `f92b220`. Entidade e atributo persistidos, classificados e recuperados após reinício sem Tavily.
- [x] v7-context-14: priorizar novos trechos com menção explícita na corroboração e impedir revalidação involuntária de fatos válidos em continuações neutras. 1.290 regressões aprovadas (168 semânticas); 12/12 no cenário controlado, sem suprimir pesquisas explícitas, novos atributos ou revalidações necessárias.
- [ ] Validar v7-context-14 com Qwen3.5-4B/Tavily reais, preservando 12/12, verificando trechos escolhidos e zero pesquisas na continuação neutra quando o mesmo fato válido for selecionado. Manter v13 como referência de campo até aprovação.
- [x] Relatório real v7-context-14 (130506): 12/12 aprovados; checkpoint `79b2e7d`; trechos S1.6/S2.2, continuidade sem pesquisa, 14→12 requisições Tavily. A descrição geral permaneceu inconclusiva.
- [x] v7-context-15: reparo direcionado a fato básico compartilhado nas descrições gerais, pistas lexicais independentes sem uso como prova, verificação adicional no relatório. 1.293 regressões aprovadas (171 semânticas), 12/12 e descrição persistida em cenário controlado.
- [ ] Validar v7-context-15 com Qwen3.5-4B/Tavily reais. Exigir 12/12 e `context_overview_checks.approved=true`, preservar a precisão e zero pesquisas na continuidade neutra. Manter v14 como referência de campo.
- [x] Relatório real v7-context-15 (131621): 12/12, descrição geral significativa e persistida (evento 6); preservar checkpoint `fc4d343`. Nove requisições Tavily, nenhuma na continuidade.
- [x] v7-context-16 (somente validador): teste da descrição após reinício do servidor local em nova conversa, com mesmos valor/identidade/evento, prova inalterada e zero pesquisas/gravações; 1.294 regressões aprovadas (172 semânticas).
- [ ] Executar o validador no PC com os serviços reais e exigir os 12 critérios, `context_overview_checks.approved` e `context_overview_recall_checks.approved`. O código de produção da v15 permanece intacto.
- [x] Relatório real v7-context-16 (132252): 12/12, descrição persistida e recuperada após reinício do servidor local; mesmo evento 6, uma inferência e zero novas pesquisas/gravações. Preservar checkpoint `eaf978d`.
- [x] v7-context-17 (somente validador): bateria orgânica opcional `--contexto --ineditos` após aprovação integral da referência v16; 11 verificações independentes em quatro áreas inéditas no SQLite descartável, com contestação, lote, classificação, continuidade e recuperação offline. 1.296 regressões aprovadas (174 semânticas) com serviços simulados.
- [ ] Validar v7-context-17 com Qwen3.5-4B/Tavily reais: manter 12/12, descrição persistida/recuperada e aprovar as verificações adicionais. Auditar buscas, inferências e respostas; não confundir a amostra com a meta de 98% nos testes manuais.
- [x] Relatório real v7-context-17 (133406): 12/12, descrição persistida/recuperada, 9/11 adicionais; quatro fatos aprendidos e recuperados. Classificação cruzada incorreta de literatura em química afetou dois critérios. Preservar `c4fc892`.
- [x] v7-context-18: classificação isolada por fato, com slot e evidências próprios; primeiro passe de todos os fatos antes de repetir exclusivamente os não classificados. Sem pesquisa extra, sem regras por assunto. Diagnóstico de recuperação distingue categoria errada de evento não reutilizado. 1.297 regressões aprovadas (175 semânticas).
- [ ] Validar v7-context-18 com serviços reais (`--contexto --ineditos`): 12/12 anteriores, descrição persistida/recuperada e 11/11 inéditos, sem regressões de consulta e persistência; após aprovação, o usuário fará novos testes orgânicos.
- [x] Relatório real v7-context-18 (134810): preservar `7db35f6`. 12/12, descrição persistida e recuperada, 9/11 inéditos; dois classificadores isolados, Frankenstein em Filmes e séries e Austrália em Cidades. Recuperação correta do evento de literatura; nenhuma nova pesquisa offline.
- [x] v7-context-19: classificar por entidade/escopo/propriedade com trecho comprovado, tipo semântico antes do caminho, catálogo legível e rejeição de contradição explícita entre tipo e pasta. Validador exige também `baseline_classification_checks`, sem modificar os 12 critérios anteriores. 1.299 regressões aprovadas (177 semânticas).
- [x] Validação real v7-context-19 no PC (relatório 135922): **APROVADO** em 12/12 critérios anteriores, 11/11 inéditos, 5/5 classificações originais, descrição persistida/recuperada, zero pesquisas e gravações na recuperação. Frankenstein em Educação/Literatura e Austrália em Geografia/Países. Preservar o checkpoint de código `b3b245a`.
- [ ] Novos testes orgânicos diretamente na AlexIA pelo usuário, preservando a v19 e registrando eventuais falhas reais antes de qualquer correção. A aprovação da amostra não substitui os 100 testes manuais nem comprova a meta global de 98%.
- [x] Teste orgânico posterior à v19: registrar falhas de elipses e continuidade, prefixo de contestação, busca em lote, entidade homônima e apresentação das fontes.
- [x] v7-context-20: melhorar vínculo contextual, pistas de tipo, recuperação por atributo, consultas alternativas e apresentação concisa; preservar checkpoint v19, catálogo, validação das provas e orçamento de inferência/pesquisa. 1.303 testes Python (181 semânticos) e 63 JavaScript aprovados.
- [ ] Validar v20 no PC com Qwen3.5-4B/Tavily reais (`--contexto --ineditos`), mantendo 12/12, 11/11 e 5/5; retestar perguntas orgânicas, verificar aprendizado e recuperação pelo evento SINAPSE e conferir apresentação sem URLs duplicadas. Não declarar P04 concluída pela bateria automatizada.
- [x] Relatório real v20 (142608): 10/12, 3/5 verificações de classificação longitudinal, inéditos bloqueados; título separado indevidamente, atributo sem confirmação independente e recuperação ignorada após reinício. Preservar v19 como referência real.
- [x] v7-context-21: identidade explícita de títulos alternativos, escopo contextual, bloqueio de conversa livre para introdução factual, confirmação de atributo comum após nova evidência; restaurar prompts v19 quando as pistas novas não se aplicam e preservar apresentação v20. 1.307 testes Python aprovados (185 semânticos).
- [ ] Validar v21 com Qwen/Tavily reais (`--contexto --ineditos`) exigindo 12/12, descrição/recuperação após reinício, 11/11 adicionais e 5/5 classificações; repetir os testes orgânicos anteriores e verificar eventos. Não alterar os limites ou as regras de privacidade/validação.
- [x] Relatório real v21 (144002): 12/12 e 5/5; descrição e personalidade aprendidas, descrição recuperada com zero inferências/pesquisas. 8/11 inéditos por agradecimento que criou evento indevido e afetou continuidade/recuperação; escopo de artigo "A" observado. Preservar `72c21f6`.
- [x] v7-context-22: isolar agradecimentos inequívocos da memória factual, preservar evento/âncora, rejeitar artigos como escopo sem qualificador explícito, manter apresentação e critérios da v21. Regressão integral simulada 12/12 + 11/11 + 5/5; 1.310 testes Python (188 semânticos).
- [ ] Validar v22 com Qwen/Tavily reais (`--contexto --ineditos`): exigir 12/12, 11/11, 5/5, descrição recuperada após reinício, agradecimento sem pesquisa/escrita e mesmo evento nas recuperações. A validação orgânica e a meta dos 100 testes manuais permanecem pendentes.

- [ ] P04 v23: validar as regressões orgânicas de pesquisa, descrição, recuperação parcial e consistência local/híbrido (`--contexto --ineditos --regressoes`), sem mudar os critérios anteriores (12/11/5). Reutilizar somente evidências vigentes com nova validação; manter integridade do acervo v22 e corrigir registros antigos mediante evidência.
- [ ] Melhoria visual solicitada: compactar os cartões de fontes (preferência do usuário: cerca de 70% menores nas duas dimensões), preservando legibilidade e links. Após validação cognitiva.
- [x] Relatório real v23: 12/12, 5/5 e 9/11; confirmação de fonte insuficiente no lote, recuperação local parcial explícita; três regressões novas não executadas. Preservar `e82e78b`.
- [ ] v24: restaurar ranking por evidência, confirmação complementar por editor distinto e executar 12/11/5 + 3 regressões com Qwen/Tavily reais. Não alterar conhecimentos existentes nem reduzir os requisitos de validação.
