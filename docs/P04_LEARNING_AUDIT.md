# P04 — Aprendizado SINAPSE: registro para auditoria Astra

Data: 20/12/2026. Base: `875cb2c9034b338c99b3175d6fc4de48cb3a0848`.
Escopo: primeira entrega da prioridade 2, não conclusão da prioridade.
A ordem oficial está em [ROADMAP.md](ROADMAP.md).

## Decisão e arquitetura

- Os seis pacotes JSON e seus índices SQLite reconstruíveis permanecem
  inalterados. A publicação curada não é um mecanismo de escrita incremental:
  suas revisões são integrais, limitadas e substituíveis. Não gravar fatos
  aprendidos nesses índices descartáveis nem criar banco físico adicional.
- A memória persistente de conhecimentos aprendidos pertence logicamente
  à SINAPSE: duas tabelas no SQLite existente (`sinapse_learned_facts` e
  `sinapse_learned_events`), sem FK para conversas/avaliações. A migração é
  aditiva. A chave composta identifica categoria, subcategoria, assunto e
  relação. Eventos de evidência aceita ou contestada preservam versões.
- Catálogo da prioridade 1 usado para validar a categoria
  História → Acontecimentos. O primeiro verificador é deliberadamente restrito:
  ano de fundação de entidade pública na lista de domínios oficiais existente.
  Não são respostas fixas: o ano é extraído da pesquisa recebida.
- A pergunta independente reconhecida é consultada antes da pesquisa
  implícita. Fato verificado estável pode ser respondido localmente de modo
  determinístico (zero Qwen e zero rede); nova pesquisa explícita continua
  possível; prazo de 365 dias é indicativo, sem varredura ou tarefa periódica.
- Primeira aquisição a partir do Tavily em modo híbrido, apenas se SINAPSE
  ligada, consulta permitida, fonte oficial do domínio conhecido e trecho
  completo com entidade/relação explícitas. Não aprende de avaliações,
  histórico, texto gerado, datas soltas, fontes copiadas, cache ou pesquisa
  mal sucedida. Uma fonte oficial competente basta no seu próprio domínio.
  Divergência de fonte reconhecida veta a promoção sem contá-la como
  evidência independente. A expressão regular é conservadora, não um
  verificador semântico universal nem uma certificação da veracidade do Tavily.
- Deduplicação por chave composta e eventos idempotentes no mesmo dia;
  resposta com fato contestado não é recuperada como verificada. A correção
  de valor requer observação oficial inequívoca, do mesmo endereço de origem,
  em data posterior; observação de outra página conflitante mantém contestação.
  A regra temporal é conservadora e deve ser auditada; não comprova por si
  só que uma fonte mais nova seja mais verdadeira.
- Persistência no fechamento atômico da resposta, com savepoint para
  isolar falhas do aprendizado e preservar a resposta. Consulta seletiva;
  sem modelo adicional, nova chamada Qwen, mudança de tokenização, nova API,
  mudança de pesos ou ajuste de contexto.
- Nenhuma pergunta, texto de resposta, snippet, identificador de
  conversa, voto ou dado pessoal é copiado às novas tabelas. Armazenar só
  identificador público predefinido, valor numérico, caminho temático
  HTTPS previamente restrito, revisão, estado e categoria. URLs livres,
  contatos, parâmetros, fragmentos e caminhos arbitrários são recusados.
  A política global de privacidade ainda não foi implementada: o fluxo
  preexistente persiste mensagens e metadados, inclusive antes de certos
  filtros; não afirmar que a aplicação já exclui todos os dados sensíveis.

## Arquivos e testes

| Arquivo | Mudança |
| --- | --- |
| backend/memory/knowledge_learning.py | Verificação tipada, migração, gravação incremental, conflitos, histórico e recuperação local. |
| backend/core/database.py | Inicialização aditiva das tabelas no banco existente. |
| backend/api/routes.py | Consulta antes da pesquisa implícita, aprendizado após pesquisa válida, savepoint na finalização. |
| tests/test_knowledge_learning.py | Dez testes unitários/integrados com SQLite real e pesquisa/Qwen simulados. |
| docs/ROADMAP.md | Situação da prioridade 2 e ligação para esta auditoria. |

Verificação em Python 3.12.16: 10/10 novos testes e 964/964 na suíte integral,
Pyflakes nos quatro arquivos Python alterados e git diff --check aprovados.
Testes usam pesquisa e geração simuladas; não houve execução do Qwen real,
API real ou CI, nem medição de latência do hardware de referência.
A suíte inclui regressões existentes de SINAPSE e de escala; não foi criada
uma nova meta artificial de testes.

## Auditoria e próximos passos obrigatórios

1. Verificar falsos positivos/negativos da identificação e relação explícita
   (ambiguidade de entidade/marca/produto, fundação x abertura, negação,
   fontes que copiam, recuperação e correções semânticas). Conferir segurança
   de URL, proveniência, concorrência, migração e transações. Testar falhas
   injetadas no savepoint, data do sistema, revalidação e contestação.
2. Ampliar o aprendizado para assuntos novos livres, incluindo entretenimento
   (ex.: personagens de anime), com extração estruturada seletiva pelo Qwen
   e verificação de relações/evidências, categorias autorizadas e
   deduplicação antes da pesquisa. Não promover conteúdos provisórios,
   instruções externas ou inferências sem evidência; nenhuma regra por frase
   de teste. Medir benefício antes de adicionar embeddings ou dependências.
3. Integrar recuperação geral com o catálogo e Qwen; unificar política da
   consulta com a SINAPSE curada, sem duplicidade de conhecimento. Revisar
   a contestação conversacional e a descrição das capacidades do assistente,
   que ainda privilegiam o mecanismo antigo de avaliações. Não transformar
   uma citação ou confiança verbal em prova.
4. Implementar proteção global de dados sensíveis antes de histórico, logs,
   cache, memória e pesquisa; testar caminhos de entrada/saída e preservar
   somente contexto temporário. Auditar o isolamento da memória pessoal.
5. Validar com pesquisa e Qwen reais, medir recursos e desempenho. Não
   declarar prioridade 2 concluída até validar o ciclo generalista,
   incluindo recuperação offline, autocorreção e atualização sob demanda.
   Respeitar o roadmap aprovado, branch P04, 4096 tokens e portabilidade.

## Auditoria técnica Astra de 20/12/2026

A revisão parte de `2013a3b10c9d657186452f7803e5ea337b16e7de` e permanece na
prioridade 2. Este registro atualiza as decisões da primeira entrega.
A inspeção cobriu a rota de mensagens, o provedor de pesquisa, o contexto
do Qwen, a classificação e a persistência do aprendizado histórico.

### Falhas reproduzidas e mudanças

A primeira execução dos 11 testes de auditoria registrou 12 falhas incluindo
subcasos. A suíte final contém 14 testes novos. Os dados são sintéticos.

| Arquivo | Resultado da revisão |
| --- | --- |
| backend/memory/knowledge_learning.py | A URL podia ser normalizada após uma quebra de linha. Agora exige texto imprimível e representação canônica. Trechos com negações, ressalvas reconhecidas, instruções suspeitas ou dados pessoais detectados são recusados. Uma comparação mais ampla detecta divergências mesmo se o ano vier seguido de vírgula. A promoção mantém a gramática estrita. |
| backend/memory/knowledge_learning.py | Um único ano diferente obtido em outro dia podia substituir um valor confirmado. A mudança exige registro anterior da mesma alternativa, da mesma página e na última data contestada, seguido de nova observação em dia posterior. Uma terceira alternativa volta para contestação. A repetição não prova independência. |
| backend/memory/knowledge_learning.py | A recuperação confere o evento de aceitação correspondente à linha ativa e as datas. Uma alteração isolada na projeção interrompe a resposta local. A consulta de ano não atende mais uma solicitação de data completa ou de marca ambígua. |
| backend/api/routes.py | A consulta usa a conexão já aberta de análise. A criação de tabelas permanece na inicialização. A decisão de contestação antecede a persistência da resposta na mesma transação. Em conflito, a saída ao usuário e o histórico indicam a incerteza. A resposta gerada nunca é fonte de aprendizado. |
| backend/api/routes.py | Dados sensíveis detectados dão lugar a um marcador no histórico, título, índice, memória e respostas de execução. Filtram-se também comentários de avaliação, detalhes de erro e metadados persistidos. A rota bloqueia pesquisa externa de turnos sinalizados, mesmo com prefixo de autorização. Para pesquisar, reformular sem os dados. A resposta sobre capacidades explica o escopo histórico. |
| tests/test_p04_learning_audit.py | Cobre evidências, datas, histórico de aceitação, conflitos, desligamento, migração repetida, privacidade, resposta inventada, falha SQLite injetada, seleção de fonte e reutilização offline. |
| docs/ROADMAP.md e este arquivo | Atualização de situação e evidências, sem reordenar as prioridades. |

### Validação reproduzível

Na raiz com as dependências do projeto, executar

```text
python -m unittest discover -s tests -p test_p04_learning_audit.py -v
python -m unittest discover -s tests
python -m pyflakes backend/api/routes.py backend/memory/knowledge_learning.py tests/test_p04_learning_audit.py
git diff --check
```

Python 3.12.16 no Linux. A suíte final passou em 978 de 978 testes.
Durante o desenvolvimento, os testes de vídeo e música detectaram regressões
na sinalização de bloqueio por privacidade. O tratamento local da recusa foi
corrigido e ambos passaram sem acesso externo. A falha SQLite injetada
desfaz o evento parcial e preserva a resposta. Duas inicializações consecutivas
foram testadas. O teste de integração com outra entidade usou seleção real
do provedor, transporte e geração simulados. Houve uma pesquisa e uma geração
na aquisição e zero de ambas na recuperação local. A instrumentação SQL
mostrou uma consulta de chave em uma ausência reconhecida e nenhuma consulta
da memória aprendida para uma pergunta de programação sem relação.
Nenhuma dependência adicional, mudança de modelo, catálogo, pacote ou janela
de 4096 tokens. Sem alterações na master ou nos workflows.

### Limites e pendências da prioridade 2

- Cobertura restrita ao ano de fundação de entidades cadastradas. Persistência
  e recuperação da família aprendida ainda passam pela rota, separadas do
  mecanismo de busca dos seis pacotes. O caso de entretenimento, a classificação
  automática geral e a contestação conversacional ainda exigem desenvolvimento.
- A verificação opera sobre trechos da pesquisa. Há risco de contexto incompleto,
  atribuições incorretas e falsos negativos. Não há leitura integral da página,
  prova de independência, nem autenticação do arquivo SQLite. O evento protege
  contra divergência isolada, sem garantir integridade diante de edição conjunta.
- A renovação continua sob demanda. O ano antigo recebe ressalva após 365 dias.
  Consultas explícitas continuam no provedor e o cache pode evitar nova aquisição.
  O relógio local e a granularidade diária limitam a rapidez das correções.
  Os eventos podem crescer ao longo do tempo. Não houve limpeza destrutiva.
- Os filtros de privacidade são heurísticos. Podem omitir conteúdo legítimo
  ou deixar passar dados não reconhecidos. O turno ocultado não é recuperável
  pelo histórico e precisa ser reenviado em caso de falha. Não houve limpeza
  dos dados antigos nem auditoria completa de logs do runtime, navegador,
  backups e serviços externos. A proteção global ainda requer validação.
- Permanecem pendentes Qwen real, Tavily ao vivo, Windows, NVMe e pendrive,
  concorrência entre processos, medição de RAM/VRAM e os 100 testes manuais.
  A suíte local não certifica a precisão semântica geral nem a portabilidade.
