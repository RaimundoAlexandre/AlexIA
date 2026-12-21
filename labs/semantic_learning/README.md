# SINAPSE antes da resposta com Qwen3.5-4B

O ensaio usa somente o laboratório da branch `experiment/p04-semantic-lab`.
Feche a AlexIA. No PowerShell 5.1, a partir de qualquer pasta, execute o bloco inteiro.

```powershell
& {
    $base = "$HOME\Documents\GitHub"
    $lab = "$base\AlexIA-laboratorio"
    git -C $lab fetch origin experiment/p04-semantic-lab
    if ($LASTEXITCODE -ne 0) { throw "Falha no fetch do laboratorio." }
    git -C $lab switch --detach FETCH_HEAD
    if ($LASTEXITCODE -ne 0) { throw "Falha ao atualizar o laboratorio." }
    & "$base\AlexIA\.venv\Scripts\python.exe" -I -B "$lab\labs\semantic_learning\compare.py" --executar --somente-4b
}
```

O Python e o runtime vêm da instalação vizinha. A opção `--somente-4b` dispensa o
GGUF 8B. O 4B é baixado no laboratório somente se faltar. Sem Tavily e sem
instalação de pacotes. Cada execução cria seu próprio SQLite experimental e
`Logs/comparacao-*/report.json`. A base da aplicação não é aberta.

## O que mudou e como conferir

- O relatório anterior do 4B mostrou dois fatos gravados. As alegações entraram
  em `scope`, a contestação de um fato trouxe dois alvos e a pergunta após o
  reinício virou um pedido de esclarecimento. O novo fluxo consulta SQLite antes
  da primeira inferência, após bloquear dados privados e entradas inválidas.
- O índice temporário FTS5 contém entidade, relação e contexto. É reconstruído
  na abertura e após mudanças de outra conexão. Sem FTS5, a busca por palavras
  percorre as chaves. A pré-seleção é lexical, com até 32 candidatos e 4 fatos no
  prompt. Nomes alternativos sem palavras em comum podem escapar. O modelo
  interpreta o sentido, escolhe até dois fatos ou solicita um novo plano.
- O relatório real de 20/12 (execução 164729) passou 5/14 critérios. A busca
  encontrou os IDs corretos na correção e no reinício, mas a segunda inferência
  `coverage` rejeitou a seleção. Retiramos esse veto. A seleção já identifica
  os fatos pertinentes. Uma leitura local bem-sucedida usa uma inferência.
  O Python verifica IDs e nomes explícitos, detecta contestações inequívocas
  e impede omissões de entidades conhecidas na leitura. Pedidos mistos de
  revisão e leitura seguem para um plano por item. Em uma pergunta factual
  identificável que recebeu esclarecimento indevido, há uma tentativa com
  esquema apenas de fatos. Esses mecanismos não garantem interpretação
  universal e nomes alternativos ainda podem falhar. Uma segunda execução
  real mostrou que a extração em lote omitiu um item com fontes presentes.
  Somente itens omitidos recebem uma tentativa isolada sobre as mesmas
  evidências. Nenhuma nova pesquisa é feita e a revisão de prova permanece
  obrigatória. Uma cortesia isolada recebe contexto vazio, evitando que o
  histórico factual contamine a resposta social.
  Uma contestação bloqueia o uso do fato
  até revalidação. Apenas evidências aprovadas atualizam o registro e o diário.
  A resposta local usa o valor lido no SQLite. O aprendizado ocorre na memória
  externa e os pesos permanecem fixos.
- Confira `events` e `retrieval` em cada turno. `sinapse_lookup` vem antes de
  `select_memory` ou `interpret`. Compare os IDs recuperados, propostos e usados
  com os eventos válidos. `selective_correction` cobra a troca do evento certo,
  `reject_false_correction` exige rejeitar uma contestação falsa e
  `persistent_recall` exige os dois últimos eventos em outro processo sem busca.
  `identity` verifica o escopo vazio dos dois nomes aleatórios sem homônimos.
- O teste usa documentos sintéticos. Os sete casos de semântica agora passam
  pelo coordenador com banco vazio. O relatório inclui `flow_version=memory-first-v3`
  e a revisão Git para distinguir resultados anteriores.
  O resultado anterior do modelo bruto não é diretamente comparável. Os 14
  critérios do ciclo são verificações funcionais, sem estimativa de acerto geral.
- Verificações locais com SQLite real, respostas programadas e processos
  separados passaram. Na cópia do banco anterior do 4B, a pergunta dupla
  recuperou os dois registros, a contestação recuperou um e a troca de tema,
  nenhum. Na cópia antiga do 8B, os prefixos gravados nos nomes impediram a
  recuperação completa. Não há migração retroativa. O novo ensaio com os
  pesos reais e medição da GPU permanece pendente.

## Revisão após o teste real v2

O relatório da revisão 89f4b6e registrou 8/14 critérios. Pela primeira vez os
eventos 2 e 3 foram efetivamente utilizados após reinício, com uma inferência e
zero buscas. A consulta anterior ao modelo, a privacidade e as categorias
também passaram. A primeira entidade do lote foi confundida com o valor
alegado, a contestação explícita trouxe um alvo anterior e a consulta
contextual tentou revalidar a entidade errada. A avaliação semântica marcou
como incorreta a relação inglesa `creator` mesmo quando a entidade era certa.

- Perguntas factuais explícitas usam o esquema de fatos desde a primeira
  inferência. Conversa, pedidos de conselho e cortesias continuam com o fluxo
  conversacional. Afirmações simples fornecem trechos literais separados
  de entidade e valor; inversão ou omissão provoca um único reparo. Não há
  regras por entidade ou assunto.
- Uma contestação explicitamente nomeada não carrega alvos históricos
  desnecessários. Uma pergunta simples com seleção indevida de revisão não
  dispara pesquisa. Alegação divergente, impugnação ou fonte explícita
  continuam obrigando verificação.
- O caminho de leitura antes da resposta e a prova para gravação foram
  preservados. O teste de regressão reproduz as decisões erradas observadas
  e exige o ciclo de 14 verificações e os sete casos semânticos. Ele usa
  respostas programadas, SQLite real e teste adicional de processo separado;
  a aprovação real depende do Qwen, que não está instalado no ambiente
  de desenvolvimento.
- Para repetir exatamente os nomes aleatórios da execução anterior, acrescente
  `--repetir-ultimo` à linha de execução. Nenhuma resposta anterior é passada
  ao modelo e o banco novo começa vazio. O modo padrão continua com nomes
  inéditos. O teste repetido não substitui uma avaliação com nomes novos.

### Referências investigadas

Os relatos de [busca vazia no OpenClaw](https://github.com/openclaw/openclaw/issues/74036),
[injeção de memórias no Open WebUI](https://github.com/open-webui/open-webui/issues/30234)
e [invalidação de fatos no Graphiti](https://github.com/getzep/graphiti/issues/1728)
orientaram os testes de relevância e isolamento de correções.
A busca usa [SQLite FTS5](https://sqlite.org/fts5.html) sem outro modelo residente.

---

# Comparação local entre Qwen3-8B e Qwen3.5-4B

A comparação pertence exclusivamente a `experiment/p04-semantic-lab`. Execute com a AlexIA fechada.
No PowerShell 5.1, de qualquer pasta, com os dois diretórios irmãos existentes em Documents/GitHub:

```powershell
& {
    $base = "$HOME\Documents\GitHub"
    $lab = "$base\AlexIA-laboratorio"
    git -C $lab fetch origin experiment/p04-semantic-lab
    if ($LASTEXITCODE -ne 0) { throw "Falha ao atualizar o laboratorio." }
    git -C $lab switch --detach FETCH_HEAD
    if ($LASTEXITCODE -ne 0) { throw "Falha ao selecionar a revisao do laboratorio." }
    & "$base\AlexIA\.venv\Scripts\python.exe" -I -B "$lab\labs\semantic_learning\compare.py" --executar
}
```

Após atualizar, a última linha de execução com as variáveis definidas basta para repetir.
O script determina a instalação vizinha pelo próprio caminho. Para outra estrutura,
informe `--instalacao` com o diretório absoluto da AlexIA. Não execute instaladores.
O script usa o Python, o llama.cpp e o modelo atual existentes. Verifica o SHA-256
dos dois GGUF antes de iniciar. O [4B Q4_K_M do LM Studio](https://huggingface.co/lmstudio-community/Qwen3.5-4B-GGUF/blob/main/Qwen3.5-4B-Q4_K_M.gguf)
ocupa 2,71 GB em disco e fica em `Modelos/Geral` no laboratório. O único acesso
externo previsto pelo ensaio é o download do 4B se ausente. O arquivo parcial
fica disponível para retomar uma interrupção. A referência do [8B](https://huggingface.co/Qwen/Qwen3-8B-GGUF/blob/main/Qwen3-8B-Q4_K_M.gguf)
é a mesma do instalador original. Os modelos rodam um por vez, cada um com uma
porta local livre e identidade confirmada via /props.

## Interpretação do relatório

Arquivo `Logs/comparacao-*/report.json` no laboratório. Um único arquivo reúne as
duas execuções, perguntas de interpretação, erros por etapa, configurações,
contagens, estado de memória, tempos e medições. Logs locais e SQLite ficam
separados por modelo. O projeto original continua sem alterações.

- Mesmas perguntas e fontes controladas, mesmas entidades inéditas e valores sorteados
  para ambos. Contexto 4096, uma solicitação por vez, seed 42, modo rápido solicitado
  pelo template, temperatura 0,7, top-p 0,8, top-k 20, limite de 720 tokens por saída.
- Semântica em sete casos independentes com histórico controlado. A avaliação inclui
  duas mensagens sociais, desambiguação pelo anime, contestação seletiva, mudança de
  assunto, dois alvos e referência à praia. O gabarito lexical fica só no avaliador.
  Uma paráfrase válida pode escapar dele. Confira os campos devolvidos antes de
  atribuir uma falha ao Qwen. A pontuação social mede intenção e resposta não vazia.
- Quatorze critérios do ciclo avaliam ausência inicial, interação social, lote, correção
  verificada, contexto, contestação falsa sem URL, privacidade, orçamento, diário,
  classificação e reutilização por paráfrase após reiniciar Python e llama.cpp.
  O processo de recuperação recebe apenas os nomes consultados e usa SQLite local
  sem histórico nem busca. O corpus substitui a Internet para eliminar custo e
  variação das fontes. Este teste não avalia qualidade do Tavily ou autoridade real.
- Picos amostrados do sistema inteiro, aproximadamente uma vez por segundo, incluindo
  inicialização e reinício. Aumentos desde o início de cada modelo e uso após fechar
  aparecem no JSON. Cargas externas e picos entre amostras afetam a precisão.
  A reserva desejada é 20% de RAM e VRAM, registrada à parte do resultado funcional.
  Os pisos de interrupção entre etapas são 1536 MiB e 512 MiB respectivamente.
  A mediana considera turnos com inferência na primeira sessão, sem o carregamento.
  Falha de transporte ou falta de telemetria da GPU impede aprovação completa.
- Um resultado positivo é limitado a esta bateria. Verificar em especial se os
  valores antigos foram substituídos e se o novo chat recuperou os dois fatos.
  Sem prova do ciclo completo, não adotar outro modelo pela velocidade.

## Auditoria da preparação anterior

O carregador havia fixado 4,5 GB como tamanho mínimo e as requisições identificavam
sempre o 8B. O laboratório agora aceita o artefato previamente verificado e confirma
a identidade do modelo em execução. Na simulação do ciclo com processos separados,
a reutilização imediata da porta falhou. Cada nova instância da comparação solicita
uma porta disponível. Foram executados 28 testes locais, além de uma simulação HTTP
com SQLite e reinícios reais de processos em Linux. As respostas do servidor nessa
simulação eram roteirizadas. Falta o ensaio com os dois GGUF e a GPU do usuário.

---

# Laboratório isolado P04 — ciclo básico

Status: **regressões locais aprovadas, validação com Qwen real pendente.**
A branch principal de desenvolvimento P04 e a instalação original não foram alteradas.
Sem treinamento dos pesos, novos modelos, novas dependências ou aumento do contexto de 4096 tokens.

## Executar a prova controlada (Windows, PowerShell 5.1)

Feche a AlexIA original, use o ambiente Python e modelo já instalados nela.
O worktree AlexIA-laboratorio já deve existir conforme as execuções anteriores.

```powershell
cd "$HOME\Documents\GitHub\AlexIA"
git -C ..\AlexIA-laboratorio fetch origin experiment/p04-semantic-lab:refs/remotes/origin/experiment/p04-semantic-lab
git -C ..\AlexIA-laboratorio switch --detach origin/experiment/p04-semantic-lab
.\.venv\Scripts\python.exe -I ..\AlexIA-laboratorio\labs\semantic_learning\run_controlled.py --instalacao (Get-Location).Path --executar --internet
```

Remover `--internet` executa exclusivamente com Qwen real, SQLite real e fontes
sintéticas locais, sem Tavily. Com a opção, uma consulta real a uma página oficial
só ocorre se **todos** os critérios controlados passarem. O relatório fica em
`AlexIA-laboratorio/Logs/aprendizado-controlado-*/report.json`. Enviar esse arquivo.
Não executar instalador; nenhum download de modelo necessário. O teste fecha o
servidor experimental e abre outro em um processo novo para a recuperação.
Não usa conversas reais e não altera o banco original.

## Gate de aceitação e auditoria

Correção após 962495a: o Python em modo isolado (`-I`) não inclui a pasta do
script no caminho de importação. O ponto de entrada agora insere somente a pasta
do laboratório antes de importar os módulos locais. O teste via subprocesso
com `-I --help` reproduz a falha anterior sem precisar carregar o modelo.

O relatório de 20/12/2026 11:22 demonstrou aprendizado de Python e Linux, mas não
aprovou o ciclo. A avaliação rejeitava incorretamente o nome completo de Linus
Benedict Torvalds. Contestação e fonte explícita também acionaram Linux sem pedido.
Novas categorias, contexto e recuperação foram bloqueados por `unbound_url`.
Sem o JSON bruto gerado, não é possível atribuir esse erro exclusivamente ao Qwen.
O contrato misturava interpretação, URLs, identidade, busca e todo o índice.
A comparação direta mostrou que o modelo conseguia mencionar os criadores em ambos
os samplings, sem demonstrar aprendizado.

Revisão atual:
- Comunicação e contexto: Qwen produz a intenção e alvos. Contexto limitado a
  mensagens recentes e alvos anteriores, sem as fontes/respostas factuais antigas.
  Checagem de cobertura considera omissões e alvos extras em todas as listas.
- Pesquisa: Python extrai links literais do usuário, nunca links produzidos pelo
  modelo. Até três páginas para um alvo; pesquisa aberta, sem lista de domínios
  imposta ao buscador, mantendo validação de autoridade; Wikipédia em pt/en.
  Seleção do trecho com maior cobertura lexical entre resumo e página.
- Memória: chave exata primeiro; quando necessário, candidatos por termos de
  entidade e escolha semântica pelo Qwen, preservando a identidade canônica.
  Não enviar valores armazenados ou todo o índice na interpretação.
- Aprendizado: provas independentes ou uma fonte oficial competente, verificação
  semântica e literal, gravação transacional do fato e evento; corrigido o
  comportamento de fatos contestados sem evidência nova (preservar histórico,
  impedir reutilização automática até revalidar sob demanda).
- Validação: gerar cinco nomes aleatórios a cada execução, dois alvos de categorias
  diferentes e uma alteração de fonte controlada. Exigir ausência de resposta
  factual antes do aprendizado, dois fatos persistidos, correção efetivamente
  diferente, consulta contextual, saudação/agradecimento, privacidade, diário
  de três eventos e recuperação por paráfrase em novo processo Python e llama.cpp
  sem pesquisa ou histórico. Não se concede crédito por respostas pré-treinadas.
- 21 regressões com transporte simulado e uma verificação real de inicialização com `python -I` aprovadas no ambiente de desenvolvimento.
  Inspeção estática pyflakes aprovada. O modelo GGUF não está disponível nesse
  ambiente; só a execução acima mede a qualidade do Qwen, tempo e hardware reais.
  O ensaio limita chamadas Qwen a 36 por instância, sem paralelismo, e monitora
  RAM/VRAM antes de cada inferência. O alvo de reserva de 20% continua o mesmo;
  os pisos de parada experimentais não são uma garantia contra picos ou travamentos.

Limitações: a pesquisa real conserva a política existente de autoridade
conhecida, portanto não prova a oficialidade de qualquer domínio desconhecido;
fontes sintéticas apenas comprovam o mecanismo, não a classificação de autoridade
real. Recuperação aproximada ainda exige algum termo de entidade compartilhado;
sem comprovação de escala nem suporte arbitrário a aliases. Dois alvos por turno;
não é ainda um chat de uso geral completo. Dados pessoais bloqueados por filtros
conhecidos, não garantia exaustiva de privacidade. Não integrar até validação real
e revisão dos resultados. O modo anterior permanece disponível apenas para
comparação histórica.

---

## Histórico dos experimentos anteriores (procedimentos antigos, não repetir)

# Laboratório semântico P04 (isolado)

**Hipótese**, ainda não uma solução validada em campo: Qwen interpreta toda mensagem
e o contexto, identifica os alvos e resolve referências sem roteadores por assunto.
Python executa apenas operações autorizadas, controla esquema, orçamento, fontes,
segurança, persistência e entrega. Não usa routes.py, question_analyzer para roteamento,
knowledge_universal ou o coordenador de aprendizado do projeto. Reutiliza somente a
taxonomia aprovada, transportes locais/Tavily e a política de autoridade de fontes.

## Experimento

- Um prompt de interpretação com contexto temporário e índice de fatos públicos.
- Para fatos existentes, recuperação local com referência canônica; um Qwen, zero Tavily.
- Para lacunas e contestações, até duas pesquisas sob demanda; Qwen extrai valores,
  uma segunda inferência isolada reavalia suporte, conflitos e cópias. Python aceita apenas
  IDs realmente recebidos, uma fonte oficial competente ou duas de editores distintos,
  rejeita trechos muito semelhantes, exige ancoragem literal do valor em pelo menos
  uma fonte e grava fato + evento de evidência atomicamente. Não há exigência de
  que sujeito, propriedade e valor estejam repetidos literalmente na mesma frase.
- O armazenamento experimental não é uma migração da SINAPSE: SQLite separado,
  com projeção e diário, pelo qual é possível auditar a decisão e recuperar fatos sem
  o histórico. Não grava mensagens. TTL inicial experimental: 3650 dias para
  fatos classificados como estáveis e 30 dias para variáveis; revisão sob demanda.
- Conversas de teste são sintéticas. Dados pessoais identificáveis por filtros são
  bloqueados antes do modelo e da rede; conteúdo externo é tratado como dado.
- Sem segundo modelo, treinamento, novos pacotes ou mudança dos 4096 tokens.
  Máximos: seis chamadas reais ao Tavily no ensaio, 24 chamadas Qwen na execução
  principal (limite independente da recuperação, dois turnos locais), dois alvos
  por turno; sem retry automático. Qwen usa porta 8082 e o modelo/runtime já
  instalado; fecha somente seu processo. Não iniciar com a AlexIA original aberta.

## Executar no Windows, a partir da pasta original

```powershell
git fetch origin experiment/p04-semantic-lab
git worktree add --detach ..\AlexIA-laboratorio origin/experiment/p04-semantic-lab
.\.venv\Scripts\python.exe -I ..\AlexIA-laboratorio\labs\semantic_learning\run.py --instalacao (Get-Location).Path --executar
```

Se o primeiro fetch não criar a referência remota, use
`git fetch origin experiment/p04-semantic-lab:refs/remotes/origin/experiment/p04-semantic-lab`.
O script grava somente em `AlexIA-laboratorio/Logs/laboratorio-semantico-*/`.
Enviar `report.json`; o banco experimental e o log llama.cpp permanecem nessa pasta.
O trabalho da branch P04 não muda; nenhuma conversa, configuração ou SINAPSE original
é escrita. O runtime e o .env originais são lidos. A API de pesquisa usa a chave já
configurada, respeitando a cota da conta do usuário.

## Critério de aceitação

O relatório tem aprovação somente se todos os casos passarem: dois fatos na mesma
mensagem (incluindo alegação falsa); contestação com pesquisa fresca e resposta
verificada; página oficial indicada; geografia e astronomia inéditas; referência
contextual; agradecimento sem pesquisa; privacidade sem inferência, busca ou gravação;
recuperação em novo processo Python, sem histórico e sem Tavily. O servidor Qwen
permanece carregado durante o novo processo por eficiência; não se afirma que houve
reinício do runtime llama.cpp. Registrar tempo por turno, número de chamadas, tokens,
RAM e VRAM inicial/final. Comparar com o relatório real anterior, considerando que
a revisão semântica independente acrescenta uma inferência quando há pesquisa:
não prometemos ganho de latência nem uso de pico até medir.

## Limitações a verificar antes de qualquer integração

- O modelo de 8B pode errar classificação, evidências ou referência mesmo com dois
  prompts distintos; revisões pelo mesmo modelo não são independência de modelos.
  Independência de publicadores e verificações técnicas continuam obrigatórias.
- A autoridade oficial é restrita ao registro existente; fontes oficiais ainda
  desconhecidas não ganham confiança automática. Detectar reprodução parafraseada
  entre editores e injeções sofisticadas permanece imperfeito.
- A política de privacidade não é exaustiva; não usar conversas pessoais no laboratório.
  O protótipo exercita fatos públicos atômicos, não todas as funções de chat ou
  memória privada. Qualidade semântica, frescor, métricas e comportamento geral
  precisam de novos testes além dos casos iniciais antes de integrar.
- Falhas de confirmação não apagam fatos anteriores; reavaliação futura de fatos
  contestados, aliases em larga escala e integração com o esquema original ainda
  precisam de decisão e testes. Não há base para anunciar aprendizado universal
  comprovado neste estágio.
- O laboratório oferece sete regressões locais de segurança/coerência com
  transportes simulados. Só o ensaio real acima pode aprovar a hipótese inicial.

## Auditoria do primeiro relatório real e revisão 2

O primeiro ensaio real foi reprovado (3 de 9 critérios). Uma página oficial
confirmou e persistiu o criador de Python; recuperação parcial em outro
processo comprovada. A privacidade e os limites foram aprovados. Lote,
contestação e agradecimento falharam com `plan_action` (respostas concluídas
de 25, 25 e 15 tokens); isso não identifica o conteúdo exato do plano, que
não foi registrado. Canadá/Terra foram interpretados, mas receberam zero
fontes elegíveis. O relatório não distingue zero resultados de resultados
rejeitados. O contexto resolveu Terra; a recuperação apresentou somente
Python e chamou esse subconjunto de verified. A revisão não afirma que
essas são as causas exatas da saída do Qwen ou do Tavily.

Defeitos demonstráveis e correções:
- Contrato factual exemplificava uma lista vazia e exigia simultaneamente
  ação, lista e resposta vazia. Novo contrato discriminado com lista não
  vazia para fatos e resposta para social/ambíguo; esquema JSON no transporte
  llama.cpp e validação independente no Python. Uma única nova interpretação
  se houver falha de estrutura/cobertura; diagnóstico de ação, cardinalidade
  e motivo, sem despejar texto do modelo. Se o runtime rejeitar explicitamente
  o esquema, há uma tentativa sem a restrição e o fato fica no relatório.
- Busca aberta e filtro fechado estavam desalinhados. Buscar nos publicadores
  já elegíveis (incluindo domínio oficial conhecido), solicitar conteúdo
  completo e preservar o texto de resumo ou de página que seja utilizável.
  Normalizar separadores da propriedade; escopo é um nome qualificador, não
  um tipo genérico. Contabilizar candidatos, domínios e rejeições.
  Valor traduzido precisa de âncoras literais em todas as fontes selecionadas
  e revisão semântica, não apenas uma tradução produzida pelo modelo.
- Uma saída de um único alvo passou como conclusão de um pedido múltiplo.
  Verificação semântica de cobertura dos planos de um alvo antes de operar,
  sem regras de assuntos. Se o modelo continuar omitindo alvo, não confirmar
  sucesso. Duas inferências na recuperação de alvo único em vez de uma; o
  custo adicional é deliberado e será medido.
- Controle experimental: interromper antes de iniciar a próxima etapa se
  houver menos de 1536 MB de RAM livre ou 512 MB de VRAM livre (quando
  monitorada). Não se trata de garantia contra travamento; não altera
  configurações GPU, modelo, nem a instalação original.

O primeiro ensaio registrou RAM de 78,9% a 79,2% e VRAM livre de 1433 a
1411 MB (fotos de início/fim, não pico). A segunda revisão inclui snapshots
por etapa, registro de uso de esquema, tokens e tentativas. O teto continua
seis requisições Tavily e 24 chamadas Qwen no ensaio principal.
Validar uma nova execução no Windows; se o modelo ainda não atender aos
critérios, investigar alternativas locais compatíveis em vez de atribuir
toda falha à arquitetura ou ampliar regras específicas. Nenhuma integração
com a branch P04 autorizada.

Referência do transporte: https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md
(documentação do suporte a esquemas JSON; compatibilidade com a build
instalada precisa ser confirmada pelo relatório).

### Comparação com o modelo sem o coordenador

O laboratório usava geração greedy (temperatura 0, top-p 1). A documentação
do Qwen3-8B recomenda, no modo sem thinking, temperatura 0,7, top-p 0,8,
top-k 20 e min-p 0. Alteração **apenas no laboratório** para esses parâmetros
com seed fixo para reduzir variabilidade. Não é prova de que sampling
causou as falhas; o mesmo modelo/quantização/runtime deve ser comparado.
Após as etapas, se houver orçamento e hardware disponível, executar duas
consultas diretas sem esquema, SINAPSE ou Tavily (greedy e recomendado).
Registrar somente presença dos nomes esperados e comprimento da resposta,
sem gravar a saída bruta. Essa comparação diagnóstica não conta como prova
de aprendizado ou correção factual e não substitui os critérios de aprovação.
Fonte: https://huggingface.co/Qwen/Qwen3-8B (Best Practices).


### Revisão memory-first-v4 (relatório real de 20/12/2026)

O relatório v3 registrou a entidade como uma expressão nominal completa,
e depois como nome simples na correção; a propriedade também mudou de
"criada por" para "criador". Isso gerou duas chaves e deixou o fato antigo
disponível. A segunda entidade foi registrada com a relação "é".
A revisão normaliza a identidade com os trechos gramaticais explícitos e
o nome literal, antes de consultar/operar na tabela de fatos. Expressões
ambíguas permanecem sob interpretação semântica; não há catálogo de nomes
de assuntos nem alteração na classificação aprovada. Uma seleção de
memória conflitante com a relação explícita volta à interpretação.
A contestação mantém a pergunta anterior pertinente, sem a resposta
possivelmente incorreta, e usa a relação já registrada no contexto quando
unívoca. Escopo de tipo genérico é expandido somente quando o título
literal está no contexto de maneira inequívoca. Saudações não exigem pesquisa.

Regressão: reproduz as saídas semânticas observadas no último relatório
(full noun phrases, copula, escopo genérico, verificação sem relação),
confirma atualização em vez de inserção duplicada, recuperação após
reabertura e ausência do valor substituído. O critério do diário exige
também exatamente dois fatos, e o de identidade exige os nomes canônicos.
São testes locais de Python/SQLite com respostas Qwen simuladas. Ainda
é necessária a execução com o Qwen3.5-4B real no Windows; não há aprovação
do aprendizado em produção nem migração de bancos antigos. O ensaio
cria um banco separado a cada execução. Mantidos 4096 tokens, limite de
chamadas, fontes, pastas de relatório e projeto original intacto.

### Validação real após aprovação v4

`live_4b.py --executar` usa somente o Qwen3.5-4B já instalado no
laboratório (verificação SHA-256, sem download). Não repete o corpus
sintético. Exige Tavily configurado na instalação original, lida em modo
somente leitura. Conversa natural, busca aberta, fonte oficial, retomada
contextual, mudança de assunto, contestação falsa e duas novas conversas
sem rede após reiniciar o servidor e reabrir o SQLite experimental.
Valores esperados são usados apenas na avaliação. Até seis chamadas
Tavily permitidas; nenhuma chamada de busca no segundo servidor.
Relatório em `Logs/validacao-real-*/report.json`. As métricas de hardware
neste roteiro são amostras por turno, não monitoramento contínuo.
O teste automatizado do roteiro simula Qwen e Tavily e usa SQLite real;
a validação de campo requer a execução no Windows.

### Revisão v5 – pesquisa aberta, mudança de assunto e categorias

Os relatórios reais do commit 574cdf4 (20/12/2026) confirmaram:
6/11 critérios; aprendizado do Python pela documentação oficial e
recuperação em novo processo aprovados. Busca aberta do Python: 8
resultados, zero elegíveis (7 publicadores rejeitados e 1 URL inválida).
Busca da Austrália: 8 resultados, zero elegíveis. O Qwen desviou a
pergunta após "Mudando de assunto" para uma resposta não verificada;
a primeira classificação de Python foi Educação/Gramática.

- Busca restrita aos domínios compatíveis com a política de fontes já
  existente, priorizando domínios oficiais conhecidos, Wikipedia PT/EN
  e publicadores confiáveis. Alternativa de busca apenas se faltarem
  publicadores elegíveis, respeitando seis chamadas Tavily. Não aceita
  fontes desconhecidas como oficiais, nem usa a alegação como resposta.
  Trechos ordenados por relevância e publisher deduplicado.
- Marcadores de troca de assunto não invalidam a pergunta factual; o
  histórico não contamina a interpretação do novo assunto.
- Classificação orientada ao tipo da entidade; a revisão factual
  também pode corrigir a categoria/subcategoria usando âncora literal
  de evidência aceita. Categoria válida conforme taxonomia controlada.
  Sem âncora válida, mantém a categoria proposta ou já armazenada.
- Ensaio real passa a verificar explicitamente a categoria persistida.
  Variantes Camberra/Canberra são aceitas no gabarito do teste, não
  como regras de aprendizado. Mantidos memória primeiro, privacidade,
  verificação das fontes, 4096 tokens e projeto original inalterado.

Referência da API: https://docs.tavily.com/documentation/api-reference/endpoint/search
(`include_domains`, `include_domains_mode=restrict`).
66 testes locais aprovados com simulações e SQLite real; reteste real
necessário para verificar resultados e qualidade semântica do Qwen.

### Checkpoint v5 aprovado e ensaio ampliado

Checkpoint imutável aprovado no computador do usuário:
`8803c500adeb561c2a7166db4870d4da066e0028` (12/12 critérios reais,
4 chamadas Tavily, 15 inferências na conversa + 2 após reinício,
amostras máximas 11629 MiB RAM / 4433 MiB VRAM, reserva de 20% atendida).
Esse commit mantém-se no histórico; pode ser selecionado diretamente.
Não foi modificado o coordenador, a busca, o armazenamento, a taxonomia,
o modelo nem a instalação original nesta revisão.

`extended_4b.py --executar`: 14 turnos de uma conversa, três novos chats
após reinício do servidor e reabertura do SQLite, 20 critérios incluindo
identidades, orçamento e consulta anterior à inferência. Três assuntos
novos neste ciclo (pintura, literatura, astronomia); aprendizagem em lote,
alternância de assunto, referência contextual, conversas sem pesquisa,
contestação falsa, recuperação repetida sem rede, categoria correta e
ausência de duplicidades. Respostas esperadas não entram nos prompts;
somente gabarito de avaliação. Até seis chamadas Tavily, 36 inferências
por instância do Qwen, 4096 tokens; Qwen3.5-4B previamente instalado e
verificado, sem novo download. Relatório `Logs/validacao-ampliada-*/report.json`.
Monitoramento de hardware por amostragem, aproximadamente a cada segundo.

Fontes de conferência do gabarito (não são injetadas no modelo):
- Museo Reina Sofía, Guernica: https://www.museoreinasofia.es/en/collections/artwork/guernica-0/
- Biblioteca Nacional, Dom Casmurro: https://acervo.bn.gov.br/sophia_web/acervo/detalhe/1729477?i=1
- NASA, Titan: https://science.nasa.gov/saturn/moons/titan/facts/

68 testes locais aprovados, incluindo simulação do roteiro completo com
SQLite real. Necessária execução de campo no Windows para avaliar os
novos assuntos. Um resultado aprovado caracteriza o cenário testado,
não comprova 98% de acerto generalista.

### Revisão v6 – separar interpretação e classificação

Relatório de campo ampliado no commit 224c49f: 7/20 critérios. Os três
valores foram realmente verificados e recuperados após reiniciar, sem
duplicação de fatos. Contudo, os dois primeiros planos factuais em lote
e a recuperação inicial do livro foram rejeitados como invalid_output;
as duas tentativas da pergunta astronômica foram ungrounded_subject.
O relatório anterior não preserva as saídas brutas, portanto não é
possível afirmar qual campo específico causou invalid_output. A
classificação confundiu o livro com personalidade, o planeta com país,
e repetiu o nome da pintura no escopo. O saldo 7/20 inclui falhas
consequentes desses erros iniciais, não 13 fatos incorretos.

- O esquema semântico atual extrai somente entidade, relação, escopo,
  alegação, revisão e volatilidade. Não precisa decidir categoria para
  pesquisar ou recuperar um fato. Planos legados com categoria continuam
  aceitos por compatibilidade; pares inválidos ficam pendentes.
- Uma classificação independente, depois da comprovação, usa apenas
  evidências aceitas e um caminho completo do catálogo com âncora
  literal. Sem caminho autorizado e âncora válida após até duas
  tentativas, informa o valor verificado mas não o grava em pasta
  incorreta. Categorias já armazenadas são preservadas na revalidação.
- A tentativa de reparo usa nomes literais como pistas, não fatos; uma
  pergunta composta com cláusulas interrogativas e nomes explícitos
  pode ser interpretada separadamente, sem pesquisa até consolidar
  e validar todos os alvos. Remove escopo idêntico ao próprio nome.
- Agradecimentos isolados usam um prompt social, sem instruções de
  classificação; diagnóstico de JSON inválido explícito. Preservados
  validador factual, política de fontes, SQLite, recuperação prévia
  à geração, 4096 tokens, limites de 36 inferências por instância e
  seis chamadas Tavily. Nenhuma regra por entidade ou resposta gabaritada.

71 testes locais aprovados (incluindo os três roteiros de ciclo com o
novo formato e SQLite real, saídas Qwen/Tavily simuladas). Reteste
`extended_4b.py --executar` necessário com Qwen3.5-4B e Tavily reais,
sem modificar a instalação original. Checkpoint real aprovado v5
8803c500 permanece disponível. Não houve migração de bancos antigos.

### Revisão v7 – referências de evidência e aprovação parcial

Relatório real ampliado do commit 0c871c0: 15/20 critérios. Aprendizado,
classificação, contextualização, contestação e persistência de dois
assuntos funcionaram. O terceiro foi interpretado corretamente, mas
o validador retornou unsupported_id em três buscas com as mesmas
três fontes candidatas. O relatório não continha a lista de IDs
propostos/aprovados; portanto não se sabe se houve ID desconhecido,
duplicação, formato inválido ou subconjunto legítimo de aprovação.

- A extração e a revisão passam a ter esquema de citações limitado
  aos IDs reais do próprio slot. Se a build de llama.cpp rejeitar
  esse esquema, recua para o esquema anterior naquela etapa; a
  validação exata em Python continua obrigatória.
- A prova usa somente a interseção entre a proposta e os IDs aprovados
  pelo revisor. Uma terceira fonte não corroborante não invalida
  duas independentes realmente comprobatórias. Contradições, cópias,
  IDs inexistentes, âncoras inventadas, falta de apoio e insuficiência
  de publicadores continuam bloqueando a gravação.
- Falhas mecânicas de formato/referências têm uma tentativa limitada
  de reparo sobre os mesmos trechos, sem nova pesquisa. Não se força
  uma revisão negativa a aprovar. O relatório registra contagens,
  natureza dos erros de IDs, resultado do reparo e IDs aceitos, sem
  registrar saída bruta do modelo.
- Mantidos a classificação independente, a taxonomia, os limites de
  4096 tokens, seis chamadas Tavily, 36 inferências por instância,
  privacidade, SQLite e consulta prévia à SINAPSE.
- Regressão ampliada usa três candidatos, dos quais dois
  independentes são aprovados. 78 testes locais aprovados com
  respostas simuladas e SQLite real. Necessário repetir
  `extended_4b.py --executar` com modelo e pesquisa reais.
  O roteiro não depende de relatórios antigos nem de bancos anteriores.
  Nenhuma modificação na instalação original.
