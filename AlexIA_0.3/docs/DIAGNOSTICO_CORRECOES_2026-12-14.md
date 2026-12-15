# Diagnóstico e correções — data, pesquisa externa, YouTube e HTTPS

**Data do incidente:** 14/12/2026  
**Branch:** `feature/alexia-0.4-research-learning`  
**Registro:** correção após os primeiros testes funcionais no Windows 11.

## 1. Resumo do incidente

Durante os testes foram observados quatro comportamentos:

1. A mensagem `Hoje é dia 14/12/2026` foi interpretada como pedido de pesquisa externa.
2. A pesquisa retornou `No results found` para os mecanismos `auto`, `google` e `bing`.
3. A leitura de páginas HTTPS falhou com `_PinnedHTTPSHandler object has no attribute _check_hostname`.
4. O modelo respondeu que ainda era 2025 e inventou informações sobre o canal do usuário e datas de publicação de vídeos.

Os sintomas não têm necessariamente uma única causa. Este registro separa os defeitos confirmados no código dos problemas que ainda podem depender do provedor de busca ou da rede local.

## 2. Causas e correções

### 2.1 A afirmação sobre a data acionava pesquisa externa

**Arquivo:** `backend/research/service.py`  
**Função:** `should_research()`

O reconhecimento de atualidade tratava a palavra `hoje` como sinal suficiente de pesquisa. Uma afirmação como `Hoje é dia 14/12/2026` podia acionar mecanismos externos mesmo sem uma pergunta ou solicitação de busca.

Também faltavam padrões para perguntas como `Qual foi o último vídeo do meu canal?`.

**Correção:** separar afirmações de data de pedidos que realmente precisam de informação externa. Perguntas que o relógio local pode resolver — como `Que dia é hoje?` e `Em que ano estamos?` — não iniciam pesquisa. Pedidos sobre último/mais recente vídeo, publicação, postagem, upload ou episódio passam a ser reconhecidos como pesquisa YouTube.

### 2.2 O manipulador HTTPS acessava um atributo incompatível

**Arquivo:** `backend/research/service.py`  
**Classe:** `_PinnedHTTPSHandler`

O método `https_open()` tentava acessar `self._check_hostname` e passar esse valor para `do_open()`. Esse atributo/argumento não faz parte da interface usada pelo `urllib.request.HTTPSHandler` nas versões de Python suportadas. O acesso falhava antes de a página HTTPS ser lida.

**Por que os testes anteriores não detectaram:** o teste verificava apenas se `_PinnedHTTPSHandler` estava presente no opener. Não executava `https_open()`; a linha defeituosa nunca era avaliada. A suíte anterior passou embora o caminho real estivesse quebrado.

**Correção:** remover o acesso a `_check_hostname` e passar o `SSLContext` configurado ao `do_open()`. A verificação de certificado e hostname continua sob controle do contexto SSL padrão. A conexão HTTPS continua usando o IP público previamente validado e mantém o hostname original em SNI/validação TLS.

**Segurança preservada:** a correção não desativa TLS, não aceita certificados inválidos e não libera conexões a endereços privados. A proteção de DNS/IP fixado permanece ativa. Proxies definidos automaticamente pelo ambiente continuam desabilitados nesse leitor, porque delegar a conexão a um proxy impediria a garantia de conectar ao IP que foi validado.

### 2.3 O modelo local não recebia a data atual

**Arquivo:** `backend/providers/local.py`  
**Função:** `generate_reply()`

O prompt principal descrevia o comportamento da AlexIA, mas não incluía data e hora atuais do computador. As datas armazenadas pelo SQLite servem à persistência e à ordenação das conversas; não eram uma referência temporal entregue ao modelo.

Um modelo local pode usar informações aprendidas durante o treinamento e responder com um ano antigo quando não recebe uma referência temporal explícita.

**Correção:** gerar um bloco temporal em cada solicitação usando `datetime.now().astimezone()`. O contexto contém data local, formato ISO, hora e deslocamento UTC do computador. A instrução do sistema determina que esse valor prevaleça sobre datas inferidas do treinamento ou de mensagens antigas.

A data não é fixada no código: será recalculada em cada geração, inclusive após a virada do dia e do ano.

### 2.4 A pesquisa de vídeos não reaproveitava o link do canal nem verificava suficientemente a origem

**Arquivos:** `backend/research/service.py` e `backend/api/routes.py`

A pesquisa usava principalmente o texto da pergunta atual. Quando o usuário enviava o link do canal em uma mensagem e perguntava pelo último vídeo em outra, o link anterior não era incluído automaticamente na nova consulta.

Além disso, os metadados do vídeo não eram usados para filtrar os resultados pelo canal indicado, nem havia uma regra explícita para ordenar datas de publicação interpretáveis. Isso permitia que o modelo recebesse resultados de canais parecidos e preenchesse lacunas com informações inventadas.

**Correção:**

- Recuperar o link do canal a partir das mensagens anteriores **do usuário**, não das respostas da própria AlexIA, quando a nova pergunta se refere a `meu canal`, `esse canal` ou a um link anteriormente enviado.
- Incluir a referência do canal na consulta de vídeos.
- Preservar os metadados `uploader_url`/`publisher_url` quando fornecidos pelo mecanismo.
- Filtrar resultados para o domínio YouTube e conferir o canal pelo URL do uploader quando disponível. Quando o mecanismo não fornece o URL do uploader, usar correspondência exata do nome normalizado com o handle conhecido. Handles terminados em números podem ter o sufixo numérico removido para comparar com o nome público.
- Ordenar os resultados que possuem datas ISO interpretáveis, do mais recente para o mais antigo.
- Se não for possível confirmar que os resultados pertencem ao canal fornecido, informar a limitação em vez de atribuir vídeos ao canal.
- Orientar o modelo a nunca inventar datas e a não declarar um vídeo como o último de todo o canal com base apenas em uma amostra de pesquisa. Quando apropriado, deve dizer que é o mais recente **entre os resultados encontrados**.

**Limitação conhecida:** uma busca na web retorna uma amostra, não necessariamente todo o histórico de uploads do canal. Datas ausentes ou em formato relativo podem não ser ordenáveis. A confirmação absoluta do último vídeo requer uma fonte que exponha a lista completa/ordenada de uploads do canal ou uma API oficial com essa capacidade.

## 3. Arquivos alterados

| Arquivo | Alteração |
|---|---|
| `backend/research/service.py` | Corrige detecção da intenção, recupera referências do canal, preserva URL do uploader, filtra/ordena vídeos e corrige o manipulador HTTPS. |
| `backend/api/routes.py` | Reaproveita o link anterior do canal em pesquisas YouTube e interrompe a atribuição quando não consegue confirmar a origem. |
| `backend/providers/local.py` | Injeta data, hora e fuso local em toda solicitação ao modelo. |
| `tests/test_research.py` | Adiciona regressões para data, último vídeo, histórico do canal, filtro/ordenação e execução real de `https_open()`. |
| `tests/test_local_provider.py` | Verifica a orientação temporal e a formatação de data/hora com fuso. |
| `tests/test_routes.py` | Verifica que o link do canal enviado anteriormente é usado ao pesquisar o último vídeo. |
| `docs/DIAGNOSTICO_CORRECOES_2026-12-14.md` | Registra sintomas, causas, soluções, limitações e roteiro de validação. |

## 4. Testes de regressão adicionados

- A afirmação `Hoje é dia 14/12/2026` não deve acionar pesquisa.
- `Que dia é hoje?` e `Em que ano estamos?` devem usar a data/hora local, sem pesquisa externa.
- `Qual foi o último vídeo do meu canal?` deve acionar pesquisa YouTube.
- O link do canal só pode ser recuperado de mensagem do usuário, não de texto escrito pela AlexIA.
- O link anterior deve ser incluído na consulta de vídeos.
- Resultados de outros canais e URLs de uploader divergentes devem ser excluídos.
- Vídeos com datas ISO válidas devem ser ordenados do mais novo para o mais antigo.
- O método `https_open()` deve executar sem acessar `_check_hostname`, mantendo o `SSLContext`.
- O bloco temporal deve respeitar data, hora e deslocamento UTC fornecidos.

## 5. O que o erro de pesquisa externa ainda pode significar

A mensagem `No results found` dos mecanismos não prova, isoladamente, que o Firewall do Windows bloqueou a AlexIA. Pode ocorrer por indisponibilidade temporária, limitação de requisições, mudanças no provedor, consulta sem correspondências ou restrições da rede.

A falha HTTPS descrita na seção 2.2 era um defeito confirmado no código e deve ser tratada separadamente. Após a correção, se a pesquisa continuar sem resultados, o diagnóstico deve verificar conectividade de saída, DNS, firewall, proxy/VPN e resposta atual do pacote `ddgs`. Não desative o firewall como tentativa genérica de correção.

## 6. Validação manual no Windows 11

Após atualizar a branch de desenvolvimento pelo GitHub Desktop e iniciar a AlexIA:

1. Pergunte: `Hoje é dia 14/12/2026`. A AlexIA não deve iniciar pesquisa externa por causa dessa afirmação.
2. Pergunte: `Meu Deus, em que ano estamos?`. A resposta deve usar a data do computador.
3. Envie o link de um canal do YouTube em uma mensagem.
4. Em outra mensagem, pergunte: `Qual foi o último vídeo do meu canal?`. A consulta deve reutilizar o link anterior, mostrar apenas resultados cuja origem possa ser associada ao canal e não inventar datas.
5. Teste uma pergunta de pesquisa web que retorne páginas HTTPS. A extração das páginas não deve gerar o erro `_check_hostname`.

Confira o título e a data diretamente no YouTube antes de considerar confirmado que um vídeo é o último de todo o canal.

## 7. Validação automatizada

A suíte anterior havia passado com 154 testes por versão de Python, mas não exercitava o caminho interno de `https_open()`. Esta rodada acrescentou testes específicos e a primeira execução passou a executar 162 testes.

Na primeira execução, o job Python 3.12 encontrou uma única expectativa desatualizada: o teste de nova tentativa esperava 1.280 tokens, mas o novo bloco temporal aumentou o prompt e a lógica reduziu corretamente o orçamento para 1.024 tokens, preservando espaço para o contexto. A expectativa do teste foi atualizada para refletir o novo limite seguro. A documentação e a nova execução da matriz serão atualizadas com o resultado final do GitHub Actions.

## 8. Histórico e reversão

Esta correção deve permanecer na branch `feature/alexia-0.4-research-learning`; não deve ser aplicada diretamente na `master`.

Para reverter somente esta rodada, use o commit desta correção no GitHub Desktop e faça um revert do commit (não apague manualmente os arquivos). A reversão mantém o histórico auditável. O hash final e o resultado da CI serão registrados após a publicação.


## 9. Nova arquitetura de consulta de canais pelo HTML do YouTube

A pesquisa de vídeos por DuckDuckGo não é adequada para responder com segurança qual é o último vídeo de um canal conhecido. O buscador devolve amostras, não o histórico de uploads.

A implementação distingue duas intenções:
- Pesquisa de vídeos por assunto continua usando o provedor genérico DDGS.
- Pergunta pelo último vídeo de um canal nomeado: o backend pesquisa o nome diretamente no YouTube, identifica um canal por correspondência exata (ou muito próxima e única), consulta a aba de vídeos e confirma o vídeo individualmente.

O módulo independente backend/research/youtube_provider.py utiliza somente a biblioteca padrão do Python:
- Faz consultas HTTP diretamente a páginas públicas do YouTube.
- Extrai ytInitialData e ytInitialPlayerResponse com leitura balanceada de chaves.
- Interpreta channelRenderer/videoRenderer e lockupViewModel.
- Confere o ID do canal informado pelo player antes de atribuir o upload.
- Usa publishDate/uploadDate quando disponíveis. Não converte rótulos relativos como "há 5 meses" em datas exatas.
- Não baixa vídeos nem miniaturas, não utiliza chave nem consome cota da YouTube Data API.

O backend monta a resposta diretamente com os metadados confirmados, sem pedir ao modelo local que escolha o vídeo mais recente.

### Limitações explícitas desta primeira versão

- A consulta principal lê a aba /videos. Shorts e transmissões em abas próprias ainda exigem ampliação e testes dedicados; a resposta identifica o vídeo mais recente encontrado na aba de vídeos, não garante cobrir todos os tipos de publicação.
- O HTML e os objetos internos do YouTube não são uma API pública estável. Alterações de estrutura, bloqueios, consentimento ou limites podem interromper a consulta.
- A pesquisa por nome exige correspondência forte. Se houver ambiguidade, a AlexIA informa a dúvida; não escolhe o primeiro resultado.
- A data absoluta pode não estar disponível no HTML. Nesse caso, título e link são retornados após validação, mas a data não será inventada.

### Preparação para uma API pública futura

O provedor não depende de FastAPI, banco de dados, memória ou modelo local. A função fetch_latest_video() recebe uma referência de canal e retorna um objeto estruturado. Essa separação permite reutilização por uma API pública.

A API pública deverá adicionar autenticação, rate limiting por usuário/chave, cache compartilhado, limites de concorrência, proteção contra abuso, observabilidade e política de uso. A implementação atual continua sendo um componente privado da AlexIA.

