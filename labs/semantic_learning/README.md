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
