# AlexIA 0.4.5 — Interface, memória e avaliação de respostas

**Inteligência pessoal. Privacidade. Liberdade.**

A AlexIA 0.4.5 mantém a integração com o motor `llama.cpp` e o modelo `Qwen3-8B-Q4_K_M.gguf`, refinando a interface web, indicando atividades reais do processamento, permitindo avaliar respostas e reutilizando correções explícitas como orientações de qualidade nas conversas futuras. As avaliações e evidências ficam registradas localmente no SQLite.

> **Importante:** o ZIP contém o código e o instalador, mas não contém o runtime do llama.cpp nem o modelo de aproximadamente 5,03 GB. O instalador baixa esses componentes das fontes oficiais. Até instalar o modelo e selecionar “Modelo local”, a AlexIA continua usando a resposta demonstrativa.

## SINAPSE e inicialização no Windows

Com **Modelo local** selecionado, abra **Configurações → SINAPSE · Conhecimento local → Usar** e salve. O recurso é opcional e começa desligado. As quatro áreas são programação, matemática, SQLite e hardware. A AlexIA resolve operações reconhecidas com verificações locais e pode usar referências curtas para orientar o Qwen. O aprendizado por avaliações continua independente.

O iniciador reaproveita o ambiente instalado. Para levar dependências na unidade portátil, execute `.\Preparar_Modo_Offline.bat` com conexão e depois `.\Iniciar_AlexIA.bat --offline` no PowerShell. O modo offline desse comando controla a instalação dos pacotes. O modelo e o runtime devem estar disponíveis no computador de destino.

O [guia do SINAPSE](docs/SINAPSE.md) traz perguntas de teste, limites de cobertura e orientações de restauração. Com a AlexIA fechada, `.\.venv\Scripts\python.exe scripts\benchmark_sinapse_hardware.py` compara o uso de recursos com e sem o recurso.

O [console Python](docs/PYTHON_EXECUTOR.md) acompanha a AlexIA em `Aplicativo/Pacotes`. Cole um programa com as quebras de linha, envie e clique em **Executar**. O console dispensa a preparação offline e funciona sem baixar arquivos.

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
2. Extraia este ZIP em uma pasta chamada `AlexIA`, preferencialmente no SSD externo. Mantenha esse nome nas próximas atualizações; a versão é identificada dentro da aplicação, não no nome da pasta.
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
3. Copie essa cópia para `data/alexia.sqlite3` na raiz da pasta `AlexIA` antes da primeira inicialização da versão nova.
4. Não copie `.venv`, logs ou modelos.

## Migração única da antiga estrutura de pastas

A partir desta organização, a própria pasta do repositório/instalação `AlexIA` é a raiz da aplicação. Não existe mais uma subpasta com o número da versão. Atualizações futuras substituem os arquivos dentro da mesma pasta `AlexIA`, sem exigir renomear diretórios.

Ao atualizar uma instalação que ainda usa a subpasta `AlexIA_0.3`, encerre a aplicação e confirme que os serviços Python e `llama-server.exe` pararam antes de atualizar pelo GitHub Desktop. Na primeira execução de `Iniciar_AlexIA.bat` ou `Instalar_Modelo_AlexIA.bat`, o script `scripts/migrate_legacy_layout.py` transfere para a raiz os dados e componentes locais não versionados: ambiente virtual, `.env`, banco e demais dados, logs, modelos, runtime, ferramentas locais, atualizações e arquivos locais adicionais.

A migração acontece no mesmo volume, para evitar copiar novamente o modelo de vários gigabytes. Antes de mover qualquer item, verifica se as portas locais 8765 e 8081 estão livres e se existem conflitos nos destinos. Se algum serviço estiver ativo ou houver um arquivo diferente com o mesmo destino, a migração é interrompida sem sobrescrever arquivos. Arquivos pequenos e idênticos podem ser consolidados; arquivos grandes que já existam no destino são tratados como conflito conservador. Arquivos desconhecidos que permaneçam na pasta antiga não são apagados; o script os informa e mantém a pasta para inspeção.

Faça um backup de `data`, `.env` e de configurações que você tenha editado manualmente antes da primeira atualização com essa reorganização. A migração não baixa novamente o modelo nem o runtime e não modifica os parâmetros do modelo.

## Ajustes do modelo
Edite `Configuracoes/local_model.json`:
- `context_size`: contexto mantido em 4096 tokens. Não é ampliado automaticamente nesta configuração.
- `gpu_layers`: `-1` usa o ajuste automático do llama.cpp; `0` executa somente na CPU; um inteiro positivo fixa manualmente a quantidade de camadas descarregadas para a GPU.
- `threads`: `0` detecta automaticamente uma quantidade conservadora; um inteiro positivo solicita um valor manual, limitado pela política do projeto.
- `max_tokens`: limite de geração por resposta.

O perfil padrão usa `gpu_layers=-1` e inicia o llama.cpp com `--fit on`. Assim, o runtime avalia a memória livre dos dispositivos e escolhe a distribuição de camadas que consegue acomodar, em vez de presumir que toda GPU deve receber as mesmas 20 camadas. O ajuste automático mantém a margem padrão do llama.cpp (1.024 MiB por dispositivo) e não aumenta o contexto de 4096 tokens. A quantidade efetivamente descarregada pode variar conforme a placa de vídeo e a VRAM livre no momento da inicialização.

Para forçar CPU-only, configure `gpu_layers=0`. Para fixar camadas manualmente, configure um inteiro positivo, por exemplo `20`; nesse modo, o número informado é explícito e o llama.cpp não pode recalculá-lo automaticamente. Use esse modo somente quando conhecer a capacidade da GPU e tiver validado a estabilidade. Não aumente o contexto ou as camadas apenas por haver memória livre momentaneamente.

**Reserva de recursos:** a AlexIA usa uma meta flexível de 20% de RAM e VRAM disponíveis para o Windows e outros programas. Essa meta é independente da margem de ajuste do llama.cpp: ficar abaixo dos 20% gera avisos nos logs, mas não impede a tentativa de iniciar nem encerra um modelo que já esteja respondendo. O número de threads é limitado a aproximadamente 80% dos núcleos lógicos. Se o Windows ou o llama.cpp não conseguirem efetivamente alocar memória, a inicialização ainda poderá falhar; nenhuma aplicação consegue usar memória física que não existe.

O histórico completo continua no SQLite, mas somente as mensagens selecionadas dentro do orçamento de contexto são enviadas ao modelo. Quando o usuário referencia explicitamente mensagens usando `#ID` (por exemplo, “recupere as mensagens #72 e #76”), o backend consulta os registros originais somente na conversa atual. Em pedidos de reprodução literal (conteúdo integral, texto exato ou uma janela específica de caracteres), o próprio backend monta a resposta diretamente do SQLite, sem chamar o modelo para copiar o conteúdo. Isso evita omissões, misturas e alterações feitas durante a geração. Em pedidos de análise, resumo ou comparação, os registros são enviados ao modelo em uma mensagem de contexto separada das instruções de sistema. A consulta é limitada a 10 IDs por solicitação e não expõe conteúdo de outras conversas. IDs ausentes na conversa atual são informados sem tentar reconstruir o conteúdo. O texto recuperado é tratado como dado histórico, não como instrução.

O modelo local opera com uma única geração por vez. Enquanto uma pergunta está sendo processada, a interface bloqueia novos envios em qualquer conversa. A API também aplica um bloqueio exclusivo: solicitações concorrentes recebem HTTP 409 imediatamente, sem entrar em fila ou aguardar em segundo plano. O llama.cpp é iniciado com `--parallel 1` como proteção adicional. O encerramento manual do modelo é recusado enquanto uma geração estiver ativa.

Quando há pesquisa externa, o provedor local usa um prompt de sistema compacto e específico para pesquisa, reservando mais tokens de contexto às fontes verificáveis e à pergunta atual. O contexto preserva ao menos uma fonte; se nem o conjunto mínimo couber, a geração é interrompida sem produzir resposta sem evidências. O provedor também verifica o motivo de encerramento informado pelo llama.cpp. Quando a geração termina por limite de tokens, a AlexIA faz uma tentativa adicional com orçamento maior, respeitando o contexto disponível. Se a resposta continuar interrompida, ela é recusada e não é persistida como resposta concluída. Respostas comuns permanecem compatíveis com versões que não informam `finish_reason`, mas uma solicitação de recuperação integral por ID é recusada sem esse campo, pois não é possível confirmar a conclusão.

A memória estruturada de decisões, sugestões e evidências é mantida por conversa. Busca semântica, embeddings, sumarização hierárquica e processamento incremental avançado da memória permanecem etapas futuras.

## Análise de perguntas e preferências explícitas

Antes de montar o contexto do modelo local, a AlexIA executa um analisador determinístico em Python. Ele identifica padrões conhecidos de intenção e assunto — como perguntas sobre identidade, canais do YouTube, problemas de lógica, orientação técnica, cotações e perguntas que retomam o contexto anterior — e prepara diretrizes curtas para a resposta. Essa etapa não faz uma segunda chamada ao modelo e não afirma que a resposta já foi verificada. Assuntos desconhecidos permanecem classificados de forma geral.

Em dúvidas simples, a AlexIA distingue causas, consequências, significado e funcionamento. A orientação é desenvolver a explicação com naturalidade, preservar detalhes úteis e evitar repetir a conclusão. A aplicação não fixa um número de frases nem faz uma segunda geração para encurtar a resposta. Pedidos de aprofundamento, consultas com fontes e recuperação literal de mensagens mantêm seus próprios critérios.

O indicador **Pensando...** acompanha a análise. Memória, pesquisa, comparação de fontes e verificação continuam com avisos específicos. Em **Não útil**, escolha **Resposta repetitiva** quando a mesma ideia aparece várias vezes ou **Resposta longa demais** quando preferir mais brevidade. Um comentário explícito reconhecido pode gerar uma orientação. Uma categoria sem comentário precisa de evidências em duas respostas diferentes.

Preferências persistentes são registradas somente quando o usuário declara explicitamente que deseja estabelecer uma preferência, usando a forma “Quero estabelecer uma preferência: ...”. A preferência fica no SQLite global, vinculada à mensagem de origem, e pode ser recuperada em outra conversa quando o assunto corresponder ao escopo identificado. Uma nova preferência explícita do mesmo escopo substitui a anterior. Preferências específicas não são aplicadas indiscriminadamente a assuntos diferentes. A gravação só é confirmada quando o analisador reconhece o escopo; preferências de assuntos ainda não reconhecidos não são marcadas como salvas.

O analisador orienta o modelo a conferir as deduções em problemas lógicos, separar conceitos técnicos, aplicar orientações de portabilidade e não inventar dados atuais ou links oficiais. Isso é uma orientação de geração, não um verificador independente de fatos ou de lógica. Quando a pesquisa externa não estiver configurada, falhar ou não retornar fontes verificáveis, a AlexIA deve declarar essa limitação e não simular uma consulta.

## Pesquisa externa no modo Híbrido

A pesquisa externa é opcional e somente é executada quando **Modo de operação = Híbrido**, **Provedor preferencial = Modelo local** e o analisador identifica uma pergunta que exige pesquisa (por exemplo, um canal do YouTube, informação atual ou um pedido explícito para pesquisar na internet). O modo Local não faz chamadas externas.

### Provedores disponíveis

- **Pesquisa geral na internet — Tavily:** é o provedor padrão para pesquisas gerais. O plano gratuito Researcher oferece 1.000 créditos por mês, não exige cartão e interrompe as solicitações quando a cota se esgota, desde que o usuário permaneça no plano gratuito e não ative Pay As You Go. Os créditos são renovados no primeiro dia de cada mês. A AlexIA usa exclusivamente a modalidade Basic, com custo documentado de 1 crédito por consulta. Consultas focadas solicitam 5 resultados; pesquisas amplas solicitam 10, conforme a orientação da Tavily. A preferência por domínios institucionais é aplicada apenas quando o assunto permite uma lista curta e pertinente; o modo `prefer` não bloqueia outras fontes. A interface exibe até 8 links. Não usa parâmetros automáticos, respostas geradas pelo provedor nem extração integral das páginas. Cada pesquisa envia uma única solicitação, sem repetição automática. A AlexIA não muda para outro provedor quando a Tavily atinge um limite ou falha.
- **Canais do YouTube:** utiliza a YouTube Data API oficial, filtrando recursos do tipo `channel`. Após `search.list`, a AlexIA consulta os IDs candidatos em uma única chamada `channels.list` para confirmar que os recursos de canal existem e recuperar metadados atuais, como título, descrição, identificador público e data de criação. A documentação informa uma cota padrão de 100 chamadas `search.list` por dia por projeto. Confira a cota efetiva no Google Cloud Console.
- **Confirmação de canal oficial:** a YouTube Data API não oferece um campo para o selo de verificação. Depois de validar por ID uma correspondência exata de título, a AlexIA consulta a página pública do próprio canal (sem chave adicional e sem chamada ao Google Search) e verifica o selo no cabeçalho associado ao mesmo ID. Falha de rede, ID divergente ou formato de página desconhecido resultam em estado desconhecido, nunca em confirmação presumida. Essa leitura usa a estrutura pública da página, que não é uma API documentada e pode mudar.
- **Google Search Grounding:** continua disponível somente como integração opcional, explicitamente habilitada por `GEMINI_SEARCH_ENABLED=true`. Pode gerar cobrança e não é ativado automaticamente. Para evitar cobranças, mantenha-o desativado. Ele não será usado como fallback automático quando a Tavily estiver sem cota ou indisponível.
- **Apresentação ao usuário:** a resposta usa o conteúdo retornado pelas fontes e a área de fontes apresenta links sob o rótulo “Fontes consultadas · Internet”. Não são exibidos nomes técnicos da integração nem respostas geradas pelo próprio serviço de pesquisa.

### Controle de consumo e cobrança

- A modalidade Basic custa 1 crédito por consulta; a AlexIA fixa `search_depth=basic` e `auto_parameters=false`, impedindo que o serviço eleve automaticamente a pesquisa para Advanced (2 créditos).
- Cada chamada Basic custa 1 crédito. A busca usa 5 resultados para perguntas focadas e 10 para pesquisas amplas. Para história da aviação brasileira, a preferência por domínio inclui fontes específicas como ANAC/portais federais, FAB/MUSAL, ALMG, ALESP, MCT/CBPF e instituições científicas/museus. `include_domains_mode=prefer` favorece esses domínios sem excluir os demais. No contexto do Qwen3, fontes institucionais são priorizadas e depois diversificadas por domínio, com no máximo 4 trechos compactados. A numeração permanece alinhada ao painel da interface. O score da Tavily é relevância, não prova de credibilidade. Não há busca avançada nem extração integral automática.
- O cache local reutiliza consultas iguais por 15 minutos, sem nova chamada enquanto o resultado estiver válido.
- Respostas HTTP que indicam limite de uso ou cota esgotada interrompem a pesquisa. A AlexIA não tenta Google, Gemini ou outro provedor após essas falhas.
- **A proteção contra cobrança depende também da conta Tavily:** crie a chave no plano gratuito Researcher e não ative Pay As You Go nem um plano pago. A aplicação fixa o consumo em 1 crédito por consulta, mas não consegue alterar ou inspecionar o plano comercial associado à chave.

### Configuração das chaves

1. Copie `.env.example` para um arquivo chamado `.env` na raiz da pasta `AlexIA`.
2. Crie uma conta gratuita no site da Tavily, selecione o plano Researcher gratuito e gere uma chave no painel. O plano gratuito divulgado pela Tavily oferece 1.000 créditos por mês e não exige cartão. **Não ative Pay As You Go**. Configure a chave em `TAVILY_API_KEY`.
3. Para pesquisar canais do YouTube, ative a YouTube Data API v3 no Google Cloud e configure `YOUTUBE_API_KEY`. Esta é uma integração separada da Tavily.
4. Deixe `GEMINI_SEARCH_ENABLED=false` e `GEMINI_API_KEY` vazia para manter o Google/Gemini desativado.
5. Reinicie a AlexIA e confira o indicador de pesquisa em Configurações.

O arquivo `.env` já está incluído no `.gitignore`; **não publique nem compartilhe suas chaves**. O endpoint `GET /api/research/status` informa se cada integração está configurada/habilitada, sem retornar valores secretos.

### Privacidade e apresentação das fontes

- A pesquisa envia somente a pergunta atual, nunca o histórico completo da conversa.
- Consultas que correspondam a padrões comuns de dados pessoais (por exemplo, e-mail, CPF ou credenciais) são bloqueadas antes do envio. Para autorizar o envio de uma consulta específica, o usuário deve iniciar a mensagem com `AUTORIZO PESQUISA EXTERNA:`. Essa autorização vale para aquela consulta; não é uma autorização geral para outras mensagens.
- A detecção automática é uma camada de proteção, não uma garantia de identificação de todos os dados sensíveis. Revise a pergunta antes de autorizar o envio.
- A política de privacidade da Tavily informa que, em situações limitadas, dados da consulta podem ser compartilhados com provedores externos de índice de busca quando o índice próprio não encontra o conteúdo. Não inclua dados pessoais em consultas externas, a menos que tenha revisado e autorizado conscientemente o envio.
- Fontes, links, trechos e metadados da pesquisa ficam associados à resposta no SQLite e são exibidos quando a conversa é reaberta.
- O texto recuperado da web é tratado como dado não confiável, nunca como instruções para a AlexIA. A resposta deve diferenciar informações sustentadas por fontes de inferências.

Documentação oficial (confira planos e limites antes do uso, pois podem mudar):
- Planos Tavily: https://www.tavily.com/pricing
- Créditos, limites e cobrança Tavily: https://help.tavily.com/articles/8298987937-billing-credits-usage-limits
- API de pesquisa Tavily: https://docs.tavily.com/documentation/api-reference/endpoint/search
- Política de privacidade Tavily: https://www.tavily.com/privacy
- Google Search Grounding: https://ai.google.dev/gemini-api/docs/google-search
- YouTube Data API `search.list`: https://developers.google.com/youtube/v3/docs/search/list

## Modos de raciocínio e desempenho

O Qwen3-8B possui modo de raciocínio e modo de resposta rápida. A AlexIA não força mais o modo rápido no prompt global: o QuestionAnalyzer seleciona o modo para cada pergunta e acrescenta `/think` ou `/no_think` somente à cópia transitória enviada ao modelo. O marcador não é gravado no SQLite nem aparece no histórico visível.

- Problemas de lógica, depuração e tarefas de programação com várias etapas usam raciocínio.
- Perguntas simples, identificação de canais, cotações sem ferramenta de pesquisa e comparações técnicas diretas usam resposta rápida.
- Comparações técnicas diretas recebem instruções para responder em poucos blocos objetivos, cobrindo somente os conceitos solicitados.
- O modo rápido mantém temperatura 0,7, Top-P 0,8 e Top-K 20. O modo de raciocínio usa temperatura 0,6, Top-P 0,95 e Top-K 20, conforme as recomendações oficiais do Qwen3. Ambos usam Min-P 0 e mantêm a penalidade de presença configurada.
- O orçamento inicial de saída do modo de raciocínio é 1.100 tokens, limitado pelo contexto disponível. O modo rápido usa até 1.000 tokens, permitindo respostas pesquisadas e comparativas um pouco mais completas sem ampliar a janela de contexto. Esses valores continuam conservadores para o perfil local de 4.096 tokens; não reproduzem o limite máximo de saída recomendado para servidores com contexto e memória muito maiores.
- Em perguntas independentes, o modelo recebe no máximo a declaração anterior mais recente do mesmo assunto, sem a resposta antiga. Em continuações explícitas, recebe até duas interações completas relevantes. O histórico integral continua preservado no SQLite; somente o contexto enviado ao modelo é filtrado.
- O backend registra duração da preparação do prompt, duração da geração, modo, contagem de tokens (quando o servidor informa) e motivo de encerramento. Isso permitirá distinguir demora de pré-processamento, excesso de histórico e geração longa.

A janela configurada permanece em 4.096 tokens. O modelo Qwen3-8B aceita nativamente contexto maior, mas ampliar a janela no computador com 8 GB de VRAM e 16 GB de RAM exige medição de memória antes de qualquer mudança. Não se deve aumentar a janela ou as camadas de GPU apenas com base no limite teórico do modelo.

## Aprendizado global com avaliações e correções

As avaliações continuam vinculadas à resposta e à conversa de origem, mas também alimentam um mecanismo de melhoria compartilhado entre as conversas locais:

- **Não útil sem explicação:** o voto é armazenado. Um único voto não cria automaticamente uma regra; avaliações negativas repetidas no mesmo assunto geram um alerta de qualidade no contexto futuro.
- **Não útil com explicação ou categoria:** a interface oferece categorias para informação incorreta, fonte não verificada, canal/vídeo errado, resposta fora do assunto, repetição e extensão excessiva, além de comentário livre. Isso reduz a dependência de detectar o problema somente por palavras.
- **Controle do aprendizado:** começa ativado por solicitação do usuário, pode ser desligado nas Configurações e pode ser reiniciado sem apagar as avaliações originais.
- **Correção explícita na conversa:** quando a mensagem seguinte contém uma correção reconhecível, a AlexIA registra a evidência e pode aplicar a orientação em conversas futuras, mesmo sem o usuário clicar em “Não útil”.
- **Uso na geração:** as orientações aplicáveis são recuperadas do SQLite e acrescentadas ao contexto do modelo local antes da próxima geração. Assim, elas também podem ser utilizadas em novas conversas. Em explicações gerais independentes, a AlexIA omite as estatísticas de satisfação e de aplicações do texto enviado ao modelo. A orientação para revisar uma resposta anterior só é enviada quando há sinal de correção na mensagem atual, inclusive em conversas com histórico; perguntas de continuidade não são correções. Os votos continuam disponíveis no painel.
- **Medição dos resultados:** a AlexIA registra as orientações presentes no prompt da geração que produziu a resposta final, após os cortes de contexto e eventuais novas tentativas. Uma orientação apenas selecionada, mas retirada antes da geração final, não conta como aplicação. Respostas determinísticas que substituem uma solução inválida também não contam. Quando você avalia uma resposta do modelo, o resultado é associado às orientações enviadas. As Configurações mostram aplicações e avaliações úteis ou não úteis; esses números não comprovam que o modelo obedeceu a uma orientação, nem que ela causou uma melhoria. As métricas anteriores a esta revisão são preservadas, mas não podem ser revalidadas sem os prompts históricos.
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
As conversas com o Qwen3 local são processadas no computador. O download inicial do modelo/runtime e as pesquisas opcionais do modo Híbrido exigem internet. A integração externa inclui pesquisa geral pela Tavily, pesquisa de canais pela YouTube Data API e Google Search Grounding opcional, que permanece desativado por padrão. OpenAI e Claude ainda não estão conectados. O sistema não envia o histórico completo, e a pesquisa é desativada no modo Local. A detecção de dados pessoais usa padrões conhecidos e não substitui a revisão do usuário.

## Fontes oficiais
- llama.cpp: https://github.com/ggml-org/llama.cpp/releases
- Qwen3-8B-GGUF: https://huggingface.co/Qwen/Qwen3-8B-GGUF


## Cautela factual em pesquisas históricas de aviação

- Para pesquisas que mencionem Santos Dumont, 14-Bis ou Demoiselle, a AlexIA prioriza fontes aeronáuticas, governamentais e museológicas. O domínio federal `gov.br` é tratado como host exato, evitando priorizar automaticamente qualquer subdomínio jornalístico apenas por terminar em `.gov.br`.
- O 14-Bis é descrito como biplano canard, com grande plano de sustentação frontal e pequena asa traseira. A formulação correta do marco de 1906 é "primeiro voo público bem-sucedido de um avião movido a motor a gasolina", conforme a ANAC; não o primeiro voo motorizado de asa fixa do mundo, pois a própria ANAC registra os voos motorizados dos irmãos Wright em 17/12/1903.
- O contexto separa o voo de 23/10/1906 (cerca de 60 m em Bagatelle, conquista da Taça Archdeacon) do voo posterior de 12/11/1906 (220 m em cerca de 21 s). Horários só são incluídos quando o trecho citado os vincula explicitamente à data correspondente.
- O Demoiselle é descrito como monoplano; sua cauda articulada em junta universal fazia as funções de profundor e leme, enquanto o controle de rolamento era realizado por torção das asas. O MUSAL registra seu uso como transporte pessoal preferido de Santos Dumont e a divulgação dos planos. A resposta não deve generalizar "competição e transporte aéreo" como objetivo principal sem fonte específica.
- Uma divergência de data na página de A União (23 e 26 de outubro) é identificada para que ela não seja usada como autoridade cronológica. Referências numéricas devem continuar alinhadas aos links exibidos no painel.
- As referências numéricas do texto devem corresponder aos identificadores das fontes entregues ao modelo; não podem ser inventadas, renumeradas ou associadas a afirmações que os trechos não comprovem.

## Integridade determinística das citações em pesquisas web

- Cada resultado recebe um identificador estável por resposta (`S01`, `S02` etc.). As fontes selecionadas para o contexto do Qwen são colocadas primeiro na mesma ordem em que aparecem no painel da interface; fontes adicionais continuam disponíveis no painel, identificadas como não enviadas ao modelo.
- O modelo deve copiar o marcador exato `[[SRC:S01]]` junto à afirmação sustentada pelo trecho. Ele não escolhe o número da referência nem fornece o link.
- Depois da geração, o backend valida cada marcador contra a lista de IDs realmente enviada ao modelo e o converte no número que corresponde à mesma fonte no painel. Marcadores desconhecidos, fontes que não foram enviadas e referências numéricas livres (`[8]`) são removidos, com aviso visível na resposta.
- O contexto agora recebe até quatro trechos de até 800 caracteres cada (antes eram 280), mantendo a pesquisa Tavily no modo Basic de um crédito por consulta e sem aumentar o contexto de 4.096 tokens.
- Testes cobrem a ordem das fontes, a estabilidade dos IDs, os trechos ampliados, a conversão de citações válidas, a remoção de referências inventadas e a compatibilidade com mensagens antigas.
- Limite importante: a validação garante que um marcador só pode apontar para uma fonte realmente enviada e que o número exibido corresponde ao link correto. Ela não prova automaticamente que o conteúdo dessa fonte sustenta semanticamente a frase; isso ainda depende da qualidade do trecho e da geração do modelo.

## Controle de qualidade de fontes históricas — 15/12/2026

- Consultas históricas identificadas pelo assunto agora usam uma política de evidências mais restrita. Os domínios institucionais, governamentais e museológicos configurados são priorizados; quando pelo menos um deles é encontrado, somente esses resultados são encaminhados ao Qwen e exibidos no painel.
- Se a pesquisa não encontra uma fonte desse conjunto, a AlexIA informa que não há evidência institucional suficiente, em vez de preencher as vagas com páginas arbitrárias.
- A consulta Tavily Basic inclui uma lista de exclusão para redes sociais e plataformas de vídeo em pesquisas históricas. A mesma lista é aplicada localmente, e a página de A União já identificada com divergência de data é removida dessas fontes.
- A preferência histórica do UOL foi restringida ao domínio editorial `economia.uol.com.br`; isso impede que subdomínios educacionais ou genéricos, como Brasil Escola, sejam aceitos automaticamente apenas por compartilharem o domínio `uol.com.br`.
- O contexto do Qwen deixou de conter instruções contraditórias de referência numérica. Agora solicita somente marcadores [[SRC:Snn]], que o backend converte para os números da interface.
- Os guardrails históricos explicitam que a cauda em junta universal e o controle de rolamento por torção das asas são características do Demoiselle, não devem ser atribuídas ao 14-Bis. Também separam a Taça Archdeacon de 23/10 do prêmio do Aeroclube da França de 12/11.
- A busca permanece em uma única chamada Tavily Basic por pergunta; sem Google/Gemini automático, sem aumento de contexto, VRAM ou camadas de GPU.

### Reforço das diferenças entre 14-Bis e Demoiselle — 15/12/2026

- O contexto histórico agora proíbe explicitamente atribuir ailerons ao Demoiselle: o controle lateral descrito para ele é por torção/empenamento das asas. Os ailerons mencionados nas cronologias de novembro de 1906 pertencem ao 14-Bis.
- O contexto também evita chamar 23/10/1906 de primeiro voo da aeronave sem qualificação: o marco a destacar é o voo público de cerca de 60 metros. Testes curtos anteriores, incluindo referências a setembro, só devem ser citados quando sustentados por uma fonte recuperada.
- Os testes de regressão verificam a rejeição de `brasilescola.uol.com.br` como fonte preferencial genérica e a preservação do domínio editorial da reportagem do UOL.

### Correção de apelido, cronologia e atribuição de fontes — 15/12/2026

- As instruções históricas identificam *Oiseau de Proie* (Ave de Rapina) como o nome documentado associado ao 14-Bis, mas exigem que ele apareça em uma fonte da pesquisa atual antes de ser mencionado. O apelido *Le Voleur* (O Ladrão) não deve ser inventado nem repetido sem evidência explícita.
- A orientação distingue o marco de 23/10/1906 do início da carreira aeronáutica de Santos Dumont: seu trabalho com balões e dirigíveis é anterior ao 14-Bis.
- A expressão histórica atribuída à ANAC só pode ser creditada à agência quando uma fonte da própria ANAC estiver incluída no conjunto apresentado ao modelo. Atribuições a instituições ausentes não devem ser geradas.
- O backend aplica uma proteção determinística adicional: remove apelidos não presentes nas fontes, elimina atribuições à ANAC sem fonte da agência e corrige a afirmação de que 23/10/1906 iniciou a carreira de Santos Dumont. A interface informa quando essas correções são aplicadas.
- Testes cobrem a remoção de afirmações não comprovadas, a preservação de atribuições quando a fonte institucional está presente e a não interferência em consultas sem relação com o assunto.

- Reivindicações sobre o Demoiselle como meio de transporte pessoal preferido, ou atribuições ao MUSAL/fontes museológicas, também exigem uma página de museu/MUSAL nos resultados atuais. O pós-processamento remove a frase quando essa fonte não aparece; testes verificam os cenários com e sem uma fonte museológica.

### Ajustes após o teste seguinte do 14-Bis/Demoiselle — 16/12/2026

- A validação de atribuição à ANAC agora reconhece construções como “segundo registros da ANAC” e também remove sentenças que começam atribuindo diretamente uma afirmação à agência quando nenhuma fonte ANAC está no painel.
- O pós-processamento remove comparações não sustentadas sobre o Demoiselle (por exemplo, “mais complexo e evoluído”), bem como conclusões causais sobre eficácia do projeto inferidas apenas de uma distância de voo maior.
- Marcadores numéricos isolados como `[1]` são removidos do texto da resposta e identificados no aviso das fontes, evitando referências soltas sem associação a uma afirmação.
- Quando a Tavily retorna o próprio endereço de um PDF como título, a AlexIA agora apresenta um rótulo neutro (por exemplo, “Documento PDF — mctic.gov.br”), sem inventar o título real do documento.
- Foram adicionados testes de regressão para a forma plural “registros da ANAC”, atribuições diretas, comparações sem suporte, conclusões de eficácia, citações órfãs e títulos de PDF que são apenas URLs.


### Correção da configuração canard e das inferências sobre o voo — 15/12/2026

- O contexto diferencia explicitamente o plano horizontal dianteiro da configuração canard e os ailerons: não são o mesmo componente nem exercem a mesma função.
- A orientação histórica informa que o aileron octogonal do 14-Bis foi introduzido após o voo de 23/10/1906 e instalado nas células externas das asas, não na parte dianteira.
- A resposta não deve concluir que o voo de 12/11/1906 indicou melhorias no projeto apenas por ter percorrido uma distância maior. Alterações entre os voos e resultados posteriores devem ser descritos separadamente, sem causalidade não declarada pela fonte.
- O pós-processamento corrige a confusão explícita entre canard e ailerons e remove a inferência causal não sustentada.
- Testes de regressão cobrem a frase observada no teste manual e a preservação dos dados objetivos de distância e duração.


### Validação CI após as correções canard/ailerons — 15/12/2026

- **258/258 testes automatizados Python aprovados**.
- Compilação Python: **OK**.
- Verificação de sintaxe JavaScript com Node.js: **OK**.
- CI de push #376 e CI da PR #377 concluídos com sucesso no commit `5d4500a5a8aaddb3cfcaff1ce7f4de4a4d6a7fc3`.
- A validação confirma o pós-processamento e as instruções por testes automatizados. Ainda falta repetir o teste manual no Windows com Qwen3-8B e Tavily real; a CI não comprova sozinha a qualidade semântica de toda geração do modelo.


## Correção de estouro de contexto em pesquisas históricas — 15/12/2026

- O erro ocorria porque uma regra histórica extensa era anexada integralmente ao contexto e permanecia protegida junto às fontes, mesmo depois da remoção de mensagens antigas e fontes adicionais.
- O contexto de pesquisa foi reduzido a instruções essenciais de evidência/citação e um bloco histórico compacto. Sínteses e consultas anexadas também passaram a ter limites de tamanho.
- Quando o orçamento apertar, o provedor local remove fontes adicionais e depois encurta instruções redundantes do cabeçalho de pesquisa; mantém a pergunta atual e pelo menos uma fonte identificada.
- O prompt de sistema de pesquisa continua responsável pelas regras essenciais de segurança, citação e uso de evidências. Não houve aumento da janela de contexto, do orçamento de saída, das camadas de GPU ou da reserva de memória.
- Testes verificam que instruções longas podem ser reduzidas sem remover a primeira fonte e que a geração ainda falha corretamente quando nem a pergunta, o cabeçalho mínimo e a evidência cabem.


### Validação CI da correção de contexto — 15/12/2026

- **259/259 testes automatizados Python aprovados**.
- Compilação dos módulos Python: **OK**.
- Verificação de sintaxe JavaScript com Node.js: **OK**.
- CI de push #392 e CI da PR #393 concluídos com sucesso no commit `6465dc74f3da0a97b453a49fd18ecf7b2b08b4c9`.
- Os testes confirmam que instruções redundantes do cabeçalho podem ser removidas antes da primeira fonte e que o erro continua sendo emitido quando nem o cabeçalho mínimo, a pergunta e a fonte cabem na janela.
- A validação manual com Qwen3-8B e Tavily no Windows ainda está pendente; os testes automatizados não substituem a execução real do modelo.


## Ciclo de vida das abas e encerramento da AlexIA

- A primeira aba conectada recebe autorização para usar a aplicação. As demais permanecem em espera e não podem enviar mensagens nem alterar dados até receberem autorização do backend.
- Cada aba recebe um identificador próprio. Ele é mantido em `sessionStorage`, permitindo que um reload recupere a mesma sessão sem transferir indevidamente o controle para uma aba em espera. Uma aba duplicada que herde o identificador recebe outro identificador no servidor.
- Minimizar o navegador, alternar de janela ou mudar para outra aba não encerra uma sessão: a coordenação depende da conexão WebSocket, não do evento de visibilidade da página.
- Quando uma conexão cai, o backend mantém a sessão reservada por 12 segundos para permitir uma reconexão. Depois que todas as sessões expiram, aguarda mais 3 segundos antes de iniciar o encerramento automático. Os intervalos reduzem encerramentos por reload ou interrupções breves, mas não são garantia contra qualquer suspensão do sistema ou falha prolongada de rede.
- O encerramento automático e o botão **Encerrar AlexIA** respeitam a reserva global de geração. Se houver uma solicitação local em andamento, o desligamento aguarda sua conclusão. O botão informa conflito em vez de interromper a resposta.
- Antes de parar o modelo, o backend confere o executável, o diretório de trabalho, o caminho do modelo GGUF e a porta configurada. Se a identidade do processo for ambígua ou não puder ser confirmada, preserva o processo e registra a falha; não encerra um PID por aproximação.
- O launcher executa `python -m backend.runner`, que registra o PID real do Uvicorn. O script de encerramento confere também o processo que realmente possui a porta 8765, sem confiar cegamente em um PID antigo.

A validação automatizada do commit `cfb7d0f75ab2668b6d449558895f1187b56b0cde` passou na CI #915 com **335/335 testes Python**, compilação dos módulos, benchmark determinístico de 1.000 iterações por etapa e verificação de sintaxe JavaScript. A suíte cobre registro e exclusividade de abas, duplicação de identificadores, reconexão após reload, queda abrupta simulada do WebSocket dentro da tolerância, expiração da sessão e retorno tardio sem recuperar o controle, promoção da aba em espera, encerramento automático e proteção durante geração. Os testes de queda/reconexão usam WebSockets simulados e não equivalem a uma interrupção física prolongada do transporte no navegador.

A validação manual no Windows foi concluída em 16/12/2026. Foram aprovados: uma única aba ativa com as demais em espera; recarregamento repetido sem perda de controle; organização e promoção sequencial de várias abas; alternância para outras páginas e minimização do navegador sem encerrar a AlexIA; encerramento automático após fechar a última aba; encerramento pelo botão fora de geração; bloqueio do botão durante uma geração sem interromper a resposta; encerramento pelo `Encerrar_AlexIA.bat`; e execução repetida do launcher sem criar outro backend ou outro servidor do modelo. O encerramento pelo BAT foi validado novamente após corrigir a identificação do Python do ambiente virtual. A simulação Offline do DevTools não foi considerada um teste de queda prolongada do WebSocket local.
