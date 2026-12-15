# AlexIA 0.4 — Interface, memória e avaliação de respostas

**Inteligência pessoal. Privacidade. Liberdade.**

A AlexIA 0.4 mantém a integração com o motor `llama.cpp` e o modelo `Qwen3-8B-Q4_K_M.gguf`, refinando a interface web, indicando atividades reais do processamento, permitindo avaliar respostas e reutilizando correções explícitas como orientações de qualidade nas conversas futuras. As avaliações e evidências ficam registradas localmente no SQLite.

> **Importante:** o ZIP contém o código e o instalador, mas não contém o runtime nem o modelo de aproximadamente 5,03 GB. O instalador baixa esses componentes das fontes oficiais. Até instalar o modelo e selecionar “Modelo local”, a AlexIA continua usando a resposta demonstrativa.

## Identidade e identificação do ambiente

A aplicação AlexIA foi criada por **Raimundo Alexandre**. O modelo-base é um componente separado da aplicação: o perfil padrão utiliza o arquivo `Qwen3-8B-Q4_K_M.gguf`, da família Qwen, desenvolvida pela Alibaba. A Alibaba é responsável pelo modelo Qwen, não pela criação da aplicação AlexIA.

No provedor local, a geração é enviada ao servidor `llama.cpp` pelo endereço `127.0.0.1`, que é um endereço de loopback do próprio computador. O contexto enviado ao modelo informa os caminhos configurados da pasta da aplicação e do arquivo de modelo. Isso permite responder com mais precisão sobre onde os arquivos estão armazenados e onde a geração local é solicitada.

A letra ou o caminho de uma unidade não prova se o dispositivo físico é um pendrive, HD externo ou SSD. A AlexIA deve informar o caminho que consegue verificar e declarar quando o tipo físico da mídia não estiver identificado. Também não deve afirmar que está hospedada na Alibaba Cloud sem evidência específica.

## Requisitos
- Windows 10/11 x64.
- Python 3.10 ou superior no PATH.
- Driver NVIDIA compatível com o runtime CUDA 12.4.
- Pelo menos 8 GB livres na unidade de instalação.
- Internet para baixar o runtime e o modelo.

O primeiro instalador foi preparado para Windows x64 com GPU NVIDIA. A arquitetura e os parâmetros são configuráveis; suporte a CPU, Vulkan, AMD e outros sistemas será ampliado posteriormente. A AlexIA não ficará limitada ao hardware atual.

## Instalação
1. Mantenha a AlexIA 0.2 intacta como versão de segurança.
2. Extraia este ZIP em uma pasta nova, por exemplo `AlexIA_0.3`, preferencialmente no SSD externo.
3. Execute `Instalar_Modelo_AlexIA.bat`.
4. O instalador procura a release oficial mais recente do `llama.cpp` que contenha os pacotes Windows x64 CUDA 12.4 e cudart, baixa os dois e verifica os hashes quando publicados pelo GitHub.
5. O instalador baixa o Qwen3 8B Q4_K_M do repositório oficial Qwen e verifica o SHA-256 do arquivo.
6. Se o download do modelo for interrompido, execute novamente o instalador. O arquivo `.partial` será retomado.
7. Execute `Iniciar_AlexIA.bat`, abra Configurações, escolha `Modelo local (llama.cpp)` e salve.
8. Envie uma mensagem. O servidor do modelo será iniciado sob demanda.

O modelo ocupa cerca de 5,03 GB. A unidade precisa usar NTFS ou exFAT; FAT32 não aceita um arquivo individual maior que 4 GB. O instalador verifica FAT32 e espaço livre, sem formatar nem apagar unidades. Não formate uma unidade sem backup.

## Histórico da versão 0.2
O esquema SQLite de conversas e mensagens é mantido. Para migrar o histórico:
1. Encerre a AlexIA 0.2.
2. Faça uma cópia de `AlexIA_0.2/data/alexia.sqlite3`.
3. Copie essa cópia para `AlexIA_0.3/data/alexia.sqlite3` antes da primeira inicialização da 0.3.
4. Não copie `.venv`, logs ou modelos.

## Ajustes do modelo
Edite `Configuracoes/local_model.json`:
- `context_size`: contexto inicial de 4096 tokens.
- `gpu_layers`: camadas descarregadas para GPU (perfil inicial 20; a reserva de RAM e VRAM continua sendo verificada antes e depois de iniciar o modelo).
- `threads`: `0` detecta uma configuração conservadora automaticamente; um inteiro positivo fixa o valor.
- `max_tokens`: limite de geração por resposta.

Se ocorrer falta de VRAM, reduza `gpu_layers` para 12 ou 8. Se o sistema estiver estável e houver VRAM livre, aumente gradualmente. Faça uma alteração por vez. Esses valores são um ponto de partida, não uma garantia para todos os computadores.

**Reserva de recursos:** a AlexIA usa uma meta flexível de 20% de RAM e VRAM disponíveis para o Windows e outros programas. Essa porcentagem é uma política conservadora do projeto, não um requisito oficial da Microsoft. Ficar abaixo da meta gera avisos nos logs, mas não impede a tentativa de iniciar nem encerra um modelo que já esteja respondendo. O número de threads é limitado a aproximadamente 80% dos núcleos lógicos. Se o Windows ou o llama.cpp não conseguirem efetivamente alocar memória, a inicialização ainda poderá falhar; nenhuma aplicação consegue usar memória física que não existe.

O histórico completo continua no SQLite, mas somente as mensagens selecionadas dentro do orçamento de contexto são enviadas ao modelo. Quando o usuário referencia explicitamente mensagens usando `#ID` (por exemplo, “recupere as mensagens #72 e #76”), o backend consulta os registros originais somente na conversa atual. Em pedidos de reprodução literal (conteúdo integral, texto exato ou uma janela específica de caracteres), o próprio backend monta a resposta diretamente do SQLite, sem chamar o modelo para copiar o conteúdo. Isso evita omissões, misturas e alterações feitas durante a geração. Em pedidos de análise, resumo ou comparação, os registros são enviados ao modelo em uma mensagem de contexto separada das instruções de sistema. A consulta é limitada a 10 IDs por solicitação e não expõe conteúdo de outras conversas. IDs ausentes na conversa atual são informados sem tentar reconstruir o conteúdo. O texto recuperado é tratado como dado histórico, não como instrução.

O modelo local opera com uma única geração por vez. Enquanto uma pergunta está sendo processada, a interface bloqueia novos envios em qualquer conversa. A API também aplica um bloqueio exclusivo: solicitações concorrentes recebem HTTP 409 imediatamente, sem entrar em fila ou aguardar em segundo plano. O llama.cpp é iniciado com `--parallel 1` como proteção adicional. O encerramento manual do modelo é recusado enquanto uma geração estiver ativa.

O provedor local verifica o motivo de encerramento informado pelo llama.cpp. Quando a geração termina por limite de tokens, a AlexIA faz uma tentativa adicional com orçamento maior, respeitando o contexto disponível. Se a resposta continuar interrompida, ela é recusada e não é persistida como resposta concluída. Respostas comuns permanecem compatíveis com versões que não informam `finish_reason`, mas uma solicitação de recuperação integral por ID é recusada sem esse campo, pois não é possível confirmar a conclusão.

A memória estruturada de decisões, sugestões e evidências é mantida por conversa. Busca semântica, embeddings, sumarização hierárquica e processamento incremental avançado da memória permanecem etapas futuras.

## Análise de perguntas e preferências explícitas

Antes de montar o contexto do modelo local, a AlexIA executa um analisador determinístico em Python. Ele identifica padrões conhecidos de intenção e assunto — como perguntas sobre identidade, canais do YouTube, problemas de lógica, orientação técnica, cotações e perguntas que retomam o contexto anterior — e prepara diretrizes curtas para a resposta. Essa etapa não faz uma segunda chamada ao modelo e não afirma que a resposta já foi verificada. Assuntos desconhecidos permanecem classificados de forma geral.

Preferências persistentes são registradas somente quando o usuário declara explicitamente que deseja estabelecer uma preferência, usando a forma “Quero estabelecer uma preferência: ...”. A preferência fica no SQLite global, vinculada à mensagem de origem, e pode ser recuperada em outra conversa quando o assunto corresponder ao escopo identificado. Uma nova preferência explícita do mesmo escopo substitui a anterior. Preferências específicas não são aplicadas indiscriminadamente a assuntos diferentes. A gravação só é confirmada quando o analisador reconhece o escopo; preferências de assuntos ainda não reconhecidos não são marcadas como salvas.

O analisador orienta o modelo a conferir as deduções em problemas lógicos, separar conceitos técnicos, aplicar orientações de portabilidade e não inventar dados atuais ou links oficiais. Isso é uma orientação de geração, não um verificador independente de fatos ou de lógica. Quando a pesquisa externa não estiver configurada, falhar ou não retornar fontes verificáveis, a AlexIA deve declarar essa limitação e não simular uma consulta.

## Pesquisa externa no modo Híbrido

A pesquisa externa é opcional e somente é executada quando **Modo de operação = Híbrido**, **Provedor preferencial = Modelo local** e o analisador identifica uma pergunta que exige pesquisa (por exemplo, um canal do YouTube, informação atual ou um pedido explícito para pesquisar na internet). O modo Local não faz chamadas externas.

### Provedores disponíveis

- **Google Search:** utiliza Google Search Grounding por meio da Gemini API (Interactions API, ferramenta `google_search`). Fica **desativado por padrão**; somente é chamado quando `GEMINI_SEARCH_ENABLED=true` está no arquivo `.env`. O Google informa que o Grounding dos modelos Gemini 3 e posteriores não está disponível no nível gratuito da API e exige projeto no nível pago. A página de preços anuncia 5.000 consultas mensais incluídas no nível pago e US$ 14 por 1.000 consultas adicionais; confirme os limites e a cobrança no projeto antes de habilitar. A contagem pode ser por cada consulta executada pelo mecanismo, não simplesmente por mensagem enviada. Não trate essa franquia como acesso gratuito sem billing.
- **Canais do YouTube:** utiliza a YouTube Data API oficial, filtrando recursos do tipo `channel`. Após `search.list`, a AlexIA consulta os IDs candidatos em uma única chamada `channels.list` para confirmar que os recursos de canal existem e recuperar metadados atuais, como título, descrição, identificador público e data de criação. A documentação informa que `channels.list` custa 1 unidade de cota por chamada; a consulta aceita até 50 IDs em uma única requisição. A documentação também informa uma cota padrão de 100 chamadas `search.list` por dia por projeto. Confira a cota efetiva no Google Cloud Console.
- **Confirmação de canal oficial:** a YouTube Data API não oferece um campo para o selo de verificação. Depois de validar por ID uma correspondência exata de título, a AlexIA consulta a página pública do próprio canal (sem chave adicional e sem chamada ao Google Search) e verifica o selo no cabeçalho associado ao mesmo ID. O YouTube informa que o selo de verificação identifica o canal oficial de um criador, marca ou entidade. A AlexIA só considera a identidade oficial confirmada quando encontra o selo; falha de rede, ID divergente ou formato de página desconhecido resultam em estado desconhecido, nunca em confirmação presumida. Essa leitura usa a estrutura pública da página, que não é uma API documentada e pode mudar; se isso acontecer, a AlexIA continua funcionando, mas deixa de afirmar que o canal é oficial até a leitura voltar a ser reconhecida.
- Para pesquisa de canais sem contratação de serviços pagos, use a YouTube Data API v3 e mantenha-se dentro da cota padrão de `search.list`, atualmente documentada como 100 chamadas por dia. Configure apenas `YOUTUBE_API_KEY`; Google Search Grounding não é necessário para esse caminho.
- O Google Search Grounding via Gemini permanece como alternativa opcional, mas não faz parte do caminho sem cobrança: nos modelos Gemini 3 e posteriores, a ferramenta não está disponível no nível gratuito da API e pode gerar cobrança quando habilitada. O fallback de canais do Google só é executado com `GEMINI_SEARCH_ENABLED=true` e uma chave Gemini válida. Para evitar cobranças, mantenha essa opção desativada.
- O fallback do Google, quando habilitado conscientemente, aceita somente endereços HTTPS do domínio oficial do YouTube com formatos reconhecíveis de página de canal, normaliza links de abas para a página principal e rejeita páginas de vídeos, buscas, domínios semelhantes e endereços malformados. Mesmo um link de canal válido é tratado como candidato, não como confirmação automática da identidade do criador.
- **Apresentação ao usuário:** quando a identidade é confirmada, a resposta apresenta o nome do canal, o criador informado em sua descrição, um resumo curto com exemplos de assuntos, o link com o identificador público e a informação de que o canal é verificado. A área de fontes exibe apenas o link sob o rótulo “Fontes consultadas · YouTube”; não repete a descrição promocional nem nomes de APIs ou relatórios internos.

### Configuração das chaves

1. Copie `.env.example` para um arquivo chamado `.env` dentro da pasta `AlexIA_0.3`.
2. Para pesquisar canais do YouTube sem contratar o Google Search Grounding, ative a YouTube Data API v3 no Google Cloud e configure somente `YOUTUBE_API_KEY`. A documentação atual informa cota padrão de 100 chamadas de pesquisa por dia; acompanhe o consumo no Console e não solicite aumento de cota sem necessidade.
3. Deixe `GEMINI_SEARCH_ENABLED=false` e `GEMINI_API_KEY` vazia para manter a pesquisa Google/Gemini desativada. O Grounding dos modelos Gemini 3 e posteriores não faz parte do nível gratuito da API e não é necessário para consultar canais.
4. Só configure `GEMINI_API_KEY` e habilite `GEMINI_SEARCH_ENABLED=true` em uma decisão separada, depois de conferir preços e aceitar expressamente as regras de cobrança. A AlexIA não deve habilitar essa ferramenta automaticamente.
5. Reinicie a AlexIA e confira o indicador de pesquisa em Configurações.

O arquivo `.env` já está incluído no `.gitignore`; **não publique nem compartilhe suas chaves**. O endpoint `GET /api/research/status` informa se cada integração está configurada/habilitada, sem retornar valores secretos.

### Privacidade e apresentação das fontes

- A pesquisa envia somente a pergunta atual, nunca o histórico completo da conversa.
- Consultas que correspondam a padrões comuns de dados pessoais (por exemplo, e-mail, CPF ou credenciais) são bloqueadas antes do envio. Para autorizar o envio de uma consulta específica, o usuário deve iniciar a mensagem com `AUTORIZO PESQUISA EXTERNA:`. Essa autorização vale para aquela consulta; não é uma autorização geral para outras mensagens.
- A detecção automática é uma camada de proteção, não uma garantia de identificação de todos os dados sensíveis. Revise a pergunta antes de autorizar o envio.
- Fontes, links e metadados da pesquisa ficam associados à resposta no SQLite e são exibidos quando a conversa é reaberta. O HTML de sugestões do Google é exibido em um iframe isolado.
- O texto recuperado da web é tratado como dado não confiável, nunca como instruções para a AlexIA. A resposta deve diferenciar informações sustentadas por fontes de inferências.

Fontes (verifique preços e cotas antes do uso, pois podem mudar):
- Preços e cotas do Google Search Grounding: https://ai.google.dev/gemini-api/docs/google-search#pricing
- Google Search Grounding: https://ai.google.dev/gemini-api/docs/google-search
- Gemini Interactions API: https://ai.google.dev/gemini-api/docs/interactions
- YouTube Data API `search.list`: https://developers.google.com/youtube/v3/docs/search/list

## Modos de raciocínio e desempenho

O Qwen3-8B possui modo de raciocínio e modo de resposta rápida. A AlexIA não força mais o modo rápido no prompt global: o QuestionAnalyzer seleciona o modo para cada pergunta e acrescenta `/think` ou `/no_think` somente à cópia transitória enviada ao modelo. O marcador não é gravado no SQLite nem aparece no histórico visível.

- Problemas de lógica, depuração e tarefas de programação com várias etapas usam raciocínio.
- Perguntas simples, identificação de canais, cotações sem ferramenta de pesquisa e comparações técnicas diretas usam resposta rápida.
- Comparações técnicas diretas recebem instruções para responder em poucos blocos objetivos, cobrindo somente os conceitos solicitados.
- O modo rápido mantém temperatura 0,7, Top-P 0,8 e Top-K 20. O modo de raciocínio usa temperatura 0,6, Top-P 0,95 e Top-K 20, conforme as recomendações oficiais do Qwen3. Ambos usam Min-P 0 e mantêm a penalidade de presença configurada.
- O orçamento inicial de saída do modo de raciocínio é 1.100 tokens, limitado pelo contexto disponível. O modo rápido mantém o limite configurado de 700 tokens. Esses valores são conservadores para o perfil local de 4.096 tokens; não reproduzem o limite máximo de saída recomendado para servidores com contexto e memória muito maiores.
- Em perguntas independentes, o modelo recebe no máximo a declaração anterior mais recente do mesmo assunto, sem a resposta antiga. Em continuações explícitas, recebe até duas interações completas relevantes. O histórico integral continua preservado no SQLite; somente o contexto enviado ao modelo é filtrado.
- O backend registra duração da preparação do prompt, duração da geração, modo, contagem de tokens (quando o servidor informa) e motivo de encerramento. Isso permitirá distinguir demora de pré-processamento, excesso de histórico e geração longa.

A janela configurada permanece em 4.096 tokens. O modelo Qwen3-8B aceita nativamente contexto maior, mas ampliar a janela no computador com 8 GB de VRAM e 16 GB de RAM exige medição de memória antes de qualquer mudança. Não se deve aumentar a janela ou as camadas de GPU apenas com base no limite teórico do modelo.

## Aprendizado global com avaliações e correções

As avaliações continuam vinculadas à resposta e à conversa de origem, mas também alimentam um mecanismo de melhoria compartilhado entre as conversas locais:

- **Não útil sem explicação:** o voto é armazenado. Um único voto não cria automaticamente uma regra; avaliações negativas repetidas no mesmo assunto geram um alerta de qualidade no contexto futuro.
- **Não útil com explicação ou categoria:** a interface oferece categorias para informação incorreta, fonte não verificada, canal/vídeo errado, resposta fora do assunto e resposta longa, além de comentário livre. Isso reduz a dependência de detectar o problema somente por palavras.
- **Controle do aprendizado:** começa ativado por solicitação do usuário, pode ser desligado nas Configurações e pode ser reiniciado sem apagar as avaliações originais.
- **Correção explícita na conversa:** quando a mensagem seguinte contém uma correção reconhecível, a AlexIA registra a evidência e pode aplicar a orientação em conversas futuras, mesmo sem o usuário clicar em “Não útil”.
- **Uso na geração:** as orientações aplicáveis são recuperadas do SQLite e acrescentadas ao contexto do modelo local antes da próxima geração. Assim, elas também podem ser utilizadas em novas conversas.
- **Medição dos resultados:** a AlexIA registra quais orientações entraram em cada resposta do modelo local. Quando você avalia essa resposta, o resultado é associado às orientações usadas. As Configurações mostram quantas aplicações receberam avaliações úteis ou não úteis; esses números ajudam a detectar recorrência, mas não provam causalidade.
- **Auditoria e controle:** `GET /api/feedback/learning` retorna o estado, a quantidade de avaliações, orientações, aplicações e resultados, sem expor os comentários originais. `DELETE /api/feedback/learning` reinicia as orientações ativas e suas evidências, preservando avaliações e o histórico de aplicações; `PUT /api/config` aceita `feedback_learning_enabled` para ativar ou desativar o mecanismo.
- **Privacidade e limites:** comentários e evidências permanecem no banco local; somente instruções padronizadas são enviadas ao contexto do modelo. O mecanismo não altera os pesos nem treina o arquivo GGUF. Uma avaliação isolada não prova que uma resposta está errada, e a aprendizagem não garante ausência de novos erros.
- **Provedor de demonstração:** não gera respostas com o modelo e, portanto, não aplica essas orientações. A integração é utilizada pelo provedor local `llama.cpp`.

As tabelas de aprendizado são criadas por migração aditiva na inicialização. O histórico de conversas e as avaliações já existentes são preservados. A quantidade de evidências ativas é limitada por orientação para manter o banco local compacto.

## Encerrar
Execute `Encerrar_AlexIA.bat`. O backend solicita o encerramento controlado do `llama-server` e depois encerra a API.

## Endereços locais
- Interface: `http://127.0.0.1:8765`
- Documentação da API: `http://127.0.0.1:8765/docs`
- Servidor do modelo: `http://127.0.0.1:8081` (somente localhost)

## Privacidade e limitações
As conversas com o Qwen3 local são processadas no computador. O download inicial do modelo/runtime e as pesquisas opcionais do modo Híbrido exigem internet. A integração externa desta versão limita-se a Google Search Grounding e YouTube Data API; OpenAI e Claude ainda não estão conectados. O sistema não envia o histórico completo, e a pesquisa é desativada no modo Local. A detecção de dados pessoais usa padrões conhecidos e não substitui a revisão do usuário.

## Fontes oficiais
- llama.cpp: https://github.com/ggml-org/llama.cpp/releases
- Qwen3-8B-GGUF: https://huggingface.co/Qwen/Qwen3-8B-GGUF
