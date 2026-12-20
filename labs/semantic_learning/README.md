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
