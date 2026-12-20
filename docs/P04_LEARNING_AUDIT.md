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
