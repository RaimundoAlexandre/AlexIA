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

## Expansão inicial entre categorias — 20/12/2026

Base: `e07ce7af2b2bdc800d8d5550acc9a4d73ccfbcf8`. Prioridade 2 em andamento.
O abastecimento inicial de conhecimentos foi aprovado para depois da
validação do mecanismo, registrado no roadmap; nenhuma importação efetuada.

- `backend/memory/knowledge_general.py`: três famílias iniciais, sem
  lista de pessoas ou obras de teste: classificação pública neutra,
  capital de país e vínculo explícito personagem–anime. Vocabulário
  controlado português/inglês mapeia tipos para as 13 categorias; ainda
  não equivale à cobertura de todas as subcategorias, nem de definições
  completas. Saúde, economia e direito recebem apenas classificações
  neutras, não prescrições, valores financeiros ou orientações jurídicas.
- Candidatos vêm exclusivamente de trechos da pesquisa Tavily fresca,
  sujeitos e relações explícitos, com destino permitido, dois publicadores
  reconhecidos, caminhos HTTPS temáticos restritos, declarações distintas
  e filtragem de cópias por coincidência de frase e semelhança lexical.
  Não confiar em conteúdo gerado pelo Qwen. Traduções, paráfrases ou
  cadeia editorial comum ainda podem escapar da deduplicação: a
  heurística é um filtro, não prova de independência. A exceção de fonte
  oficial única permanece no verificador histórico; a expansão inicial
  exige duas fontes. Não tratar qualquer site que se declare oficial
  como autoridade. Títulos ambíguos, fontes não reconhecidas, URL codificada,
  sinônimos não cadastrados e trechos truncados podem impedir aprendizado.
- Mantêm-se as duas tabelas existentes; valores generalizados têm texto
  JSON não numérico na coluna de afinidade SQLite INTEGER (anos continuam
  inteiros), e proveniência em JSON. Chaves de relação distintas permitem
  coexistência. Índices aditivos por assunto/relação e eventos evitam
  varredura global. Nenhuma mensagem ou trecho integral é copiado ao banco
  de aprendizado. Eventos contestados não são consultados como fatos.
- Conflitos entre valores ou categorias suspendem a recuperação; uma
  alternativa da mesma categoria, confirmada por duas fontes, exige
  nova observação concordante em dia posterior para corrigir a projeção.
  Mudança de categoria permanece contestada para revisão, pois tipos
  diferentes podem representar homônimos ou conceitos complementares.
  Há um alerta de idade de 365 dias, consulta/atualização sob demanda
  e bypass na pesquisa explícita. Cache não gera observações novas.
- `backend/api/routes.py`: consulta antes da pesquisa, modo e privacidade
  respeitados. No modo híbrido, pergunta independente de capital ou vínculo
  personagem–anime pode iniciar uma pesquisa se faltar conhecimento.
  Uma classificação simples não inicia pesquisa automaticamente só por
  ser uma definição. A classificação recuperada é contexto limitado para
  o Qwen, junto com a consulta curada; uma classe não é uma definição
  completa. Relações objetivas integralmente corroboradas dispensam Qwen
  e usam citações correntes ou fontes locais; em falta de comprovação ou
  contestação não há resposta factual automática dessas relações.
  A persistência fica no savepoint já existente na finalização.
- Privacidade: nomes/valores com formato controlado, filtro de dados
  pessoais existente aplicado a pergunta, trecho e URL antes de promover
  valores; nenhum texto de instrução externo é reconhecido como relação.
  A proteção global ainda é parcial; nomes homônimos e expressões não
  detectadas exigem novos testes. Não há garantia de anonimização universal.
- `tests/test_knowledge_general.py`: 13 testes novos, inclusive todas
  as categorias, fontes não independentes, recuperação após apagar chat,
  conflito/correção, persistência, dados pessoais, SINAPSE desligada e
  integração de evidência com Qwen simulado.

Limites e sequência: ampliar extração semântica seletiva de novas
informações em conversas espontâneas, relações além das três famílias,
desambiguação de entidades, fonte oficial competente além da lista
histórica, independência editorial e recuperação contextual. Avaliar
duplicidade com os pacotes curados e a memória geral conforme prioridades
aprovadas. Não disparar uma segunda inferência a cada turno. Continuam
pendentes medição em Windows/pendrive, Qwen real, Tavily real e os 100
testes manuais. Os resultados sintéticos não provam que uma pesquisa real
sobre Cyberpunk retornará duas fontes admissíveis. Preservados contexto
de 4096 tokens, modelo, dependências, categorias e banco físico.

Resultado local final: 13/13 novos testes e 991/991 na suíte integral;
Pyflakes nos quatro arquivos Python e git diff --check aprovados.
CI não acionada, conforme decisão anterior; sem benchmark do hardware real.

## Identificação de conhecimentos em conversas espontâneas — 20/12/2026

Base: `6a7c87ca5275783a030c55c84a222f1dedbe0c7b`. Prioridade 2 em andamento.

- `backend/memory/knowledge_intake.py`: identifica uma afirmação pública
  completa em comentários, perguntas confirmatórias e correções
  espontâneas (por exemplo, “descobri que…”, “você sabia que…”, “na
  verdade…”). Reutiliza as três famílias generalizadas e o verificador
  histórico. O candidato é temporário: sujeito, relação e valor proposto,
  sem escrita de candidato no SQLite nem promoção da afirmação do usuário.
- Antes da pesquisa, consulta valor tipado e evidências verificadas
  existentes. Concordância conhecida dispensa pesquisa e Qwen. Divergência
  no modo híbrido pode acionar revalidação; no modo local, informa a
  divergência com a evidência anterior, sem mudar o registro. Uma
  afirmação nova no modo híbrido vira pergunta neutra, **sem o valor
  proposto pelo usuário**. Isso reduz viés de confirmação, exposição de
  dados e chamadas repetidas para conhecimentos já consolidados.
- Reaproveita pesquisa existente, sem novo serviço ou ciclo de tentativas
  adicional. Trechos admissíveis corroborados são comparados ao valor
  proposto; o valor efetivamente sustentado, mesmo quando diferente,
  é o candidato ao registro. Valor incompatível com conhecimento
  já consolidado segue a política de contestação e correção anterior,
  atomicamente. Sem evidência suficiente, abstém-se; não afirma ter
  aprendido. O cache não é nova evidência de aquisição.
- `knowledge_general.py` e `knowledge_learning.py`: recuperação tipada
  (valor e resposta com procedência) compartilhada, não interpretação
  de texto formatado para comparar fatos. O verificador histórico
  também disponibiliza resposta com identificador de citação corrente.
  `routes.py`: integração ao fluxo e descrição das capacidades de
  aprendizado atualizada; distinção de conhecimento factual e avaliações.
  Uma declaração integralmente verificável recebe resposta curta
  determinística; em uma definição posterior, a classificação
  aprendida é entregue ao Qwen para contextualizar a explicação.
- Segurança: recusam-se turnos mistos, citações, código, hipóteses,
  comandos, dados pessoais detectados e vocabulário de projeto privado.
  Consulta ao registro confirmado de nome de projeto na conversa atual
  impede que seu nome seja usado como assunto de pesquisa automática.
  Falha nessa consulta bloqueia a transmissão do candidato. Modo Local,
  pesquisa proibida, SINAPSE desligada e provedor não local são respeitados.
  Filtro de privacidade continua parcial: nomes privados em outras
  conversas, contextos fictícios anteriores, linguagem indireta e
  dados não detectados exigem auditoria adicional; não há garantia de
  identificação universal de informação privada.
- `tests/test_knowledge_intake.py`: 12 novos testes com SQLite real
  temporário; pesquisa e Qwen simulados. Cobrem afirmações e correções,
  exclusões, busca neutra, fatos divergentes, deduplicação, recuperação
  após apagar a conversa, privacidade, funcionamento local, controle de
  SINAPSE e entrega da evidência ao Qwen numa definição subsequente.

Limites: detecção conservadora de uma única relação completa por turno,
com estruturas linguísticas reconhecidas. Não extrai automaticamente
todas as afirmações em mensagens longas ou ambíguas, nem interpreta
relações novas fora dos verificadores. Não há inferência adicional
universal para extração, nem mudança nos 4096 tokens, pesos, banco
físico ou dependências. A integração semântica assistida pelo Qwen,
deduplicação com conhecimento curado, escopo de entidades, privacidade
global, independência editorial e validação no hardware de referência
seguem pendentes. O abastecimento inicial permanece no roadmap, após
validação do aprendizado. Não declarar a prioridade 2 concluída.

Verificação final local: 12/12 testes novos, 1003/1003 na suíte completa,
Pyflakes nos cinco arquivos Python e git diff --check aprovados.
CI não iniciada; as pesquisas e a inferência reais ainda não foram testadas.

## Interpretação semântica seletiva — 20/12/2026

Base: `ff17c9571e7d763ed5b44e0938181bed22950fa0`. Prioridade 2 em andamento.

- `backend/memory/knowledge_intake.py`: mantém o caminho determinístico
  anterior como primeira escolha. Somente se ele não reconhecer a frase,
  uma triagem barata seleciona uma afirmação pública com indícios de uma
  das quatro relações verificáveis (classificação neutra, capital,
  personagem–anime, fundação). Admite estruturas sintáticas menos diretas
  e pequenos comentários sociais; rejeita pedidos de outra tarefa,
  hipóteses, contradições explícitas, frases múltiplas de conteúdo,
  dados pessoais detectados, código e referências ambíguas.
- `backend/providers/local.py`: uma única interpretação Qwen em JSON,
  modo rápido, temperatura zero, saída de até 128 tokens, usando endpoint
  local existente, reserva exclusiva e orçamento compartilhado de três
  tentativas por solicitação. Preserva pelo menos uma tentativa para a
  resposta normal. Confere orçamento de contexto pelo tokenizador
  existente ou estimativa conservadora; não altera a janela de 4096
  tokens, a configuração normal, nem os pesos. Sem histórico, memória
  pessoal, ferramentas, nova dependência, retentativa de extração ou
  modelo adicional. Resposta truncada ou inválida é descartada.
- O Qwen só propõe dois campos: assunto e valor copiados da frase.
  O Python exige JSON estrito, campos exclusivos, correspondência
  literal delimitada, relação pré-selecionada e reaproveita o construtor
  controlado anterior. Marcadores sintáticos explícitos podem vetar
  papéis invertidos; não se aceita uma categoria criada pelo modelo.
  A coincidência lexical não certifica a interpretação semântica:
  o modelo pode vincular indevidamente nomes que aparecem na mesma
  frase. Continua necessária desambiguação e avaliação real.
- `backend/api/routes.py`: extração fora de transação SQLite e antes da
  pesquisa, usando a reserva e orçamento da solicitação. Candidatos
  admissíveis passam pela proteção do projeto privado na conversa,
  consulta local, busca neutra quando permitida, verificadores existentes,
  contestação e persistência atômica. Uma proposta por si só nunca
  altera a SINAPSE; falha do modelo ou proposta recusada voltam ao fluxo
  normal. Nenhum dado do JSON de extração é persistido como evidência.
  Uma afirmação complexa repetida pode exigir nova interpretação local,
  mas não nova pesquisa quando o fato já estiver disponível.
- `tests/test_knowledge_semantic.py`: 10 testes novos; quatro famílias,
  triagem, JSON inválido/duplicado, nomes inventados, inversão de papéis,
  limite compartilhado, recusa de truncamento, consulta prévia,
  fallback, exclusão de projetos privados e manutenção do caminho
  determinístico. Os testes simulam Qwen e pesquisa com SQLite temporário.
- O mecanismo de avaliações permanece inalterado. O proprietário pediu
  revisão futura para somente Útil/Não útil, deixando a verificação e o
  diagnóstico ao sistema; registrado em ROADMAP.md sem alterar a ordem
  P04 nem iniciar migração dos votos.

Limites: não extrai arbitrariamente fatos de textos longos, várias
afirmações ou relações sem verificador; ainda não demonstra acurácia
semântica do Qwen real, nem latência/custo no Windows e pendrive.
A proteção global de privacidade e a auditoria de redundâncias entre
SINAPSE e memória geral continuam pendentes. Não declarar a prioridade
2 concluída nem iniciar o abastecimento inicial antes da validação.

Resultado final local: 10/10 testes novos e 1013/1013 na suíte completa;
Pyflakes nos quatro arquivos Python e git diff --check aprovados.
CI não iniciada; Qwen/Tavily reais e desempenho no equipamento do
proprietário ainda não validados.

## Interpretação de múltiplos conhecimentos — 20/12/2026

Base: `1f71c020b5d10082247fd3c40d9bd54e908c4d83`. Prioridade 2 em andamento.

- `backend/memory/knowledge_batch.py`: lote seletivo de duas a três
  afirmações completas, em até 600 caracteres, separadas por frase,
  ponto e vírgula, vírgula, conjunção ou linha. O lote só é aceito se
  cada cláusula tiver relação já verificável (tipo público neutro,
  capital, personagem–anime, fundação). Se houver tarefa diferente,
  informação pessoal detectada, hipótese, citação, ambiguidade
  reconhecida ou mais de três cláusulas, a triagem abstém-se e mantém
  o fluxo normal, sem aprender partes fora de contexto.
- Primeiro reutiliza a extração determinística. Cláusulas sem sintaxe
  direta seguem uma única interpretação conjunta e curta pelo Qwen,
  numeradas e com relação pré-selecionada. JSON deve ter slot, assunto
  e valor literais vinculados ao trecho correspondente; campos extras,
  slots duplicados, transferências de nomes entre cláusulas e
  propostas inválidas são recusados. As cláusulas determinísticas
  válidas podem prosseguir mesmo se a interpretação de outra falhar.
- `backend/providers/local.py`: a chamada existente de interpretação
  admite lote de até 700 caracteres, saída limitada a 256 tokens;
  permanece 128 para afirmação única. Orçamento compartilhado,
  mesmo Qwen, reserva exclusiva, contexto de 4096 e sem retentativa.
  Nenhuma chamada adicional quando todas as cláusulas são determinísticas.
- Consulta os valores locais antes de iniciar qualquer pesquisa.
  Identidades equivalentes (incluindo alias histórico conhecido) são
  reunidas. Valores incompatíveis da mesma identidade na entrada
  não são promovidos nem pesquisados automaticamente naquele lote.
  Só duas chamadas ao roteador de pesquisa por mensagem, sequenciais,
  para fatos novos/divergentes e com modo híbrido permitido. Isso
  não garante duas requisições HTTP, pois o provedor tem sua própria
  política de busca. Em falta de configuração, cota ou rate limit,
  interrompe novas chamadas. Excedente permanece sem verificação e
  pode ser retomado pelo usuário, sem fila ou tarefa em segundo plano.
- Cada pesquisa usa pergunta neutra, sem a resposta sugerida pelo
  usuário e sem reunir resultados de fatos distintos como evidências da
  mesma informação. Mantém os verificadores e política de correção
  existentes. Uma fonte oficial competente basta apenas no verificador
  histórico; demais relações exigem o par independente já definido.
  Falha, divergência ou evidência insuficiente não contamina outros
  fatos. Um savepoint por item dentro da finalização atômica da mensagem
  isola falhas de persistência. Nenhum JSON produzido pelo Qwen é
  registrado como conhecimento.
- `backend/api/routes.py`: execução do lote antes da pesquisa ordinária;
  depois da leitura SQLite e fora de transações durante a inferência
  e as chamadas externas. Resposta por conhecimento, links HTTPS
  verificados associados a cada fato e metadados compactos com
  quantidade de chamadas e estados. Trechos integrais do provedor e
  títulos externos não são copiados para os metadados desse lote.
  Se todos os conhecimentos são recuperados localmente, resposta
  direta SINAPSE, zero pesquisa e, para estrutura determinística,
  zero Qwen. Quando permitido, interpretações complexas podem usar
  Qwen novamente para recuperar o fato sem pesquisar.
- `tests/test_knowledge_batch.py`: 15 regressões dirigidas, incluindo
  modos de operação, separação de fatos, erro isolado, rollback,
  contestação, duplicatas, limites, privacidade, propostas
  intercaladas/erradas e chamada única com orçamento compartilhado.
  SQLite temporário real, Qwen e pesquisa simulados.

Limites: primeira cobertura de mensagens com afirmações independentes,
não compreensão irrestrita de textos longos ou relações novas. A ligação
semântica dos nomes ainda depende do Qwen e da verificação posterior;
os filtros não garantem privacidade global nem independência editorial
universal. O limite escolhido de três afirmações e duas pesquisas prioriza
eficiência. Nenhum aumento de janela, banco físico, modelo, dependência
ou alteração nas avaliações. A interface mantém o painel de fontes
existente; os links por conhecimento asseguram acesso às fontes adicionais.
Validação semântica com Qwen real, Tavily real e hardware de referência
continua pendente. Prioridade 2 não concluída.

Resultado final local: 15/15 novos testes e 1028/1028 na suíte completa;
Pyflakes dos quatro arquivos Python e git diff --check aprovados.
CI não iniciada, conforme estado anterior. Não foi feita medição do
Qwen, rede ou consumo de hardware real.

### Regressões dos testes manuais — 20/12/2026

Relato do proprietário: biografia de Pelé com datas/local incorretos;
respostas sobre Fortaleza-CE com fonte legislativa irrelevante ou
afirmações não sustentadas após receber o link municipal; confusão
entre a obra Cyberpunk e o gênero; correção aceita sem verificação;
preferência recorrente de cinco linhas esquecida entre conversas.

- `research_intent.py` e `question_analyzer.py`: reconhecem perguntas
  biográficas nominativas, obras e municípios, inclusive as variações
  coloquiais dos exemplos, e exigem evidência para os perfis públicos.
- `providers.py` e `routes.py`: descartam PDFs legislativos irrelevantes
  em resumos municipais; resolvem URL municipal HTTPS pelo catálogo,
  restringem a pesquisa à página indicada e mantêm o modo local sem
  consulta externa. Se a resposta gerada não satisfaz a checagem, podem
  apresentar até dois trechos literais pertinentes das fontes exibidas,
  explicitamente como citações; não inventam um novo resumo.
- A checagem de perfis inclui números, datas literais e nomes compostos.
  Uma correção explícita e adjacente sobre o mesmo perfil dispara consulta
  neutra em modo permitido, sem reutilizar a resposta anterior como
  evidência. Não equivale a validação semântica de todas as afirmações
  nem garante consolidação de relações ainda não suportadas.
- `dialogue_style.py` e `user_preferences.py`: persistem preferência
  explícita de comprimento na memória privada existente, em forma
  canônica, e a recuperam entre chats. O limite orienta o Qwen para
  respostas comuns, não é garantia de contagem visual de linhas.
- `tests/test_p04_manual_report.py`: 8/8 testes direcionados, com SQLite
  temporário, Qwen e pesquisa simulados; suíte completa 1036/1036.
  Sem novas dependências, novo banco, categorias ou aumento dos 4096
  tokens. CI não acionada. Sem alteração de avaliações.

Pendências: repetir os testes manuais no ambiente real; confirmar que
Tavily recupera a página solicitada (não há leitura HTTP direta nova);
ampliar vínculos verificáveis de obras (origem/estúdio) no aprendizado,
em vez de aceitar a correção textual como fato; medir impacto real.
As correções não encerram a prioridade 2.

### Novo relato manual e painel SINAPSE — 20/12/2026 (pendente)

O proprietário relatou os seguintes resultados após a revisão `b0af172`.
O ambiente e a versão instalada não foram confirmados por logs/SQLite.
São resultados observados pelo proprietário, não ensaios reproduzidos
com Qwen/Tavily pelo agente. A suíte simulada anterior (1036/1036) não
comprova a qualidade do fluxo real. Nenhuma correção nova nesta sessão.

| Entrada / etapa | Resultado observado | Pendência para retomada |
| --- | --- | --- |
| Saudação | Resposta breve e pertinente. | Preservar comportamento. |
| `Quem foi Pelé?` | Abstenção; só Wikipédia japonesa. | Buscar fontes pertinentes em português, melhorar desambiguação e cobertura biográfica, mantendo verificação. |
| `Fale sobre a cidade de Fortaleza, CE.` | Abstenção; único resultado SEFIN, URL de decreto. | Excluir documentos legislativos irrelevantes também por tipo/título/path e priorizar página institucional sobre a cidade. |
| `Atualize sua fonte: https://www.fortaleza.ce.gov.br/a-cidade` | Alega utilização da página sem citar evidência; informa fundação em 15/07/1590 e Pelourinho como bairro de Fortaleza. | Reproduzir a frase exata (possessivo "sua" não consta no padrão atual); confirmar recuperação da URL e evidência antes de gerar; impedir detalhes sem suporte. |
| `Você conhece o anime Cyberpunk?` | Selecionou Edgerunners 2, com uma Wikipédia inglesa; não identificou a obra pretendida. | Distinguir gênero, série original e sequência; priorizar a correspondência exata e esclarecer ambiguidade. |
| `O anime Cyberpunk: Mercenários foi animado pelo Studio Trigger.` | Alegou confirmar, confundiu Mercenários com Edgerunners 2 e não exibiu fontes. | Relação obra–estúdio/origem ainda não coberta pelo verificador; não declarar confirmação sem prova; ampliar validação e persistência de relações quando implementadas. |
| `A capital da Austrália é Sydney` | Não corroborou; só uma Wikipédia e sem citações vinculadas. | Correto não aceitar sem evidência, mas buscar fonte competente/independente e corrigir a afirmação quando corroborada; não promover o valor falso. |
| `Responda sempre em até cinco linhas, salvo quando eu pedir detalhes.` | Afirmou que manteria a regra; persistência não demonstrada. | O padrão atual usa números e outra ordem de palavras; reconhecer formulação natural, gravar preferência privada e testar em outro chat. |
| `A linguagem Python foi criada por Guido van Rossum e o Linux por Linus Torvalds.` | Repetiu as duas afirmações sem fontes. | Relação de autoria/criação não faz parte das quatro famílias verificáveis atuais; resposta correta não prova aprendizado. Generalizar com verificação antes da persistência e preservar separação de fatos. |
| `Em um novo chat: quem criou Python e Linux?` | Respondeu corretamente; não há evidência de chat efetivamente novo, nem de recuperação. | Criar outro chat pela interface e consultar registros/telemetria; não usar o texto "Em um novo chat" como substituto. |
| `Reinicie a AlexIA em modo local e repita o teste 9.` | Assistente informou não poder reiniciar a aplicação. | Reiniciar a aplicação e mudar o modo manualmente; repetir em novo chat. Não é falha por falta de execução de operação não implementada. |

O voto positivo registrado após a resposta municipal incorreta não
certifica precisão e não deve validar nem consolidar fatos. Revisão das
avaliações permanece não prioritária.

**Verificação reproduzível atual:** com SINAPSE ativada e modelo local,
comparar registros antes/depois da aprendizagem em modo híbrido nas
tabelas SQLite `sinapse_learned_facts` (estado `verified`/ `contested`,
valor, fonte, datas) e `sinapse_learned_events` (histórico). Preferência
de comprimento pertence a `user_preferences`, não à SINAPSE. Em novo
chat e modo Local, consultar relação suportada efetivamente registrada;
examinar `Logs/server-pipeline.log` (direta = resposta verificada,
referencias = contexto disponibilizado, não prova adesão do Qwen;
nao_aplicavel/sem_resultado/desativado não comprovam recuperação).
O retorno HTTP `source=sinapse` também identifica resposta direta.
Usar tema não pré-armazenado e comparar o registro preexistente, novo
registro e nova consulta; não confundir memória do contexto com
persistência. Não exigir fonte em todos os tipos de resposta, mas
preservar evidências internas e critérios já aprovados.

**Painel SINAPSE aprovado:** visão local de conhecimento categorizado,
fontes, estado/data de verificação, validade quando disponível, histórico
de correções e indicadores de recuperação; distinguir evidência de
persistência de contexto entregue ao Qwen e recuperação direta.
Preferir leitura sob demanda do banco atual, filtros e paginação;
eventual instrumentação adicional mínima, sem guardar dados privados,
sem duplicar banco ou fazer revalidação em massa. Não prontificar
afirmações não confirmadas nem expor memória privada. Ainda não
implementado; consta no roadmap como apoio à prioridade 2, sem alterar
prioridades. Preservar janela de 4096 tokens e requisitos de eficiência.
Retomar depois da restauração dos créditos, começando pela reprodução
dos casos em execução real, verificação das configurações/versão e
testes de regressão. Não declarar a prioridade 2 concluída.

#### Evidência adicional dos logs fornecidos pelo proprietário — 20/12/2026

Origem: `Get-Content .\Logs\server-pipeline.log -Tail 10`, executado
no PowerShell 5.1. Registro das observações, não reprodução pelo agente.

| Horário local | Modo / SINAPSE | Pesquisa / geração | Tempo total |
| --- | --- | --- | --- |
| 05:02:57 | local (provedor), hybrid (modo), sem_resultado | 0 fontes, sem pesquisa externa, 1 tentativa Qwen | 1313,15 ms |
| 05:07:44 | local (provedor), hybrid (modo), nao_aplicavel | Tavily Search, status ok, cache=api, 1 fonte, 1 tentativa Qwen | 13082,66 ms |

Entre os dois registros: última aba encerrada às 05:04:07 e servidor
llama.cpp encerrado, porta 8081 liberada (observado no log); nova aba
às 05:06:56. No segundo turno, preparação do servidor de 7643,70 ms,
pesquisa externa de 2008,56 ms, geração de 3,38 s, 1924 tokens de
entrada e 240 de saída; fase geração/resposta de 11028,93 ms, incluindo
outras atividades. Não atribuir toda a latência à SINAPSE nem inferir
RAM/VRAM a partir desses tempos. Entre os domínios retornados constam
juletopi.github.io, skdesu.com, www.omelete.com.br, en.wikipedia.org,
br.ign.com, www.cyberpunk.net e es.wikipedia.org; o log informa apenas
uma fonte, sem identificar qual foi selecionada nesse trecho.

**Diagnóstico e limites:** `sem_resultado` indica que a consulta à
SINAPSE não produziu resposta direta/contexto registrado nesse turno;
`nao_aplicavel` não demonstra recuperação e pode ocorrer quando o fluxo
não consulta a coleção, inclusive em outras etapas do pipeline. Nenhum
dos dois termos comprova ausência de fatos persistidos. O log não
identifica a pergunta, o assunto, o fato consultado nem a decisão de
persistência; não associar os dois registros a casos específicos sem
evidências adicionais. Ambos os turnos foram no modo Híbrido apesar
do provedor local; reinício observado, mas recuperação offline não
comprovada. Caracteres corrompidos na exibição (mojibake) podem decorrer
da leitura UTF-8 pelo PowerShell 5.1; verificar com
`Get-Content .\Logs\server-pipeline.log -Encoding UTF8 -Tail 10`
antes de classificar como defeito do backend.

**Retomada:** conferir versão e configuração; comparar fatos e eventos
SQLite antes/depois de um conhecimento novo suportado; repetir em um
chat realmente novo, com modo Local após reinício manual; correlacionar
decisão de aprendizado, recuperação e resposta. No painel SINAPSE
planejado, distinguir recuperação direta, contexto disponibilizado ao
Qwen, consulta sem resultado, ausência de consulta e estado da
persistência, com rastreabilidade mínima e sem dados pessoais. Planejar
diagnóstico da seleção de fontes e medição separada de tempo de
inicialização/geração/pesquisa em execução real. Nenhuma mudança de
código, prioridade, testes ou configuração nesta etapa.

**Requisito reafirmado pelo proprietário:** mesmo em modo Híbrido,
o ciclo de aprendizado e a recuperação SINAPSE devem funcionar.
O teste offline é complementar, não solução para falhas no Híbrido.
Com SINAPSE ativa e modelo local: testar primeiro a recuperação de
fatos verificados em ambos os modos, sem pesquisa redundante no Híbrido;
testar aprendizado de um fato novo e correção mediante evidências
permitidas no Híbrido, seguidos de recuperação em ambos os modos
após reinício; testar abstenção segura quando não há evidência e
ausência de rede no Local. Preservar a mesma persistência, categorias,
privacidade e orçamento de recursos; não forçar consulta da SINAPSE
em saudações ou tarefas para as quais não há conhecimento pertinente.
A validação integrada real permanece pendente nos dois modos.

#### Idioma, formato e seleção de fontes — observações de 20/12/2026

O proprietário observou a Wikipédia japonesa na pergunta em português
sobre Pelé, fontes em inglês e um link do Cyberpunk cujo conteúdo
exibido era código. O relato contém URL
`en.wikipedia.org/api/rest_v1/page/summary/Cyberpunk:_Edgerunners_2`,
um endpoint de resumo em vez da página de leitura do artigo. Não foi
inspecionada a resposta HTTP real do provedor nesta sessão.

Inspeção preliminar de `backend/research/providers.py`:
- `search_tavily` inclui `language=pt` e `country=brazil` em
  determinadas consultas gerais, com exceções para pedidos explícitos
  de fontes oficiais e fundação. O efeito desses parâmetros na busca
  real permanece por verificar; o código por si só não demonstra
  que o provedor os respeitou.
- Consultas gerais de referência recebem termos adicionais em português
  e inglês. Essa expansão pode introduzir ruído e ampliar resultados
  internacionais sem necessidade.
- `_research_source_relevance` combina pontuação do provedor,
  cobertura de termos e bônus de autoridade; `_select_research_sources`
  ranqueia por qualidade e relevância, mas não explicita preferência
  pelo idioma do usuário. `_is_wikipedia_source` trata os subdomínios
  de idiomas como Wikipédia. Uma página institucional também pode ser
  irrelevante para a pergunta apesar da autoridade do domínio.
- A seleção admite URLs com um trecho textual aproveitável; o relato
  demonstra que pelo menos um endpoint de API chegou à apresentação.
  Não confundir obtenção de dados via API com página legível de referência.

**Melhorias a avaliar na retomada**, não implementadas:
1. Comparar consulta original, consulta neutra concisa e expansão atual,
   usando o mesmo conjunto de casos e registrando resultados brutos
   mínimos, fontes selecionadas e motivo de rejeição; distinguir falha
   do provedor de falha de seleção local. Verificar documentação e
   comportamento real dos parâmetros de idioma/localização.
2. Preferir fontes pertinentes e oficiais no idioma do usuário e,
   para Wikipédia, priorizar artigo no idioma correspondente quando
   confiável. Idioma é critério de preferência, não substituto da
   qualidade, exatidão ou independência; manter fontes estrangeiras
   competentes quando necessárias.
3. Reduzir termos genéricos e expansão bilíngue desnecessária; testar
   consultas neutras focadas na entidade/relação, inclusive distinguir
   original/sequência. Fallback limitado apenas quando justificável.
4. Distinguir URL de API/JSON de URL de leitura. Exibir a página pública
   canônica somente se identificada e correspondente à mesma evidência;
   caso contrário, não substituí-la por um endereço inventado. Manter
   rastreabilidade interna da evidência efetivamente utilizada.
5. Repetir Pelé, Fortaleza e Cyberpunk com verificação de idioma,
   identidade, legibilidade, pertinência, fontes independentes quando
   requeridas e evidência vinculada. Medir latência, quantidade de
   consultas e contaminação do contexto; preservar 4096 tokens e
   evitar nova inferência, dependência ou busca indiscriminada.

O diagnóstico é uma hipótese fundamentada na inspeção do código e
nos relatos, não atribuição definitiva de culpa ao buscador nem
prova de melhoria. Roadmap atualizado, sem alterar prioridades,
código, configuração, testes ou critérios de segurança nesta sessão.

#### Auditoria da integração da autocorreção — prioridade da retomada

Inspeção estática e testes locais sobre o commit `5de2b1e`, na branch
`feature/p04-cognitive-optimization`. As linhas abaixo referem-se a
essa revisão. O proprietário aprovou a correção desses pontos como
primeiro trabalho da retomada, dentro da prioridade 2 do roadmap.

| Arquivo / linha | Evidência e lacuna | Correção necessária |
| --- | --- | --- |
| `backend/core/feedback_learning.py:940` e `backend/api/routes.py:1967` | `record_explicit_correction` registra sinal e lições comportamentais; seu retorno não aciona investigação factual no chamador. | Encaminhar contestação para um fluxo comum de revisão, recuperar o turno anterior e identificar a afirmação e o tipo de erro, independentemente da avaliação de utilidade. |
| `backend/memory/answer_review.py:38` e `backend/api/routes.py:2228` | `review_previous` verifica referências registradas ou uma resposta direta da SINAPSE; pode retirar confirmação ou pedir esclarecimento, mas não inicia pesquisa ou grava conhecimento. A resposta de revisão torna o fluxo `context_free` na linha 2246. | Permitir que a revisão devolva uma tarefa de revalidação factual, com assunto e evidências identificados; consultar localmente e pesquisar no Híbrido, se necessário e permitido. |
| `backend/api/routes.py:2148–2161, 2277–2291, 2650–2657, 3099–3110` | A nova pesquisa após correção de perfil exige a menção explícita ao nome. `source_retry_query` e `requested_page` excluem a entrada, extração e/ou persistência de aprendizado. | Encaminhar a pergunta reconstituída e as evidências verificadas para o mesmo ciclo de aprendizagem, inclusive URL indicada pelo usuário. Não tomar a afirmação do usuário ou a resposta do Qwen como prova. Preservar bloqueios de dados privados, autorização e pertinência da fonte. |
| `backend/memory/knowledge_intake.py:185` e `backend/memory/knowledge_general.py:63–82, 424` | Entrada semântica limitada a quatro relações: capital, personagem/anime, fundação e tipo público. Recuperação por padrões de perguntas delimitados. | Generalizar a identificação, extração e recuperação por entidade/relação, com candidatos estruturados pelo Qwen, categorias permitidas, deduplicação e verificadores controlados; incluir origem/estúdio de obra, autoria e outras relações públicas verificáveis. |
| `backend/memory/knowledge_general.py:309–315` | A promoção de alternativa contestada exige nova observação em dia posterior e registro anterior com mesmas fontes e valor, mesmo quando evidências independentes suficientes estão disponíveis. | Revisar a necessidade de tempo e igualdade exata do conjunto de URLs. Permitir correção no mesmo turno quando evidência competente e independente satisfizer a política aprovada, mantendo estado contestado e histórico quando houver conflito real. |
| `backend/analysis/cognitive_coordinator.py:31–38` e `backend/api/routes.py:2495–2515, 2758–2789, 2863–2873` | A recuperação especializada ocorre antes da pesquisa, mas a consulta geral da SINAPSE vem depois e pode ser excluída por `research_attempted`. A entrega de contexto ao Qwen não comprova adesão a ele. | Consultar conhecimento pertinente antes de decidir pesquisar, combinar evidências locais e externas quando necessário, proteger fatos confirmados contra contradições da geração e auditar a recuperação. Preservar exclusões válidas de tarefas sem pertinência factual e pedidos explícitos de atualização. |

**Reprodução local do roteamento:** com funções reais de análise e
detecção, "Você errou." e "Isso está errado." retornaram sinal de
correção verdadeiro em `record_explicit_correction` (detector
`_is_explicit_correction`), mas intenção `general_question`,
`requires_web_search=False`, sem candidato direto/semântico.
As afirmações de Studio Trigger e autoria de Python/Linux dos
testes manuais também não produziram candidatos nesses detectores.
A afirmação explícita sobre a capital da Austrália (Canberra)
produziu candidato, demonstrando a cobertura seletiva já existente.
Esses resultados são diagnósticos de roteamento, não execução completa
com Qwen e pesquisa real.

**Testes:** `test_knowledge_general.py` (13/13) e
`test_p04_review.py` (3/3) passaram nesta auditoria. A aprovação
dos 16 testes demonstra o comportamento testado dos componentes,
mas não resolve as lacunas de integração. Nenhuma correção funcional,
nova dependência ou alteração de configuração foi feita.

**Critérios para validar a retomada:** simular e testar, em execução
real, contestação sem assunto explícito, correção incorreta sugerida
pelo usuário, correção correta com evidência, fonte indicada, múltiplas
afirmações, persistência verificada nas tabelas existentes, recuperação
em chat novo e após reinício nos dois modos. No Local, manter ausência
de rede; no Híbrido, evitar pesquisa quando conhecimento válido basta.
Preservar histórico, categorias aprovadas, proteção de dados e os
4096 tokens. Usar o painel SINAPSE planejado para demonstrar
persistência, recuperação e contestação, mantendo o trabalho no
aprendizado como prioridade máxima após a padronização das categorias.

### Implementação do ciclo integrado de contestação e correção

Base: `f85590e`. Atendimento à solicitação de corrigir imediatamente
as falhas anteriores, sem alterar a arquitetura, a ordem P04, a janela
de 4096 tokens, o modelo, dependências ou o banco físico.

- `backend/memory/correction_review.py` resolve contestações explícitas,
  inclusive “Você errou.”, “Isso está errado.” e pedidos de revisão,
  para a pergunta pública ou afirmação suportada do turno adjacente.
  Uma segunda contestação pode resolver a referência auditada à
  primeira resposta, sempre na mesma conversa. A extração não envia
  a resposta incorreta ou o valor pretendido pelo usuário à busca.
  São excluídos turnos privados, projetos privados conhecidos, histórico
  incompleto e pedidos proibidos de pesquisa. Se não houver alvo seguro,
  a revisão existente pede esclarecimento ou revisa evidências locais.
- `backend/api/routes.py` conecta esse alvo à consulta de conhecimento,
  revalidação fresca no Híbrido e revisão apenas local no Local.
  Não reaproveita uma resposta anterior do Qwen como evidência.
  O fato verificado é persistido atomicamente na finalização, inclusive
  em nova pesquisa de correção. Registra `correction_of` e
  `learning_decision` nos metadados, com linha de log separada contendo
  decisão, identificador da revisão e mensagem, sem texto privado.
  Preserva o formato de log anterior consumido pelos diagnósticos.
  Uma resposta verificada por especialista local pode evitar uma
  pesquisa implícita; pedido explícito de busca continua respeitado.
- `knowledge_general.py` e `knowledge_learning.py`: atualização no
  mesmo dia após revalidação explícita, somente quando as novas
  observações satisfazem os critérios existentes de evidência.
  Para relações gerais exige par de fontes independentes sem conflito
  e mesma categoria; fundação exige a mesma página oficial competente
  sem divergência. Mantém diário de decisões e regras anteriores
  para observações ordinárias. Não promove valor sugerido pelo usuário.
- `knowledge_intake.py`, `knowledge_general.py` e
  `knowledge_batch.py`: duas relações adicionais, estúdio de animação
  de anime e autoria de software com contexto tecnológico explícito
  nas evidências. Inclui dupla afirmação de autoria com elipse
  delimitada e consulta de até três autores já armazenados em pergunta
  conjunta. Não deduz que produção, desenvolvimento e criação sejam
  sempre equivalentes. Permite títulos públicos codificados em URL
  quando a identidade decodificada coincide com o assunto e continua
  bloqueando query strings, fragmentos e segmentos indevidos.
- `knowledge_municipal.py`: página oficial do município, reconhecida
  pelo catálogo e vinculada à evidência, pode certificar a localização
  ou condição de capital estadual com afirmação textual explícita.
  Reutiliza projeção e diário existentes na categoria geografia/cidades.
  A fonte indicada pelo usuário é revalidada sem cache e o fato
  específico pode ser recuperado em novo chat sem rede; uma
  contestação explícita pela fonte oficial retira o estado verificado
  correspondente. Não guarda o resumo do Qwen ou todo o conteúdo
  da página. Não implementa aprendizagem de perfil municipal irrestrito.
- `providers.py`: parâmetro `fresh` evita cache somente na revalidação
  explícita, inclusive eventual consulta complementar de fundação;
  consulta geral focada sem expansão bilíngue genérica, preferência
  de Wikipédia em português entre candidatos pertinentes e exclusão
  de endpoints API/JSON da seleção exibida. Reforçado filtro de
  legislação municipal com caminho codificado. Não inventa URL
  canônica nem aumenta o orçamento de buscas.
- `dialogue_style.py`: reconhece “Responda sempre em até cinco linhas,
  salvo quando eu pedir detalhes.” como preferência explícita privada,
  mantendo a orientação de comprimento do Qwen.
- `tests/test_p04_correction_cycle.py`: 13 regressões de integração,
  incluindo correção sem assunto, contestação sucessiva, tentativa
  incorreta do usuário, fontes conflitantes, correção no mesmo dia,
  fonte municipal correta/incorreta/negativa, duas autorias, estúdio,
  persistência SQLite, recuperação em chats novos nos dois modos e
  proteção de turno privado. Dois testes adicionais do provedor
  cobrem revalidação sem cache e preferência de idioma/legibilidade.
  Testes anteriores ajustados apenas para a nova consulta neutra,
  revalidação fresca e frase de preferência reportada pelo proprietário.

**Limites ainda abertos:** escopo de relações verificáveis permanece
delimitado; biografias, perfis completos, relações arbitrárias e
correção sem alvo público reconhecível ainda não têm aprendizado
semântico geral. A verificação de páginas e inferência reais depende
dos resultados efetivos das ferramentas e do modelo. A seleção de
fontes verificadas não equivale à validação semântica universal;
autoria, estúdio e fatos municipais só são gravados com a evidência
textual e proveniência exigidas. O caso de alias de obras em idiomas
diferentes não foi resolvido genericamente. Painel SINAPSE, auditoria
completa da memória geral e validação manual real continuam pendentes.
Não declarar a prioridade 2 concluída sem esses testes.

Resultado local final: 13/13 regressões novas do ciclo, suíte completa
1051/1051, Pyflakes nos arquivos Python alterados e `git diff --check`
aprovados. A suíte usou a dependência Pyflakes 4.1.0 já instalada em
ambiente de verificação, sem alteração das dependências do projeto.
Não foram feitas chamadas reais ao Qwen, Tavily ou medição de hardware;
a CI permanece não acionada. Validação manual real ainda necessária.

## Revisão estrutural: protocolo aberto de aprendizagem (20/12/2026)

**Causa raiz:** o fluxo anterior escolhia relações reconhecidas em código antes
de interpretar o conhecimento; novas frases/assuntos exigiam novos padrões.
A cobertura automatizada desses casos não demonstrava capacidade generalista.

Primeira integração de um protocolo independente de assunto
(`backend/memory/knowledge_universal.py`):

- O Qwen interpreta o assunto literal e a propriedade aberta, classifica no
  catálogo aprovado e distingue perguntas, afirmações e os casos inelegíveis;
  não recebe autorização para gravar fatos ou aceitar o valor do usuário.
- O orquestrador consulta os registros da SINAPSE, reutiliza conhecimento
  verificado e, no Híbrido, faz uma pesquisa neutra quando necessário.
  Não consulta rede em modo Local. Contestações adjacentes recuperam a pergunta
  original, permitem pesquisa fresca e atualização mediante nova corroboração.
- O mesmo Qwen propõe fatos atômicos com citações e trechos literais; Python
  exige que assunto e valor estejam nos trechos, confere origem, visibilidade,
  privacidade, independência mínima e rejeita cópias e citações inventadas.
  Não há autorização para gravar a resposta livre do modelo.
- Usam-se as tabelas e o diário existentes (prefixo de relação
  `universal:`), sem novo banco, modelo ou categoria. Cada fato mantém valor,
  fontes, trechos, data e estado; persistência ocorre na transação da resposta.
  Validade inicial conservadora de 30 dias, revalidação somente sob demanda.
- O orçamento compartilhado de três tentativas e o contexto de 4096 tokens
  permanecem; a nova rota admite até duas inferências estruturadas e uma
  pesquisa por turno. O modo Local sem registros abertos não faz inferência
  adicional apenas para consultar uma projeção vazia. Respostas verificadas
  usam os valores aprovados, não uma síntese factual livre.
- Os seis testes dirigidos usam fontes e propostas simuladas; incluem
  relações não cadastradas em entretenimento, ciência, literatura e cultura,
  privacidade, rejeição de evidências falsas/copiadas, uma correção
  persistida, exclusão do chat e recuperação Local em nova conversa.

**Limitações e próximos passos:** esta é uma integração inicial, não a
conclusão da aprendizagem universal. Os verificadores legados ainda têm
precedência; migrar progressivamente as rotas de pesquisa, URLs indicadas,
afirmações múltiplas de assuntos diferentes e respostas não cobertas para o
mesmo protocolo. Resolver identidades/aliases e propriedades semanticamente
equivalentes, aceitar autoridade oficial competente sem segunda fonte quando
comprovável, calibrar validade por volatilidade e distinguir divergência
explícita de ausência de evidência. A verificação semântica pelo próprio
Qwen pode falhar apesar das verificações literais; é necessário medir
precisão e cobertura com o modelo real, fontes independentes e testes
cegos em temas nunca cadastrados. Medir desempenho no dispositivo do
proprietário e evitar declarar aprendizado a partir de resposta correta
isolada. Nenhum teste real com o GGUF/Tavily foi realizado neste ambiente.

## Migração incremental do aprendizado aberto — 20/12/2026 (continuação)

- Uma intenção legada reconhecida agora pode consultar a propriedade aberta
  equivalente antes de usar o registro anterior. Se a regra textual antiga
  não extrair um fato de fontes já pesquisadas, o mesmo pacote é encaminhado
  ao verificador aberto do Qwen, sem repetir a pesquisa. Perguntas de perfil
  ("O que é...") não ficam mais necessariamente restritas à classificação
  predefinida. A interpretação e a verificação usam operações compartilhadas.
- Quando uma propriedade compatível recebe prova aberta válida, a projeção
  legada correspondente é substituída atomicamente, preservando o diário de
  observações anterior. Não gravar duas projeções para o mesmo conhecimento.
  Relações legadas ainda certificáveis de modo determinístico continuam
  funcionando como adaptadores econômicos; não remover seus dados nem seus
  testes antes de comprovar cobertura equivalente. Uma contestação explícita
  sem confirmação suficiente suspende a propriedade aberta específica,
  preservando valor anterior e histórico; nenhuma afirmação do usuário
  substitui a prova. Uma revisão posterior pode confirmá-la novamente.
- Correções contextuais com referência clara e correções simples reutilizam
  o plano público auditado do turno anterior (inclusive após rechecagem),
  evitando nova inferência para decidir qual propriedade pesquisar. O plano
  não contém o valor afirmado pelo usuário. A correção prioriza o plano
  auditado sobre a interpretação legada de perfil.
- Recuperação semântica assistida: o Qwen recebe nomes de propriedades e
  assuntos candidatos por consulta indexada e limitada, sem valores ou
  histórico privado. Propriedades legadas com correspondência inequívoca
  reutilizam a mesma chave; sem correspondência segura ainda há abstenção.
  O modo Local consulta também registros legados validados e não pesquisa a
  internet. Verifica estado, data, prova e evento aceito do diário na leitura.
- Validade sob demanda: 365 dias para fatos estáveis identificados pelo
  interpretador e 30 dias para variáveis ou registros sem classificação
  anterior. Não há varredura periódica. Uma afirmação repetida que coincide
  com o registro pode ser aproveitada sem pesquisa; rechecagem explícita
  ou divergência com registro existente exige evidência fresca.
- A validação admite uma fonte oficial única apenas quando a competência
  e relevância são confirmadas pelo catálogo de origens do provedor, além
  de trecho literal que sustente o fato. Para outras fontes, mantém
  corroboração independente. Reutiliza cache breve de evidências em
  consultas ordinárias, nunca como revalidação forçada. Rejeita campos JSON
  duplicados, trechos inventados e inversão aparente de negação. Aceita JSON
  envolvido por uma única cerca Markdown, sem aceitar texto livre.
- Foram acrescentadas seis regressões dirigidas: autoridade única legítima
  versus domínio imitador, negação, validade e prova no diário, migração de
  uma relação legada após correção com recuperação sem inferência/pesquisa,
  pergunta de perfil antes limitada, e correção contextual com uma só
  inferência. A suíte anterior permanece íntegra.

**Limites:** o protocolo aberto ainda não é uma substituição total de todos
os adaptadores. Continuam pendentes interpretação de múltiplos assuntos
arbitrários no mesmo turno, aliases de entidades, vinculação semântica de
valores com redações diferentes, URLs oficiais arbitrárias com validação
segura, e competência de fontes oficiais fora do catálogo existente. O
verificador neural não garante verdade absoluta; prova literal reduz
alucinações mas não substitui avaliação semântica real. Os testes executados
simulam Qwen/Tavily; GGUF e GPU do proprietário não estão disponíveis neste
ambiente. Não se declara a prioridade 2 concluída sem testes reais
interdisciplinares e medição de latência, qualidade e recuperação após
reinício, em ambos os modos.

## Generalização de múltiplos assuntos — 20/12/2026

- O interpretador aberto aceita objeto único ou até três planos independentes
  na mesma mensagem, inclusive frases e perguntas em linhas distintas e
  assuntos de categorias diferentes. Cada plano de lote exige um trecho
  literal da mensagem que contém seu sujeito e valor alegado, quando houver.
  O trecho serve somente para conferir a interpretação local; não é enviado
  ao pesquisador, não vira evidência e não é salvo como conhecimento.
- `backend/memory/knowledge_open_batch.py` coordena os mesmos planos, provas,
  regras de privacidade, projeção e diário de `knowledge_universal`.
  Não há novo banco, categorias, lista de temas verificáveis ou modelo.
  Os adaptadores determinísticos anteriores continuam como caminho econômico
  para lotes já cobertos, sem restringir a interpretação aberta.
- Consultar todos os itens na SINAPSE antes da rede. Deduplicar relações
  equivalentes, bloquear alegações mutuamente incompatíveis e agrupar
  propriedades do mesmo assunto em uma consulta neutra. Limite de três
  planos e duas chamadas ao mecanismo de pesquisa por turno (não uma
  garantia sobre chamadas HTTP internas do provedor). Recuperação Local
  sem rede; item conhecido não consome o limite de pesquisa. Quota,
  indisponibilidade e excesso de planos são apontados, sem retentativas
  automáticas nem abandono silencioso de itens.
- Uma proposta estruturada do Qwen interpreta o lote; uma única segunda
  proposta verifica em conjunto as evidências dos itens pendentes. Cada
  item recebe seus próprios IDs autorizados de fontes, e o Python rejeita
  citações cruzadas, duplicadas ou fabricadas. Cada item admite até um fato
  atômico confirmado nesta rodada, com as mesmas exigências de evidência
  independente ou autoridade oficial competente do protocolo aberto.
  Falha em um item não invalida outro item comprovado. Recortes de fontes
  e entrada conjunta são limitados ao orçamento já existente, mantendo
  contexto de 4096 tokens e sem instâncias adicionais do Qwen.
- Persistência por item com savepoint na transação da resposta e no diário
  já existente; deduplicação também de fatos extraídos por perfil e
  propriedade específica. Conflitos e falhas de armazenamento são
  registrados e não apresentados como novos conhecimentos aceitos.
  Metadados `universal_batch` permitem conferir status, pesquisas,
  decisões por item e referências efetivamente utilizadas.
- Correção de lote: se o usuário disser apenas "você errou", pedir o
  assunto/propriedade sem acessar a rede. Uma resposta curta identificando
  um item ou correção explícita ligada a ele reutiliza o plano auditado,
  revalida somente aquele alvo e preserva os demais. Não adotar o valor
  sugerido como fato. Se o usuário mudar de assunto, retomar o fluxo normal.
- Treze regressões dirigidas incluem vários assuntos inéditos e categorias,
  mistura de programação com astronomia, perguntas multilinha,
  proveniência por item, falha parcial, deduplicação, agrupamento, limite
  de busca, aproveitamento entre chats em Local, privacidade, quota e
  correção seletiva. A revalidação inconclusiva que suspende um fato também
  remove esse fato de um perfil recuperado no mesmo turno. A suíte completa
  passou com 1.076 testes automatizados. Fatos e respostas do Qwen/Tavily são simulados.

**Limites:** não há garantia de que o Qwen real extraia todos os planos ou
entenda todas as paráfrases. O sistema informa excesso quando detectável
(incluindo quando o modelo devolve um plano para duas perguntas explícitas),
sem afirmar cobertura integral de uma mensagem complexa. O limite
intencional de duas buscas pode deixar o terceiro assunto novo pendente.
Continuam pendentes aliases semânticos de entidades, fontes oficiais
arbitrárias e validação aberta com Qwen/Tavily reais, Windows e hardware
do proprietário. Nenhuma aferição de qualidade neural ou latência real
foi realizada nesta etapa.

## Reteste do chat 130 e correções de 20/12/2026

O SQLite consultado pelo proprietário não continha fatos nem eventos. Na
mensagem 2072 a busca descartou todos os candidatos. A 2074 usou o lote
anterior e não validou os itens. Na 2076 houve duas pesquisas, nenhuma
prova aceita e um terceiro item adiado. A 2078 não produziu planos válidos
e a 2080 pediu esclarecimento. Os logs não preservaram as respostas brutas
de pesquisa ou interpretação. Não é possível atribuir retrospectivamente
todas as recusas a um filtro específico.

- O processamento recupera trechos omitidos apenas quando uma cláusula
  única sustenta o plano e trata elipses reconhecíveis com os adaptadores
  existentes. Perguntas de autoria classificadas como programação também
  podem entrar no fluxo factual. Lotes determinísticos compatíveis passam
  pela validação comum. Citações literais inequívocas podem dispensar Qwen.
- A seleção considera variações de autoria, FAQ e frases completas além
  do início da página. Uma fonte primária precisa corresponder à entidade
  e sustentar o fato. Páginas fornecidas passam por nova pesquisa restrita
  à página, em modo híbrido. A autoria depende do catálogo e da identidade
  municipal. Domínios arbitrários não recebem autoridade automaticamente.
  A pesquisa usa trechos indexados e pode não retornar a página indicada.
- As contestações aceitam novas formulações e podem recuperar o alvo de
  um lote antes não interpretado. A consulta de criadores em novo chat
  reutiliza categorias registradas quando todos os alvos são inequívocos.
  Mantidos 4096 tokens, três planos, duas pesquisas e a mesma base SQLite.
- O log do lote aberto inclui posição, estado, motivo ou decisão e contagem
  de fontes elegíveis. Nos metadados, consultar universal_batch.items,
  reason e eligible_sources. Motivos incluem no_sources, source_filter,
  single_non_authoritative, excerpt_unusable, packet_limit, model_unavailable,
  invalid_model_output, no_claim e invalid_proof. Não registrar texto privado.
- Oito regressões em tests/test_learning_field.py. Suíte local de 1.084
  testes aprovada. SQLite real temporário, sem requisições externas reais.
  A recuperação literal foi testada após excluir a conversa de origem,
  reabrindo o banco sem Qwen nem pesquisa. Isso não simula reinício completo
  do aplicativo no Windows. Pendente reteste com Qwen e Tavily reais,
  verificando separadamente as tabelas de fatos, eventos e os novos chats.

## Integridade da correção e da recuperação entre chats — 20/12/2026

- O protocolo aberto pede ao Qwen o número da frase em cada fonte. O backend
  recompõe a citação a partir do texto recebido e rejeita índices inválidos,
  frases de outro item e recortes parciais que poderiam omitir uma negação.
  A compatibilidade com respostas literais exige a frase inteira. Persistem
  as regras de autoridade, corroboração, privacidade e diário de eventos.
- Perguntas explícitas com propriedade e sujeito registrados podem recuperar
  a categoria pelo índice existente em SQLite, inclusive em ordem diferente.
  Só usar o atalho se todas as cláusulas forem identificadas sem ambiguidade.
  A consulta normal continua validando estado, data e evento aceito.
- Uma página cadastrada pode selecionar um único assunto de um lote para
  nova pesquisa. A contestação considera novas formulações, preserva a
  exigência de busca fresca e trata uma lista de um objeto sem indício de
  segundo assunto como item individual.
- Em tests/test_learning_integrity.py, quatro casos falharam na cópia do
  commit 90cde9b e passaram após a mudança. O quinto cobre a lista unitária.
  Suíte final com 1.089 testes aprovados. O ensaio de dois fatos corrigiu
  um, verificou três eventos, excluiu a conversa de origem e recuperou os
  dois fatos em outro chat sem modelo nem rede na etapa de leitura.
- Limites do ensaio: dados sintéticos, SQLite real temporário e serviços
  simulados. A divisão por pontuação pode separar abreviações. Uma citação
  integral não garante sozinha a interpretação semântica. Validar seleção
  por número no Qwen real e cobertura do buscador antes de encerrar a P04.
  Não houve alteração de pesos, banco do proprietário ou contexto de 4096.

## Validação local com serviços reais — 20/12/2026

Feche a AlexIA. Na raiz do projeto, com a instalação e a chave Tavily
já configuradas, execute no PowerShell 5.1:

```powershell
.\.venv\Scripts\python.exe -I .\scripts\validate_learning_live.py --executar
```

O comando usa o backend diretamente, sem navegador. Ele cria um SQLite
temporário sem conversas anteriores, mantém o modelo configurado com
4096 tokens e permite até quatro requisições de busca ao Tavily, que
consomem cota. As consultas usam exemplos públicos fixos. Sem a opção
--executar, o script só exibe ajuda.

1. Verificar uma afirmação falsa sobre o criador de Python junto com uma
   afirmação verdadeira sobre Linux. Conferir os dois valores, respostas,
   fatos verificados e eventos aceitos com as mesmas identidades e provas.
2. Contestar Python. Exigir pesquisa fresca e uma decisão de aprendizado.
3. Fornecer a página oficial de histórico do Python e verificar o URL exato na
   evidência persistida. A indisponibilidade da página no índice pode reprovar
   esta etapa. Uma revalidação de fato correto não prova substituição de um
   erro previamente gravado.
4. Apagar a conversa de teste e abrir outro processo Python no modo Local.
   Bloquear chamadas à pesquisa e ao modelo e exigir os dois itens em ordem
   inversa, origem sinapse, valores corretos e zero chamadas. O teste cobre
   recuperação direta e não mede reformulações que exigem interpretação.

Resultado em Logs/validacao-sinapse-*.json, sem chaves, histórico ou
conteúdo bruto das fontes. Códigos de saída 0 aprovado, 1 reprovado e
2 inconclusivo. O arquivo SQLite de teste é descartado. Não executar
simultaneamente à inicialização normal da AlexIA.

A suíte passou com 1.092 testes. A automação foi testada com transporte
simulado, SQLite real e processo novo, incluindo reprovação por ausência
de evento aceito. Neste ambiente a execução real foi inconclusiva por
ausência do GGUF, runtime e chave. Aguardar o relatório do Windows.

## Validação de campo de 20/12 às 09h21 — reprovada

O relatório de campo registrou três buscas Tavily, duas chamadas estruturadas
do Qwen e nenhum fato aceito. Todas as buscas terminaram em no_relevant_sources,
incluindo a nova consulta após a contestação. O pedido de página oficial não
iniciou uma busca. O RuntimeError na leitura local corresponde a uma tentativa
bloqueada pelo validador com o banco vazio. Não prova falha do SQLite.
O relatório original não identifica os domínios, filtros nem o JSON do modelo.

- O aprendizado aberto usa o escopo knowledge. A busca pede diretamente os
  domínios oficiais catalogados e publicações aceitas pela política de provas.
  Isso pode reduzir a cobertura de instituições fora da seleção. Preservados
  a consulta municipal, o escopo exato de página e os requisitos de prova.
  O ranqueamento de parágrafos e a seleção de frases usam os mesmos sinais
  de autoria da seleção de páginas.
- Uma pergunta reconhecível com endereço oficial pode iniciar a pesquisa
  sem uma segunda interpretação da instrução pelo Qwen. Para testar autoria,
  a referência é https://docs.python.org/3/license.html, que afirma a relação
  diretamente. A URL por si só não confirma o fato.
- O relatório passa a registrar domínio, contagem de candidatos, motivos
  de descarte e propriedades. Se faltar um fato, consultar o outro em processo
  novo sem aprovar o conjunto. Se não houver fatos, registrar o pré-requisito
  ausente sem iniciar geração. Limite mantido de quatro requisições.
- Suíte de 1.094 testes aprovada. Regressão com resultados brutos sintéticos no transporte, passando por
  extração e seleção reais, checagem de eventos SQLite e leitura isolada.
  Repetir o comando de campo no Windows. Não houve acesso ao modelo nem à
  credencial do proprietário durante esta revisão.

## 20/12/2026 — Coordenação do aprendizado público aberto

- A rota delega os caminhos individual, em lote e com evidências já obtidas
  a LearningCoordinator. O modelo propõe o plano e as evidências. As regras
  de privacidade, autoridade, independência e correspondência das frases
  continuam em Python. O endereço indicado passa pela verificação de escopo.
  Os especialistas e verificadores específicos existentes continuam ativos.
- A consulta local precede a pesquisa. O lote conserva o limite de três itens
  e duas buscas, com verificação conjunta. Evidências já fornecidas ao ciclo
  dispensam nova consulta externa. A mesma consulta ao especialista local é
  reutilizada no turno. Agradecimentos isolados encerram o fluxo factual.
- Registro vencido ou sem integridade exige pesquisa nova sob demanda.
  No modo local o registro inválido fica retido. Falha do provedor, ausência
  do modelo ou JSON ilegível durante revisão não suspendem o fato anterior.
- A gravação de cada propriedade usa um savepoint na transação da mensagem.
  Antes de liberar o savepoint, a leitura normal deve recuperar o valor com
  evento aceito e evidência válida. A falha reverte só aquele item.
  Não houve mudança de esquema, categorias, contexto de 4096 ou pesos.
- research_metadata.learning_cycle registra contagem de buscas do ciclo,
  revisão e estado, decisão, motivo e solicitação de busca fresca por item.
  O validador exige esse registro nas três etapas online e verifica recuperação
  em processo novo, sem conversa original nem acesso a pesquisa ou geração.
- Seis regressões novas cobrem expiração, indisponibilidade durante revisão,
  reaproveitamento, perda de evento, agradecimentos e falha parcial de perfil.
  SQLite e processo de recuperação reais, modelo e rede simulados na suíte.
  A execução de campo aqui foi INCONCLUSIVA por ausência de TAVILY_API_KEY,
  llama.cpp e Qwen GGUF. A reprovação anterior permanece aberta. Executar
  no Windows com a AlexIA fechada e conferir Logs/validacao-sinapse-*.json
  antes de qualquer treinamento. O teste usa banco temporário e até quatro
  requisições ao Tavily. A qualidade semântica em assuntos inéditos ainda
  depende de testes orgânicos.
- Regressão completa com 1.100 testes aprovados. Pyflakes e git diff --check sem erros.

## 20/12/2026 — Validações reais de 09h37min12s e 09h37min58s

As duas execuções reprovaram. Houve avanço sobre 09h21. Python foi aprendido
e revalidado em consulta fresca. Linux teve duas referências selecionadas e
apenas uma elegível sem autoridade oficial. Os JSONs não mostram qual filtro
eliminou a segunda. A busca da página indicada retornou oito candidatos e
nenhuma página utilizável no endereço exato. A decisão contested retirou
Python da recuperação. O último teste confirmou passagem pelo coordenador.

- No coordenador aberto, ausência de fontes, falha de transporte, prova
  malformada ou insuficiente não suspendem o registro. Continua possível
  suspender um fato em revisão com evidência elegível e parecer vazio válido.
- Para página cadastrada no fluxo knowledge, uma chamada Tavily Extract
  básica substitui a pesquisa por site. Exigir texto da página, endereço
  correspondente, autoridade, assunto e prova. Não aceitar resumo substituto.
  Referência técnica https://docs.tavily.com/documentation/api-reference/endpoint/extract
- Antes de ocupar as duas vagas, filtrar endereços e trechos incompatíveis
  com a persistência e priorizar cobertura em frases completas. Reaproveitar
  candidatos sem consultas adicionais. Preservar independência de editores.
- No validador, medir a contestação pelo item questionado. Lote e recuperação
  ainda exigem ambos. Incluir domínios selecionados, papel e cobertura.
  Limite conjunto de quatro chamadas. Nenhum conteúdo privado nos diagnósticos novos.
- 1.103 testes aprovados com transporte simulado e SQLite real, incluindo
  falha de página, descarte de URL divergente e reposição de fonte. Repetir
  validação real no Windows antes de liberar treinamento.

## 20/12/2026 — Validação real das 09h43min19s

Resultado ainda REPROVADO. Quatro chamadas Tavily e três chamadas Qwen.
Python foi aprendido, revalidado e recuperado em novo processo a partir
da SINAPSE, sem histórico e sem tentativa de geração ou rede. O coordenador
e a contestação passaram. A página oficial exata foi encontrada pelo Extract
mas descartada como unusable_evidence. Linux teve dois editores elegíveis,
porém o Qwen retornou no_claim; a referência Wikipédia tinha cobertura 1.
O relatório não contém os textos, portanto não demonstra o motivo preciso
do descarte nem prova que os dois editores sustentavam a mesma afirmação.

- O caminho knowledge seleciona frases completas e relevantes no texto
  original, antes da truncagem, excluindo frases privadas ou sensíveis e
  parágrafos com comandos explícitos ao modelo. Limites: 64 mil caracteres
  por texto, 380 por fonte; manter a validação de prova e privacidade final.
- Seleção das duas referências passa a priorizar cobertura da propriedade
  na frase, depois autoridade e relevância. Wikipédia permanece preferida
  em pesquisas gerais, mas não ocupa a vaga de uma evidência mais completa
  no aprendizado. Sem novas chamadas ou alteração do contexto de 4096.
- Diagnóstico contabiliza candidatos sem trecho seguro. Testes reproduzem
  extração de página com ruído e dados de contato, melhor evidência entre
  candidatos e preservação de frases negativas. Não se afirma que a causa
  específica do relatório foi contato ou licença.
- 1.106 testes aprovados após restabelecer a dependência Pyflakes exigida
  pelo projeto. SQLite real, Qwen/Tavily simulados nos testes automatizados.
  A validação de campo deve confirmar lote, página e recuperação de ambos.

## 20/12/2026 — Testes orgânicos: continuidade, correção e fontes

Material recebido: cinco chats (o quarto sem conteúdo) e transcrição
complementar. Não foi fornecido novo JSON de campo nesta rodada.
Reprovações: pedido de passeio após esclarecimento da cidade caiu no
aprendizado de afirmação; a geração comum trocou a cidade e criou praias,
personagens e atribuições a fontes sem pesquisa; correções e novos links
não reabriram o ciclo; nomes curtos perderam o contexto da obra; texto
colado excedeu o orçamento de prompt. Não há prova de persistência dos fatos
mencionados na transcrição.

- Encaminhar recomendações factuais e declarações de localidade que
  respondem a um pedido adjacente ao mesmo alvo público. Revalidação
  renovada em contestação, com preservação da entidade e sem enviar a
  preferência/localidade pessoal como afirmação de aprendizado.
- Contexto público breve de mensagens do usuário para consultas dependentes.
  Qwen pode propor um qualificador literal (scope). Cada frase comprobatória
  deve conter a entidade e o qualificador. A chave SQLite composta evita
  colisões de homônimos, sem tabela nova, e a leitura exige o evento aceito.
  Recuperação explícita por "Qual a propriedade de Nome (Escopo)?".
- Páginas municipais cadastradas e Wikipédia vinculada ao assunto podem
  ser verificadas por endereço exato. Até duas páginas por turno, com IDs
  de citação reatribuídos; páginas do mesmo editor não corroboram entre si.
  O endereço raiz sem caminho temático e páginas fora do escopo continuam
  inelegíveis. Pedido de fonte sem alvo resolvido solicita esclarecimento.
- Agradecimento e oferta de envio de link não devem gerar uma pesquisa
  fictícia. Pedidos de estado da verificação respondem a partir dos
  metadados. Texto longo atribuído a fonte oficial retorna ao endereço
  municipal anterior quando identificável; caso contrário solicita o fato
  específico. O texto não é tratado como prova autenticada nem enviado
  integralmente ao modelo. Contexto de 4096 preservado.
- Nove regressões novas cobrem rotas, correção repetida, localização,
  qualificação de homônimos, duas páginas, fontes não verificadas, texto
  longo, recomendação aprendida e recuperação independente de outro chat.
  Suíte completa: 1.115 aprovados. Pyflakes e diff check aprovados.
- Limitações: equivalência de títulos em idiomas diferentes e autoridade
  oficial fora do catálogo ainda dependem de validação adicional; páginas
  cujas frases não expressem o vínculo solicitado continuam insuficientes
  para aprendizado. Testes de Qwen e Tavily nesta suíte usam transportes
  simulados. Repetir diálogos espontâneos reais e o validador de campo
  antes de concluir a prioridade 2 ou liberar treinamento.

### Reteste de campo 10h26 e regressão Windows — 20/12/2026

- Evidência real (validacao-sinapse-20261220-102617-163402.json):
  lote Python/Linux recebeu dois planos não resolvidos, 1 chamada Qwen,
  0 pesquisas, 0 fatos. A contestação nominal retornou esclarecimento
  sem chamadas. A página oficial Python foi lida e validada (1 Qwen,
  1 Tavily), o fato foi persistido e recuperado no processo local.
  Linux permaneceu ausente. O resultado geral é REPROVADO.
- Não há resposta estruturada bruta do Qwen no relatório; não é possível
  atribuir a rejeição a um campo específico. A auditoria identificou
  rejeições reproduzíveis de spans reconstruídos em elipses, rótulos
  válidos de categorias e scope vazio; o prompt contextual também podia
  ultrapassar o limite de 2.600 caracteres do transporte estruturado.
- Ajustes: prompt menor; resolução de rótulos exclusivamente para IDs
  autorizados; expansão de predicado compartilhado independente do assunto;
  validação obrigatória de sujeito e alegação no trecho literal; contestação
  nominal de item sem plano tenta reinterpretar somente o trecho indicado,
  com pesquisa fresca. Marcação de motivos de rejeição sem registrar saída
  bruta, dados pessoais ou valores alegados. Nenhuma alteração de taxonomia,
  banco, orçamento de contexto de 4.096 tokens ou critérios de evidência.
- O relatório de regressão Windows (Texto colado, 13h28) apresentou 11
  falhas e 2 erros em 1.115 testes, com chamadas indevidas ao runtime real
  e ao inicializador WASI. Os testes de rotas agora isolam os transportes estruturados
  por padrão e substituem explicitamente as propostas quando testadas;
  a inicialização opcional também é simulada no teste de servidor morto.
- Regressões novas: elipse nominal com rótulo válido, duas verificações
  independentes e gravação; rejeição de troca de valores; correção nominal
  após falha de todos os planos; elipse astronômica em outra categoria.
  Não há ajuste específico para Python, Linux ou entidade individual.
- Validar novamente com o Qwen/Tavily reais no Windows usando
  scripts/validate_learning_live.py --executar. Confirmar os dois fatos,
  revalidação, fonte oficial e recuperação Local sem histórico em outro
  processo. Ainda não há comprovação real da correção deste lote; manter
  treinamento e conclusão da prioridade 2 bloqueados.

Resultado local da revisão: 1.118 testes aprovados, com Qwen/Tavily
simulados no teste de integração. Windows real ainda não reexecutado.

### Integração gradual do laboratório v7 (20/12/2026)
- Referência congelada: `experiment/p04-semantic-lab`, commit remoto `0b029f3c5606e1284e8260926cda46783dd3bebd` (árvore c790c8dc1ed1e4a3c32bd32304bd04307840fbf2). Relatório real v7: 20/20 critérios, 17 turnos, 4 consultas Tavily, 3 fatos recuperados após reinício; pico 12081 MiB RAM / 4495 MiB VRAM.
- Branch de integração independente: `feature/p04-semantic-integration`. Porta Qwen e Tavily v7 para o backend normal, com seleção prévia SINAPSE, revisão e classificação, citações verificadas, limite de 4096 tokens, 12 completions e 6 chamadas Tavily por mensagem, pisos de RAM/VRAM do laboratório. Hash SHA-256 do GGUF 4B verificado antes de aceitar o modelo menor.
- Ativação deliberadamente opcional: `semantic_v7_enabled: true` no JSON de configuração local, modelo Qwen3.5-4B-Q4_K_M.gguf, SINAPSE habilitada; o modo local não consulta a internet, modo híbrido respeita proibição explícita. Rotas de ferramentas, identidade, relógio e preferências continuam existentes.
- As tabelas `sinapse_v7_facts`, `sinapse_v7_events` e `sinapse_v7_contested` são uma projeção **transitória no mesmo arquivo SQLite**, não outro banco. O esquema legado e seus dados ficam intactos. Por enquanto não há migração/unificação automática das evidências antigas; o v7 não reutiliza esses registros antigos. Para fatos tratados pelo v7, não há segunda passagem pelo aprendizado antigo. A convergência das projeções e a recuperação dos pacotes legados são pendências antes de ativação padrão.
- Contexto público limitado ao chat atual, dados privados excluídos; journal de evidências persistido independente do histórico de mensagens. Limitação: índice FTS temporário reconstruído ao abrir uma conexão; medir escala real antes de ativar por padrão.
- Validação automatizada: 1194 testes de regressão aprovados com inferência/pesquisa simuladas e SQLite real, incluindo rota de mensagens, contestação e nova conversa offline. O laboratório v7 permanece preservado. Teste real da integração ainda não executado no PC. `scripts/validate_semantic_integration.py` utiliza somente runtime/modelo da instalação indicada, porta livre e banco de teste no diretório Logs da branch de integração, sem copiar o banco de produção. Não mesclar nem ativar padrão até aprovação real e testes orgânicos.

### Revisão da contestação na integração v7 (20/12/2026)
- Relatório real `report(20261221-004525).json`: 4/6 critérios. Aprendizado em lote, fonte oficial, persistência e isolamento do legado aprovados. Contestação da capital da Austrália falhou em `independence` (2 referências propostas, 1 sustentada); a recuperação após reinício perdeu o evento 2 por suspensão prematura, não por perda do SQLite.
- Causa: `Coordinator.turn` chamava `Store.contest` antes de pesquisar, transformando qualquer afirmação em bloqueio. Removida a suspensão antecipada. Se a revisão for inconclusiva (inclusive ausência de rede, fontes insuficientes e resposta inválida), o último fato íntegro, válido e não suspenso pode ser apresentado como **último conhecimento validado**, com ressalva e status `retained`. Nenhuma evidência nova é aceita nem o evento/data de validação renovado. Divergência sinalizada pelo revisor é informada explicitamente; o sinal não constitui prova de uma alteração.
- Prova suficiente continua necessária para atualizar a projeção e o histórico; a atualização é transacional. Se uma alternativa comprovada não puder ser persistida, tenta-se suspender a projeção desatualizada. Registros já suspensos ou vencidos não ganham liberação automática. Nenhuma exceção por assunto, nenhuma chamada extra a Qwen/Tavily, sem nova tabela.
- O relatório distingue `revalidada` de `inconclusiva_preservada`; aceita a segunda somente se a resposta mantiver o valor correto e o mesmo evento anterior, com tentativa real de busca. Isso valida resistência a correções falsas, não declara que a revisão inconclusiva foi comprovada. A correção efetiva por evidência diferente continua coberta pela regressão da rota.
- O projeto original e o laboratório v7 não foram alterados. Reteste real ainda pendente; não promover a integração antes de aprovação.

- Regressão após a correção: 1197 testes automatizados aprovados (79 da integração semântica); execução real ainda pendente.

### Unificação gradual da SINAPSE (20/12/2026)
- Relatório real `report(20261221-022406).json`: 6/6 critérios aprovados. Contestação inconclusiva preservou evento 2; Python foi revalidado no evento 3. Após reinício, ambos foram recuperados com 1 chamada Qwen, 0 Tavily e busca FTS ~0,997 ms. Não constitui prova de acurácia universal.
- Portada a recuperação dos quatro formatos antigos (tipado, relação aberta, ano de fundação, município) à projeção v7 no **mesmo SQLite**, com os validadores originais, confirmação no diário aceito, checagem de privacidade, taxonomia e data. A migração é transacional, idempotente, sem IA e sem internet. Fontes antigas que armazenavam apenas links continuam links; nenhum trecho foi inventado. Não se amplia a validade histórica.
- Nenhuma tabela antiga é apagada ou sobrescrita; registros vencidos, contestados, sem diário válido ou ambíguos ficam no acervo original, sem promoção automática. Identidades equivalentes são consolidadas quando concordantes. Um conhecimento nativo v7 não é substituído por projeção legada; uma importação cuja comprovação anterior foi invalidada permanece suspensa até revisão.
- Alterações no acervo legado marcam a importação pendente; sem alterações, apenas uma consulta de estado. Índice FTS5 persistente com fila SQLite incremental: reindexa somente IDs modificados, sem reconstrução por mensagem. Fallback lexical preservado para builds sem FTS5; gatilhos escrevem apenas na fila comum. Pacotes revisados continuam read-only e respostas verificadas de especialistas podem ser recuperadas antes da geração, sem sobrepor registros aprendidos/contestados.
- Escopo: projeção dinâmica unificada nas mensagens elegíveis do v7, legado mantido para compatibilidade das rotas não migradas e rollback. Não é remoção definitiva das rotas antigas, nem migração dos bancos privados/histórico. A validação real ainda precisa confirmar a integração e a escala; configuração padrão continua inalterada.
- O comando de validação existente ganha um sétimo critério: migração e recuperação offline de um fato de teste controlado no banco descartável, com procedência, evento e data preservados. Não é uma consulta real das páginas desse fixture nem uma leitura do banco do usuário. Nenhum arquivo do projeto original ou laboratório v7 foi alterado.

- Suíte final: 1.205 testes automatizados aprovados; 87 testes semânticos e de migração. A validação de campo da nova versão permanece pendente.

### Promoção da integração aprovada à P04
- Relatório real de unificação `report(20261221-024040).json`: 7/7 critérios aprovados no banco descartável, inclusive recuperação da informação legada controlada e recuperação após reinício sem pesquisa. Contestação inconclusiva preservou o evento previamente verificado; atualização por evidência diferente coberta pelos testes de regressão, não comprovada por esse caso real.
- Promoção à única branch de desenvolvimento P04 `feature/p04-cognitive-optimization`; checkpoints do laboratório e da integração preservados. A master permanece intacta.
- Ativação local explícita pelo script `scripts/activate_semantic_v7.py`: fecha-se a aplicação, cria-se backup SQLite consistente (incluindo WAL via API SQLite), confere integridade e vínculos, ensaia migração em cópia descartável, compara todo acervo anterior, migra de forma aditiva, confere diário e dados preservados, valida SHA-256 do modelo e grava override portátil local. Não elimina modelos, conversas, categorias nem tabelas anteriores; preserva o modo escolhido e habilita provedor local/SINAPSE. Nenhum envio de dados pessoais ou pesquisa durante a migração.
- O banco real do PC não foi acessado nesta sessão. A ativação e a conferência desse banco dependem de executar o script na instalação original; não apagar backups nem o laboratório antes disso. Rotas residuais e testes orgânicos continuam pendentes. O override local não é versionado e mantém a configuração base e modelo anterior disponíveis.

- Regressão da promoção: 1.209 testes aprovados; quatro testes adicionais do ativador cobrem backup/ensaio, repetição idempotente, modelo inválido, banco corrompido e falha de configuração. CLI isolada `python -I` conferida.

### Regressão orgânica de continuidade (21/12/2026)
- Sessão real após ativação: mensagens 2149–2175. Qwen/SINAPSE v7 ativo no modo híbrido, mas apenas três turnos chegaram à pesquisa; nenhum evento recuperado. Perguntas curtas, correções e explicações sobre uma personagem perderam o escopo da obra, ou caíram em chat/clarify/interpretation_failed. As buscas realizadas também não consolidaram conhecimento. O log agregado anterior não contém a causa individual da rejeição das evidências.
- Causas arquiteturais confirmadas: duas interações de histórico, resposta anterior substituída por marcador, âncora apagada por respostas intermediárias, pedido explícito de pesquisa não contemplado pelo encaminhamento factual, rejeição de elipses sem pronome. Contexto agora mantém até oito turnos públicos e 3.600 caracteres, com perguntas e respostas anteriores como pistas **nunca como provas**. Último alvo factual sobrevive a esclarecimentos, respeitando troca explícita de assunto e fronteira privada; pedidos curtos de atributo, confirmação e pesquisa explícita passam pela interpretação contextual. Qualificadores preservam distinção entre entidades e obras; pedidos de pesquisa sem assunto novo reutilizam a relação já identificada. Nenhuma regra contém nomes de personagens, jogos ou assuntos dos testes.
- Prompt semântico revisado para identificar pedidos, evitar respostas factuais no modo chat e evitar perguntas redundantes; descrições extensas até 1.600 caracteres têm oportunidade de entrar no v7. Orçamento real continua 4.096 tokens: transporte corta exclusivamente o histórico mais antigo se precisar, nunca o pedido atual nem evidências. Limites de chamadas, classificação e prova, SQLite, SINAPSE e isolamento privado preservados; diagnósticos de etapa, disponibilidade de pesquisa e motivo de rejeição ampliados sem registrar texto pessoal.
- O teste orgânico anterior é reprovado apesar dos 7/7 critérios controlados. O script de integração ganha `--contexto` para testar cinco critérios adicionais usando Qwen/Tavily reais e um banco descartável: identificação e escopo, pesquisa explícita, propriedade após conversa, consolidação e recuperação após reinício. Fonte insuficiente reprova aprendizado; critérios separados não confundem interpretação com prova. Ainda não há medição real da correção no PC, nem comprovação de que a política atual de fontes cubra todos os assuntos.

- Regressão automatizada da alteração: 1.218 testes aprovados (96 semânticos); nove testes novos de contexto, privacidade, pesquisa e orçamento. Inferência/pesquisa simuladas em CI; validação real adicional pendente.

### Revisão após relatório contextual real (21/12/2026)
- `report(20261221-032044).json` reprovou 4/5 critérios novos (8/12 no total), preservando 7/7 critérios anteriores. Identificação de Rebecca e escopo aprovada, mas pedido de pesquisa perdeu o alvo em dois planos rejeitados como `unrelated_research_target`; atributo isolado retornou chat; nenhuma personalidade persistida ou recuperada. Há sinais de referências alheias ao assunto aprovadas pelo revisor. Descrição da obra teve 1 fonte proposta e 3 indicadas como sustentação, sem interseção independente suficiente.
- Pedido de pesquisa sem novo assunto com uma única âncora retoma a identidade previamente interpretada, sem inferência repetida; verificação/classificação/persistência continuam obrigatórias. Atributo breve contextual recebe plano factual e preserva a propriedade literal e o escopo se Qwen identificar a entidade anterior. Agradecimentos e confirmações simples não acionam pesquisa. Alias literal entre títulos explicitamente apresentados em parênteses pode reutilizar a mesma identidade e evento, sem equivalência arbitrária de homônimos nem nova tabela.
- Busca agora exige entidade e escopo no trecho efetivamente apresentado, seleciona janelas adjacentes relevantes e rejeita páginas alheias antes da revisão. Cada fonte aprovada precisa conter individualmente a entidade, o escopo e o valor ou âncora literal revisada. Uma única confirmação oficial competente ou duas independentes continuam necessárias. Na divergência estrutural entre IDs propostos e sustentados com evidências relevantes já disponíveis, uma única reparação da proposta (mesmo valor) e nova revisão são permitidas sem nova pesquisa; não recuperar resultado negativo, conflito ou evidência insuficiente por insistência.
- Ampliado catálogo de publicadores editoriais independentes em várias áreas (tecnologia, ciência, cultura, entretenimento e esportes), não por entidade específica. Busca alternativa de descoberta aberta somente quando a restrita não encontra publicadores relevantes suficientes e não há domínio oficial conhecido; o mesmo filtro de publicador, identidade e prova continua obrigatório. Nenhum domínio é rotulado oficial por semelhança ou opinião do modelo. Preservados limites de seis requisições Tavily, doze inferências, 4.096 tokens, privacidade, esquemas e acervo existente.
- Registros existentes não são apagados nem invalidados em massa; revalidação sob demanda mantém rastreabilidade. Os testes sintéticos cujos trechos mencionavam outra entidade foram ajustados para representar a evidência correta, sem afrouxar a prova; novas regressões cobrem pesquisa contextual, atributo, alias, relevância, âncoras por fonte, reparação, ausência de rede e rota/SQLite real. Validação com Qwen/Tavily reais no PC ainda pendente; executar o mesmo teste com `--contexto` (revisão v7-context-3).

- Resultado automatizado: 1.228 testes aprovados, incluindo 10 novas regressões específicas e de rota. Sem execução real de Qwen/Tavily nesta sessão; a aprovação de campo permanece pendente.

### Correção integrada após a regressão real v7-context-3 (21/12/2026)
- Relatório recebido `report(20261221-033253).json`: REPROVADO, 5/12. Os três critérios de interpretação contextual (entidade, pesquisa e atributo) passaram, assim como proteção e recuperação controlada do legado; perderam-se lote, contestação, fonte, persistência e recuperação offline. As fontes de Python efetivamente retornaram valor verificado, mas a classificação falhou duas vezes; Austrália falhou por `invalid_anchor`/`value_absent_from_evidence`; personalidade teve revisão com dois IDs de suporte e uma referência proposta, seguida de `proof_repair_failed`. O relatório não contém a saída bruta dos classificadores, portanto não permite afirmar qual campo específico era inválido.
- v7-context-4: extração propõe valor e IDs; a revisão independente pode reconhecer tradução/paráfrase por ID, e Python conserva o trecho literal original já apresentado, sem pedir ao Qwen que redigite uma citação. Mantidos interseção da extração/revisão, adequação de entidade/escopo, fonte oficial competente ou duas independentes, rejeição de conflitos/cópias e prova por trecho individual. IDs fora do slot e âncoras legadas inventadas continuam rejeitados. A equivalência semântica é decisão do modelo, não uma prova matemática: exige validação de campo.
- Classificador agora seleciona caminho autorizado e ID entre as evidências já aceitas, sem reescrever uma âncora textual redundante; schema vinculado ao slot e catálogo compacto. Um novo atributo de entidade com o mesmo escopo literal/alias compatível pode reutilizar categoria de registro fresco, não contestado e com destino único; jamais reutiliza automaticamente categoria de homônimo sem escopo. Conhecimento sem categoria autorizada continua sem persistência.
- Uma proposta com cobertura independente já sustentada pode ser reformulada concisamente, sempre com nova revisão. Quando a prova é insuficiente (não conflito/cópia) e houve uma única busca restrita, a consulta alternativa sem valor alegado pode obter novas evidências; somente novo trecho entra em novo pacote limitado a três publicadores, preservando uma referência anterior para revisão. Não reexecutar revisão sem evidência nova só para obter resposta favorável; respeitar páginas fornecidas, privacidade e limites de 6 buscas/12 inferências/4096 tokens, reservando chamadas para classificação. Temperatura de extração/revisão/classificação reduzida a 0,2, mantendo interpretação contextual e conversa inalteradas. Não foram adicionadas regras por entidade, alteradas tabelas ou modificados backups/modelos.
- Regressão automatizada: 1.237 testes aprovados, incluindo 9 novos testes de evidência por ID, classificação, escopo, recuperação, busca alternativa, conflito e reformulação revisada. Testes de campo continuam pendentes: mesma CLI de validação com `--contexto`, revisão v7-context-4; o banco de teste é descartável. Não declarar 12/12 reais nem iniciar treinamento até comprovação.

### Ponto de retomada — relatório real v7-context-4 (21/12/2026)
- Relatório `report(20261221-035522).json`, revisão v7-context-4, código publicado em `0036f332d27729457b092ce6e142186f6a2ac843`: 10/12 aprovados, resultado global REPROVADO. Recuperados todos os cinco critérios perdidos na revisão anterior (lote, contestação, fonte, recuperação e persistência); os cinco anteriores continuam aprovados. Contestação real desta vez **revalidada**, não apenas preservada: Canberra, evento 3. Python verificado na fonte oficial e salvo no evento 4. Ambos recuperados em novo chat local sem consultas externas (eventos 3 e 4). Acervo legado controlado recuperado (evento 5). Interpretação contextual de entidade, pesquisa e atributo aprovada.
- Únicas pendências dos 12 critérios: `contexto_aprendizado` e `contexto_recuperacao`. A obra foi aprendida (10 episódios, evento 6); o cenário da entidade contextual foi corretamente preservado, mas descrição e personalidade de Rebecca não foram consolidadas. Nos quatro turnos de pesquisa da personagem, três fontes foram selecionadas e somente uma proposta/sustentada; motivo `independence`. Cada busca alternativa retornou oito resultados, mas zero elegíveis: domínios não aprovados ou URLs inválidas/privadas. A pesquisa restrita trouxe páginas de divulgação comercial e material de imprensa que podem tratar da obra sem comprovar o atributo requerido. Não há evidência no relatório de erro do SQLite ou da identificação do alvo; a recuperação contextual falhou porque não existia evento validado desse atributo.
- Prioridade da retomada: aprimorar de forma generalista a descoberta e seleção de fontes primárias/independentes realmente pertinentes à propriedade consultada (incluindo filtragem de páginas promocionais ou irrelevantes, ranking por relação, consulta alternativa mais específica e verificação de autoridade), antes de mexer na classificação/recuperação já aprovadas. Não criar regras para personagens ou assuntos de teste, não relaxar a exigência de evidência independente ou aceitar fontes por mera aparência, não repetir consultas idênticas sem benefício. Preservar os 10 critérios, 4096 tokens, privacidade, acervo, limites de chamadas e versão funcional; repetir os mesmos 12 critérios reais no banco descartável após regressões automatizadas. Treinamento, painel SINAPSE e demais melhorias após aprovação do ciclo. Nenhuma alteração funcional feita neste registro.

### P04 — descoberta contextual de fontes, v7-context-5 (21/12/2026)
- Retomada do relatório real 035522 (10/12), sem mudar taxonomia, armazenamento, interpretação, privacidade, 4096 tokens ou critérios de aprovação. A consulta alternativa anterior aberta retornava zero fontes elegíveis. Exemplos de campo: páginas de comércio/press releases eram selecionadas por mencionar a entidade, sem corroborar o atributo. Pesquisa externa confirmou que podem existir documentos primários pertinentes fora dos domínios cadastrados; o simples fato de existir não comprova que Tavily os encontrará ou conseguirá extraí-los.
- Seleção generalista: páginas promocionais, lojas, resultados de busca e republicações de releases não contam como editoriais independentes para atributos não comerciais (fontes oficiais verificadas e páginas indicadas conservam tratamento próprio). Consultas alternativas com escopo usam título/entidade delimitados e vocabulário da relação, catálogo editorial confiável ampliado em áreas diversas, até doze resultados em uma única consulta, mantendo máximo de três trechos no pacote. Não são usadas as alegações do usuário como termos. Nenhuma regra por personagem, obra ou assunto de teste.
- Descoberta de primárias: documento de referência elegível que identifica entidade/escopo pode indicar URL HTTPS exata explicitamente atribuída como oficial e nomear o emissor no texto e no link. Apenas URL pública e literal, sem credenciais, query, IP, redirecionamento arbitrário ou adivinhação; extrair somente o endereço indicado, exigir emissor corroborado no documento e passagem pertinente, guardar origem/atribuição e trecho verificável. É uma verificação conservadora de procedência, dependente da qualidade da referência, não comprovação criptográfica de titularidade. Se faltar atribuição/extrair falhar, a busca complementar continua sujeita ao catálogo e à mesma revisão factual. A documentação primária descoberta ganha prioridade no pacote, preservando uma fonte anterior. Não é permitido aceitar qualquer domínio que se declare oficial.
- Cabeçalhos e linhas curtas do documento podem compor janelas adjacentes; o título real da página pode contextualizar o escopo se a entidade estiver no corpo. Não cruzar cabeçalhos de outras seções nem trechos bloqueados por privacidade. Mantidos orçamento de seis requisições Tavily/doze inferências e três publicadores por prova, revisão semântica e exigência de autoridade oficial ou duas independentes. Sem novos bancos, modelos, branches ou alterações de configuração.
- Testes de regressão: 1.244 aprovados, incluindo sete novos testes de descoberta, procedência, URLs indevidas, cabeçalho/escopo, filtragem comercial, consulta e aprendizado/recuperação de fato por documento atribuído. A execução foi simulada para Qwen/Tavily, com SQLite real. A extração real de um link antigo atribuído pode falhar, e ainda não há aprovação real do v7-context-5. Repetir os mesmos 12 critérios com `--contexto` antes de qualquer próximo recurso.

### v7-context-6 — integridade do valor e recuperação do escopo (21/12/2026)
- Relatório real v7-context-5 `report(20261221-093347).json`: 11/12 nominais, 10/12 efetivos. O atributo personalidade foi persistido no evento 7 com valor "Rebecca", apesar de três fontes aprovadas. O critério anterior aceitava qualquer valor não vazio. Em novo chat, a pré-busca encontrou o evento, mas o seletor retornou "other" e o plano omitiu o escopo, levando a resposta offline sem recuperação.
- Correção generalista: validar que o valor responde à propriedade (checagem estrutural de repetição do sujeito/propriedade e julgamento semântico explícito na revisão existente). Uma reextração distinta e nova revisão são permitidas dentro do orçamento atual, mantendo a rejeição de contradições/cópias. Autoridade da fonte não dispensa a relação entre a prova e a afirmação. Valores tautológicos antigos não são reutilizados nem apagados; podem ser substituídos por conhecimento comprovado. Classificação orientada pelo tipo da entidade, não pelo valor da relação.
- Recuperação: conciliar escopo omitido pelo plano com o único registro válido da pré-busca quando sujeito, propriedade e escopo/alias estão explicitamente presentes no pedido. Não assumir escopo por nome isolado, não misturar homônimos e não adicionar inferência extra. Recuperar valor e evento originais por identidade exata.
- Teste de campo fortalecido: exige atributo significativo conforme o fixture, escopo, valor, prova e evento realmente persistidos no SQLite, e o mesmo evento recuperado após reinício sem pesquisa. Termos esperados pertencem apenas ao teste, não à lógica de produção.
- 1.252 regressões automatizadas aprovadas, incluindo oito novos testes de integridade e recuperação. Inferência/rede simuladas; novo teste real dos 12 critérios pendente. Contexto de 4.096 tokens preservado, sem alteração de esquema, banco real, modelo ou master.

### v7-context-7 — revisão semântica por evidência (21/12/2026)
- Relatório real `report(20261221-094429).json`: 8/12. Regressões no lote e na contestação: a revisão marcou `relation_mismatch` e aprovou zero fontes para os dois slots; o reparo falhou. Python foi salvo após busca complementar; Canberra somente na contestação (novo fato, não revalidação). Ambos foram recuperados offline. O atributo contextual não foi salvo: relação rejeitada inicialmente e uma única fonte apoiou a proposta reparada. Não havia evento para recuperação contextual. O relatório anterior não continha o valor proposto rejeitado, portanto não permite provar se cada rejeição foi falsa ou correta.
- Retirada a decisão global redundante `answers_property` do contrato de revisão; os IDs em `supports` continuam exigindo que cada trecho confirme diretamente sujeito, escopo, propriedade e valor. Extração e revisão independentes com prompts mais curtos; para atributos descritivos, selecionar um detalhe concreto corroborável. Preservados rejeição estrutural de tautologias, interseção de extração/revisão, ancoragem literal ou paráfrase explicitamente confirmada, independência de publicadores, negação/conflito e fonte oficial competente.
- Reparos de tautologias recebem agora o valor explicitamente rejeitado. A busca complementar pode ocorrer após o fallback inicial, somente dentro dos limites preexistentes (12 chamadas de inferência e 6 solicitações de pesquisa por mensagem); consultas distintas por alvo, sem alegação do usuário. Prioriza trechos novos e mantém fonte efetivamente apoiada; não substitui uma fonte explícita nem repete prova contraditória. Diagnóstico registra o valor público permitido e IDs propostos/apoiados, sem copiar os textos brutos.
- Testes generalistas adicionais: contrato de revisão sem decisão duplicada; recuperação de novas provas após fallback e persistência/reuso offline do mesmo evento com alias de escopo; não repetir consultas. 1.255 regressões automatizadas aprovadas com dependências do projeto, 133 semânticas. A validação de campo mantém os mesmos 12 critérios rigorosos, sem afrouxar a prova ou alterar o banco original. Qwen/Tavily reais ainda pendentes.

### v7-context-8 — auditoria comparativa e correção da validação (21/12/2026)

Referência de campo `0036f33` (v7-context-4, relatório 035522). Comparação com os relatórios 093347, 094429 e 095315, respectivamente v5, v6 e v7. As execuções tiveram 10, 11, 8 e 6 aprovações nominais, das quais uma era falso positivo na v5 (o próprio nome no campo de personalidade).

**Evidências e limites do diagnóstico**

- Na v7, a busca e a revisão da capital retornaram a proposta Canberra com interseção S1/S2, mas `proof` recusou o valor por falta de correspondência literal ou de tradução confirmada em pelo menos um trecho. A recusa ocorreu no lote e na contestação. Sem o segundo evento, os critérios de persistência e recuperação do par também falharam. Python continuou disponível no reinício. Não há indício de perda de um registro gravado nesse teste.
- Conferência independente dos documentos citados no relatório. O [artigo em inglês](https://en.wikipedia.org/wiki/Capital_of_Australia) grafa Canberra, e o [documento brasileiro](https://www.gov.br/agricultura/pt-br/assuntos/relacoes-internacionais/adidos-agricolas/australia/RELATRIOAGRONEGCIOAUSTRLIAv.cgaag22.09.2022.pdf) grafa Camberra. A divergência reproduz a recusa quando a revisão apoia os dois IDs mas não assinala a equivalência. As versões anteriores não guardaram os trechos recebidos nem a lista grounded, então não é possível atribuir a falha histórica exclusivamente à grafia.
- O contexto e a propriedade foram reconhecidos. A extração propôs aparência e depois uma indicação a prêmio, ambas com apenas um ID proposto. O código podia descartar um trecho mais informativo no empate entre resumo e documento, e permitia propor o atributo antes de identificar as expressões de origem. O reinício encontrou zero eventos correspondentes. Não há prova de que as fontes selecionadas sustentavam um traço em comum.
- A resposta de uma validação controlada não estabelece acurácia em conversa livre. Um teste de contestação de alegação falsa mede revalidação ou preservação do evento. Correção efetiva de um valor diferente continua coberta em teste separado da rota.

**Alterações**

- Restaurados os contratos de extração, revisão e classificação da v4 para fatos simples. Mantidos os bloqueios de valores vazios/tautológicos, privacidade, fontes independentes, escopo, recuperação por apelido de título e histórico. O ranqueamento prioriza a presença de entidade e propriedade na mesma frase e desempata a favor de conteúdo mais rico.
- Para nomes próprios simples com uma grafia literal e uma variante de uma letra já indicada por outro publicador e pelo revisor, uma confirmação semântica adicional pode resolver a divergência antes de nova busca. Similaridade sozinha não autoriza gravação. Ambiguidade, códigos, números, conflito, cópias ou ausência de confirmação impedem esse reparo. A grafia original é mantida na prova.
- Em pedidos com escopo, Qwen primeiro identifica expressões literais por fonte. Python exige correspondência por palavra no trecho de origem, e a revisão deve confirmar a relação pedida e as traduções. Até dois trechos distintos por publicador (máximo conjunto de 1.000 caracteres) contam como uma fonte. O segundo trecho não mascara cópias. Pedidos mistos separam os formatos para evitar que a falha de um descarte o outro. O relatório diferencia IDs pertinentes, literais, citados e confirmados semanticamente, além do resultado da comparação de grafias.
- Sem mudança no esquema SQLite, no modelo, nos 4.096 tokens, nos limites por mensagem ou nos critérios do validador. Uma comparação ortográfica ou um lote misto pode exigir inferência local adicional. Nenhum banco de usuário foi aberto.

**Validação**

- 1.265 testes aprovados, incluindo 143 semânticos. Novo teste `test_semantic_v7_acceptance.py` executa os 12 critérios juntos pela rota da aplicação, com SQLite descartável, respostas HTTP e inferência simuladas. Os 12 passaram no cenário controlado. Há testes negativos de cópias, conflitos, grafias ambíguas, falta de confirmação, citações inexistentes e isolamento de lotes. Nenhuma consulta Tavily real nesta execução.
- A validação v7-context-8 com o GGUF e serviço reais ainda está pendente. O teste controlado não mede a qualidade das respostas que o Qwen gerará nem a cobertura das buscas de campo.

### v7-context-9 — extração de atributos com escopo (21/12/2026)

**Referência preservada** em `11fdc14` na branch `feature/p04-cognitive-optimization`. O relatório de campo da v7-context-8 (100631, Qwen3.5-4B e Tavily) registrou 10/12. A entidade, a obra e o atributo foram identificados. A proposta descrevia a participação em uma prequela em resposta a uma pergunta sobre personalidade. Dos dois trechos citados, apenas um foi localizado literalmente. O revisor não confirmou nenhum. A pesquisa alternativa não trouxe evidência nova. Sem gravação do atributo, o evento anterior sobre a entidade não respondia à pergunta após o reinício. O relatório não contém os trechos completos e não permite concluir se havia um traço comum nas fontes.

**Mudança isolada.** Após a rejeição de todas as citações de um atributo com escopo, a etapa `attribute_focus` faz no máximo uma nova extração local por item, se houver orçamento e cobertura potencial por uma fonte oficial ou duas independentes. O Qwen recebe a propriedade a preencher e um campo por fonte, sem a resposta recusada. Python exige expressões novas presentes nos respectivos trechos e bloqueia a repetição do valor. Só uma proposta com evidência suficiente segue para revisão separada contra os textos originais. Conflito ou cópia impedem o reparo. A etapa não chama o Tavily. A pesquisa alternativa existente continua disponível quando cabível.

Não houve alteração no primeiro caminho de extração, na regra de prova, no limite de 4.096 tokens, na classificação, no SQLite, na recuperação ou nos critérios de aprovação. O relatório identifica a revisão e o resultado do reparo. O custo adicional, quando necessário, é uma extração e até uma revisão locais, sujeitas aos limites de transporte.

**Validação controlada.** O novo cenário com inferência e HTTP simulados reproduziu 10/12 antes da correção. Após a mudança, o cenário original e o de rejeição inicial passaram nos 12 critérios pela rota de chat, com SQLite descartável e recuperação do mesmo evento sem pesquisa após reabertura. Foram aprovados 1.272 testes, incluindo 150 semânticos. Há cobertura de outro assunto, insuficiência de fontes, citações inválidas, cópias, conflitos, tradução sem confirmação, limite de chamadas e continuidade da pesquisa alternativa. Nenhum banco pessoal ou crédito Tavily foi usado. A validação da v7-context-9 com o modelo e o serviço reais permanece pendente.

### v7-context-10 — recuperação unificada de atributos (21/12/2026)

Referência preservada: `70bf9a7` (v7-context-9). Relatório real 101835: 10/12, mesmos indicadores nominais da v8, mas com regressão na entidade. A v8 gravou e revalidou Rebecca (eventos 6 e 7), enquanto a v9 rejeitou as âncoras inicialmente e recebeu apenas o nome na reextração. Na personalidade, o valor "Rebecca" foi rejeitado como não informativo; a tentativa genérica falhou e a condição anterior de `attribute_focus` não foi satisfeita. A busca alternativa não produziu novidade. Sem atributo gravado, o reinício offline não podia recuperá-lo. O relatório anterior não conservava os trechos recebidos, portanto não comprova que havia evidência suficiente em comum.

**Correção:** para fatos com escopo e cobertura potencial, um único reparo por fonte trata valores tautológicos, rejeição integral, âncoras inválidas, falta de correspondência e cobertura independente insuficiente. O reparo focalizado substitui a repetição genérica nessas condições, sem alimentar o Qwen com a resposta recusada. Quando falha apenas a âncora de um valor, permite uma nova citação literal para esse valor, sob revisão independente. Uma terceira citação inválida é descartada antes da revisão; continuam obrigatórias duas fontes independentes ou uma oficial que comprovem o valor. Conflitos, cópias, ausência de prova e limites de chamadas continuam bloqueando a gravação. O caminho normal de fatos simples e as buscas permanecem inalterados.

**Validação:** o cenário que reproduz a âncora inválida da entidade seguida pelo nome tautológico no atributo falhou ao executar o código v9 e passou com v10. Os 12 critérios foram aprovados nos três cenários positivos simulados, incluindo o cenário original e o reparo da v8. O critério de entidade agora exige gravação verificada e continuidade com conhecimento confirmado; um teste negativo comprova que a regressão antes oculta reprova o critério. Os trechos públicos enviados para extração contextual ficam registrados exclusivamente no relatório do validador descartável, sem histórico pessoal ou credenciais, para diferenciar ausência de evidência e erro do modelo. 1.275 testes aprovados (153 semânticos). Sem alterações de esquema SQLite, modelo, orçamento de 4.096 tokens ou banco do usuário. Nenhuma consulta real consumida neste ambiente; confirmação no PC permanece pendente.

### v7-context-11 — seleção de evidência por identificadores (21/12/2026)

Referência preservada: `e4d293c` (v7-context-10). Relatórios reais 102720 e 102938: 9/12 com o critério de entidade mais rigoroso. O reparo foi chamado, mas retornou `focus_invalid_quote`. O primeiro pacote da personalidade não trazia dois trechos diretamente corroborantes; a busca alternativa trouxe descrições compatíveis de dois publicadores, ainda assim a proposta foi rejeitada por âncora inválida. A descrição posterior da entidade foi gravada com caracteres de outro sistema de escrita sem respaldo nos trechos. Os fatos simples e a recuperação de Python/Canberra continuaram funcionando.

**Mudança de contrato.** Python divide os trechos de cada publicador em segmentos literais numerados, com no máximo 160 caracteres, mantendo os originais completos para revisão. O Qwen escolhe IDs vinculados ao slot e ao publicador e sintetiza um único fato. Python resolve os IDs, verifica a origem e monta as âncoras; o modelo não transcreve citações. O mesmo contrato vale para a extração inicial com escopo, reparo e busca alternativa. Um reparo local por item pode tratar também seleção omitida ou inválida, e respostas tautológicas sem escopo. Fatos simples aprovados mantêm seu fluxo de extração. Respostas em português com caracteres de outros sistemas de escrita exigem que esses caracteres/termos estejam nos trechos escolhidos, preservando nomes estrangeiros comprovados. Mantida a revisão semântica contra os originais, com provas independentes ou fonte oficial competente, sem aceitar IDs desconhecidos, publicadores duplicados ou cópias. Os IDs de trechos constam dos diagnósticos; o relatório descartável registra o mapa de evidências públicas. Sem novas dependências, alteração de armazenamento, modelo, orçamento de 4.096 tokens ou limites de chamadas.

**Verificação.** Os trechos efetivos do relatório 102938 foram reproduzidos localmente, com seleção e verificação simuladas: a entidade foi gravada no evento 1; a primeira tentativa de personalidade ficou inconclusiva; a busca alternativa gravou o traço corroborado no evento 2, recuperado offline sem pesquisa. Isso demonstra que os trechos disponíveis podem ser processados pelo novo contrato, sem comprovar que o GGUF selecionará os IDs corretos. 1.282 testes aprovados, incluindo 160 semânticos e os 12 critérios nos cenários positivos controlados. Testes de IDs inventados, duplicados, cruzados, seleção incompleta, conflitos, traduções, grafia, proteção de dados e recuperação do mesmo evento. Nenhum banco pessoal nem crédito Tavily foi usado. Validação real da v11 permanece pendente.

### v7-context-12 — confirmação explícita de equivalência semântica (21/12/2026)

**Referência preservada:** v7-context-11, commit `cfe74d2`, na branch `feature/p04-cognitive-optimization`. Relatório real 104211: 11/12 critérios nominais; apenas `contexto_entidade` reprovado (persistência e continuidade). Para a entidade, a seleção de S1.6 e S2.7 foi válida, ambos os publicadores foram apoiados pelo revisor, mas nenhum foi incluído em `grounded`. A tradução ficou sem confirmação explícita, e a gravação foi corretamente bloqueada por `value_absent_from_evidence`. A pesquisa repetida não resolveu a inconsistência.

**Correção localizada:** somente se a prova falhar por ausência de confirmação do valor e houver trechos literais previamente selecionados, relevantes ao escopo, aprovados pelo revisor e com cobertura potencial independente (ou oficial), solicitar uma confirmação semântica explícita por publicador, uma vez por item e dentro do orçamento existente. O Qwen recebe o valor original, os trechos selecionados e seus contextos; responde apenas IDs confirmados, conflito e cópia. Python verifica o contrato e reaplica integralmente a prova existente. Não cria novo valor, não promove IDs desconhecidos, não aceita aprovação parcial insuficiente, conflito ou cópia. A etapa não pesquisa na internet; o primeiro caminho aprovado não faz chamadas adicionais. Sem mudança de categorias, SQLite, modelo, limites, contexto de 4096 tokens ou critérios de aceitação.

**Validação:** 1.284 testes aprovados, 162 semânticos, os 12 critérios juntos aprovados nos cenários controlados, incluindo a omissão de `grounded` na entidade. Reproduzidos os trechos S1.6 e S2.7 registrados em 104211, conferidos contra os textos integrais de evidência de 102938, com inferência simulada: um acesso à pesquisa simulada, gravação da entidade e recuperação offline do mesmo evento. Os testes negativos cobrem ausência de confirmação, IDs inválidos, confirmação parcial, conflito, cópia e falta de independência. Não houve uso do Qwen/Tavily reais nem do banco pessoal nesta sessão. A aprovação nominal anterior do atributo não é uma garantia de precisão de todos os detalhes da proposição; a classificação e os demais caminhos aprovados foram mantidos, conforme escopo solicitado. A validação real conjunta continua pendente.

### v7-context-13 — corroborar com outro trecho do mesmo publicador (21/12/2026)

**Referência preservada:** v7-context-12, commit `fad21c0`. Relatório real 105256: 11/12 critérios, sem perda dos 11 anteriores. A etapa de equivalência foi executada, mas confirmou somente S1. S2.7 foi selecionado para a entidade; seu texto apresenta a personagem de modo indireto. A mesma fonte contém S2.2, uma afirmação explícita de participação no anime, contextualizada pelo título e demais passagens. O relatório permite identificar a confirmação parcial, não os motivos internos do modelo. A extração focalizada posterior não encontrou cobertura e a busca alternativa não trouxe prova utilizável. O atributo foi gravado no evento 6 e recuperado após reinício sem pesquisa; a precisão de todos os detalhes desse atributo continua uma limitação já registrada.

**Correção localizada:** quando a confirmação de equivalência é parcial e não atinge a independência exigida, conservar os IDs confirmados e oferecer ao modelo uma única fonte previamente selecionada e ainda não confirmada, com outros trechos numerados e o contexto original. Não oferecer o trecho rejeitado como nova escolha, nem suas versões contidas; não alterar a afirmação. O Qwen deve indicar um ID novo que comprove a afirmação inteira naquele publicador, ou retornar vazio; deve indicar conflito/cópia. Python restringe o ID ao publicador fornecido, conserva os trechos confirmados, verifica independência e validade do novo trecho, e reaplica a prova original. Somente uma prova verificada modifica a proposta armazenada. No máximo uma tentativa adicional condicionada à existência de trecho distinto e ao orçamento já disponível. Nenhuma pesquisa adicional nessa etapa; caminhos já aprovados permanecem iguais. Sem regra por entidade, alteração de categorias, banco, limites ou critérios.

**Verificação:** 1.286 regressões aprovadas (164 semânticas). Os 12 critérios juntos passaram também no cenário que reproduz a confirmação parcial; testes negativos incluem repetição de trecho recusado, ID inexistente ou de outro publicador, ausência de comprovação, cópia, conflito e falta de independência. Reproduzidos os trechos do relatório 105256, conferidos contra os textos de 102938, com inferência simulada: S1.6 conservado, S2.7 recusado, S2.2 selecionado, gravação e recuperação offline do evento 1; uma consulta simulada. A confirmação do novo trecho pelo Qwen real não foi observada nesta sessão. Nenhum banco pessoal ou crédito Tavily utilizado; validar os 12 critérios conjuntamente no hardware do usuário.

### v7-context-14 — precisão da corroboração e continuidade sem pesquisa redundante (21/12/2026)

**Versão de referência aprovada:** v7-context-13, commit `f92b220` (relatório real 110134, 12/12). Entidade aprendida no evento 6 e revalidada nos eventos 7 e 8; atributo no evento 9. Ambos os fatos foram recuperados após reiniciar, sem consultas Tavily, com classificação Entretenimento/Animes e mangás. Todos os 11 critérios anteriores permaneceram aprovados. O resultado confirma os critérios exercitados, não precisão universal.

**Achados:** o reparo confirmou S2.10, um trecho genérico cujo contexto completo de origem comprova a entidade, mas há passagens mais diretamente vinculadas (S2.2, por exemplo). Na continuação neutra, o plano marcou review=true e repetiu duas requisições do Tavily para a mesma identidade já válida; não havia pedido de verificação nessa mensagem. A consulta explicitamente solicitada no turno anterior foi legítima e permanece obrigatória. O turno sobre a descrição da obra ainda ficou inconclusivo, embora não reprovasse um dos 12 critérios.

**Mudanças restritas:** no reparo de corroboração, quando houver novos trechos que nomeiem explicitamente a entidade, oferecer somente esses candidatos; quando não houver, manter a seleção contextual existente. O contexto serve para resolver referências, não substituir a relação no trecho escolhido. Mantidos os IDs numerados e a prova semântica independente, sem mudanças no primeiro caminho aprovado. A recuperação e o plano compartilham um reconhecimento conservador de continuação neutra, sem nova entidade ou contestação; revisão marcada indevidamente pelo seletor ou plano deixa de forçar pesquisa. Reutilizar apenas a identidade efetivamente selecionada e o fato válido não contestado; novas propriedades, fonte fornecida, correções, pedidos explícitos de pesquisa e conhecimento vencido mantêm a verificação. Nenhum cache adicional, prazo de validade novo ou alteração de banco/modelo/contexto.

**Verificação:** 1.290 testes aprovados, incluindo 168 semânticos e os 12 critérios juntos, com Qwen/Tavily simulados. No cenário da confirmação parcial e classificação review incorreta, o turno neutro recuperou o evento existente com zero consultas, enquanto o pedido explícito continuou pesquisando. A reprodução dos trechos do relatório 110134 (conferidos contra os textos de 102938) excluiu S2.10 e preservou S2.2 como alternativa elegível; a seleção simulada gravou o fato e recuperou o mesmo evento localmente. Testes negativos de IDs, dados contestados/vencidos, novo atributo e verificações explícitas mantidos. A economia de duas requisições observada na comparação é uma expectativa para esse fluxo real, não uma medição nova do PC. Nenhum uso de Qwen/Tavily reais ou banco pessoal nesta sessão. A precisão de proposições compostas e a capacidade de responder a descrições amplas ainda requerem avaliação; a versão 13 é a referência de campo preservada até nova validação.

### v7-context-15 — descrições gerais por fato compartilhado (21/12/2026)

**Referência de campo preservada:** v7-context-14, commit `79b2e7d`, relatório real 130506. 12/12 critérios aprovados; a corroboração passou de S2.10 para S2.2 e as requisições Tavily totais caíram de 14 para 12; continuidade com zero pesquisa e evento 7 reutilizado. A descrição geral da obra não foi consolidada: a extração inicial devolveu o próprio título; o reparo propôs uma localização mais específica (Santo Domingo) que não foi corroborada. Os trechos numerados de três fontes têm Night City em comum; a pesquisa alternativa não retornou fonte elegível. O relatório conserva os trechos, não os documentos integrais.

**Mudança localizada:** para descrição geral sem escopo, se a extração normal não produzir prova, aplicar o reparo numerado existente com instrução específica para encontrar um fato básico comum (natureza, finalidade ou contexto), sem agregar detalhes de um só publicador. Python fornece até seis pistas lexicais compartilhadas por publicadores independentes, excluindo palavras da identidade e da propriedade; são somente pistas, não fatos nem autorização para gravar. A revisão semântica separada, regras de independência/cópia, classificação e persistência permanecem obrigatórias. Nenhuma regra temática, nova pesquisa, etapa de inferência, banco, limite ou alteração dos caminhos inicialmente aprovados. O reparo é elegível também quando uma descrição é omitida ou não apoiada; se a prova continuar insuficiente, manter a recusa.

**Validação:** 1.293 regressões aprovadas (171 semânticas), incluindo os 12 critérios juntos com descrição validada. O validador mantém seus 12 critérios e passa a reportar `context_overview_checks` separadamente; aprovação geral contextual exige também descrição significativa e persistida. Caso negativo comprova 12/12 e reprovação da verificação adicional se a descrição não for aprendida. Reprodução controlada dos trechos numerados de 130506, sem alegar reconstrução de documentos integrais: pista Night City, S1.3/S2.1 selecionados por inferência simulada, fato gravado no evento 1 e recuperado offline, um acesso à pesquisa simulada. Testes independentes verificam que termos repetidos não autorizam detalhes não corroborados, fontes do mesmo publicador não geram pistas e os demais critérios se mantêm. Nenhuma execução do modelo ou Tavily reais, nem acesso ao banco pessoal nesta sessão. Validar o novo relatório no PC antes de considerar esta versão estável.

### v7-context-16 — validação da recuperação de descrição geral (21/12/2026)

**Checkpoint real preservado:** v7-context-15, commit `fc4d343`, relatório 131621. Os 12 critérios e a verificação adicional de descrição geral foram aprovados com Qwen/Tavily reais. A descrição foi gravada no evento 6, categoria Entretenimento/Animes e mangás, com três publicadores aceitos pelo revisor. Total de requisições Tavily: 9 (12 na v14); continuidade com zero pesquisa. O relatório confirma a persistência da descrição, mas não a sua recuperação específica após reinício.

**Mudança exclusivamente no validador:** após a parada e retomada do servidor local que já integra o teste contextual de reinício, consultar a descrição em uma conversa nova, com uma pergunta reformulada e sem incluir o valor conhecido. Bloquear o transporte Tavily, exigir a mesma identidade, categoria, valor e evento explicitamente usado na recuperação, status local, um único fato, prova persistida inalterada e nenhuma nova entrada no diário de aprendizado. Registrar `context_overview_recall_checks` separado; aprovação geral exige tanto os 12 critérios originais como as verificações de descrição, aprendizado e recuperação. O teste não reinicia o processo Python inteiro da interface: reabre o SQLite e a memória no fluxo normal da API após o reinício do servidor de inferência, numa conversa distinta. Sem modificação de produção, modelo, SINAPSE, configuração ou critérios originais, nem consultas Tavily extras.

**Resultado controlado:** 1.294 testes aprovados (172 semânticos); os 12 critérios, persistência e recuperação da descrição foram aprovados na rota real com SQLite descartável em disco e serviços simulados. A recuperação usou uma inferência, zero pesquisas e o mesmo evento, sem nova gravação. Cenário negativo mantém 12/12 e descrição armazenada, mas reprova o resultado geral quando não recupera o evento. A confirmação com Qwen/Tavily reais e o reinício do servidor local no PC ainda depende da execução do validador atualizado.

### v7-context-17 — bateria orgânica inédita (21/12/2026)

**Checkpoint de campo v16 preservado:** commit `eaf978d`, relatório 132252, 12/12 e descrição geral persistida e recuperada (evento 6) em nova conversa após reinício do servidor de inferência, com uma inferência, zero buscas e nenhuma gravação adicional. Nove requisições Tavily no total. Nenhuma alteração no código de produção.

**Validação opcional `--contexto --ineditos`:** a bateria adicional inicia somente após todos os critérios e as duas verificações de descrição da v16 serem aprovados. Quatro conhecimentos inéditos no banco descartável (geografia, literatura, química e pintura) exercitam afirmação espontânea, contestação falsa, agradecimento sem consultas/gravações, continuidade pronominal, múltiplos assuntos em uma mensagem e classificação. Em dois novos chats locais após parar o servidor de inferência, exige recuperação dos mesmos fatos, valores, categorias, eventos e provas persistidos; nenhum novo evento ou acesso à rede. O relatório separa os 12 critérios originais de 11 verificações adicionais (`organic_checks`, `organic_details`, `organic_summary`), inclui respostas e evidências públicas para auditoria e contabiliza pesquisas e inferências. Os valores esperados e sinônimos do avaliador são apenas oráculos de teste, não regras de produção, nem fatos pré-carregados. A bateria não comprova uma taxa universal de acerto; a naturalidade das respostas ainda merece avaliação humana.

**Validação controlada:** 1.296 regressões aprovadas (174 semânticas), inclusive um cenário 12/12 + 11/11 adicionais e um cenário de categoria incorreta que reprova o resultado adicional sem invalidar artificialmente os 12 critérios. SQLite descartável real, Qwen/Tavily simulados. A aprovação de campo permanece pendente; executar no PC com Qwen3.5-4B/Tavily reais, sem alterar a base pessoal.

### v7-context-18 — isolamento da classificação em lote (21/12/2026)

**Checkpoint real v17 preservado:** commit `c4fc892`, relatório 133406. 12/12 critérios originais, descrição persistida e recuperada; 9/11 verificações inéditas. Os quatro valores foram aprendidos, revalidação da capital correta, continuidade e os quatro fatos recuperados offline sem novas buscas. A classificação de Frankenstein (romance/autoria) em Ciências/Química invalidou o aprendizado e a recuperação no avaliador, embora o evento 12 tenha sido reutilizado. O tungstênio (símbolo químico) estava corretamente classificado. O trace comprova uma chamada de classificação conjunta com ambos os fatos e a mesma categoria escolhida; não comprova o raciocínio interno do modelo. O risco concreto é o compartilhamento do contexto de classificação entre slots, e não uma falha de pesquisa ou persistência.

**Correção generalista e localizada:** manter interpretação, extração e verificação em lote; enviar ao Qwen uma classificação por fato já verificado, com seu subject, scope, property, value e exclusivamente as próprias fontes aceitas. O esquema vincula a resposta ao slot original e o Python rejeita IDs de outro slot. Processar a primeira tentativa de cada fato antes de repetir somente os não classificados, respeitando o limite de 12 chamadas ao modelo existente. Preservar reutilização de classificação conhecida e controles de evidência e taxonomia. Em um lote de dois fatos novos são necessárias duas inferências de classificação em vez de uma, sem pesquisa adicional nem alteração dos 4096 tokens, banco ou regras temáticas. Não modificar registros existentes automaticamente.

**Avaliação:** 1.297 regressões aprovadas (175 semânticas). Os 11 critérios adicionais e seus requisitos de categoria permanecem idênticos. O diagnóstico de recuperação compara o evento persistido mesmo quando a categoria anterior foi incorreta, evitando atribuir uma segunda falha falsa à recuperação. A simulação reproduz a contaminação de categoria da v17 quando os dois fatos são classificados juntos e verifica que chamadas isoladas preservam 12/12 e 11/11. Outro teste rejeita slot alheio e confirma que só a classificação faltante é repetida, sem nova pesquisa. O cenário negativo de classificação errada continua reprovado. Aprovação com Qwen/Tavily reais ainda pendente.

### v7-context-19 — classificação por entidade, contexto e propriedade (21/12/2026)

**Checkpoint real v18 preservado:** commit `7db35f6`, relatório 134810. 12/12 critérios nominais, descrição persistida/recuperada, 9/11 verificações adicionais. Duas chamadas isoladas eliminaram o cruzamento com Química, mas Frankenstein (subject, scope romance, property autor, value Mary Shelley) foi classificado em Filmes e séries; evento 12 salvo e recuperado sem pesquisa. O novo relatório também revelou Austrália em Cidades, em vez de Países. O validador original conferia o valor, não as categorias desses fatos. Os trechos efetivamente aceitos S1.2/S2.1 identificavam o romance; a classificação ainda recebia o texto mais amplo das fontes, com outras informações. A decisão errada confirma insuficiência do contrato semântico anterior; o raciocínio interno do modelo não está disponível.

**Correção:** manter classificação individual e taxonomia existente. Python entrega o trecho literal já aceito pela verificação quando este contém entidade e escopo; se faltar contexto, usa o texto da própria fonte aprovada, nunca de fonte rejeitada. Qwen identifica primeiro o tipo concreto de subject, distinguido por scope e property, e só depois escolhe a pasta; value não é o objeto a classificar. O catálogo apresenta os rótulos humanos e IDs existentes, com instruções gerais sobre entidades, relações e adaptações, sem regras para nomes específicos. O formato estruturado exige fonte aceita, tipo não vazio e caminho autorizado; quando o tipo declarado corresponde explicitamente a um único rótulo da taxonomia (inclusive plural simples), rejeitar um caminho contraditório. Isso não é um segundo julgamento semântico independente: descrições ambíguas permanecem responsabilidade do modelo. Registrar tipo/fonte/caminho no trace de classificação. Sem chamadas de pesquisa extras, sem inferência extra no caminho bem-sucedido; apenas a repetição já limitada se a saída for inválida. Não alterar a SINAPSE existente nem reclassificar automaticamente o acervo anterior.

**Validação:** 1.299 regressões aprovadas (177 semânticas) com serviços simulados. Manter 12 critérios e 11 verificações originais; acrescentar `baseline_classification_checks` independente, exigindo os caminhos esperados por entidade no aprendizado, revalidação e recuperação e suas categorias no diário SQLite, inclusive a descrição e a personagem. A aprovação geral exige também esse bloco. Uma falha de categoria não é ocultada por valor correto nem impede coletar a bateria inédita quando os 12 critérios históricos passam. O relatório descartável conserva trechos públicos de classificação para diagnóstico, sem ampliar logs de produção. Testes incluem descarte de contexto adjacente não comprovado, fallback quando o trecho não identifica a entidade/escopo, rejeição de tipo vazio/categoria contraditória/fonte não aprovada, e detecção de categoria errada mesmo com 12/12. Confirmar no PC com Qwen/Tavily reais antes dos novos testes orgânicos.


**Aprovação de campo — v7-context-19 (21/12/2026):** checkpoint de código `b3b245a` preservado. Relatório `report(20261221-135922).json` executado no PC com Qwen3.5-4B-Q4_K_M e Tavily reais: resultado `APROVADO`, 12/12 critérios históricos, 11/11 verificações adicionais e 5/5 entidades da conferência de classificação original. Descrição geral, entidade e atributo persistidos; descrição recuperada pelo mesmo evento 6 após reinício, com uma inferência, nenhuma pesquisa/gravação nova. Frankenstein (obra literária/autoria) em Educação/Literatura (evento 12) e Austrália (país/capital) em Geografia/Países, corrigindo as falhas da v18. Nova Zelândia, tungstênio e Guernica também corretamente classificados. Todos os quatro fatos inéditos foram aprendidos e reutilizados em novas conversas locais após reinício, com os eventos e provas inalterados, zero acesso à rede e zero gravações. A bateria inédita utilizou cinco requisições Tavily e 25 inferências; 14 requisições Tavily no relatório integral, sem aumento perante a v18. Contestação falsa revalidada, continuidade contextual e resposta social aprovadas. Não houve regressões nos critérios avaliados.

**Próxima etapa:** o usuário realizará novos testes orgânicos diretamente na AlexIA, com assuntos inéditos, correções espontâneas, continuidade contextual e recuperação em chats distintos. A aprovação de campo comprova a amostra avaliada, não a meta universal de 98% nem os 100 testes manuais planejados. Manter a v19 como referência de estabilidade durante os testes; nenhuma alteração de produção nesta consolidação documental.

### v7-context-20 — continuidade orgânica, precisão e apresentação (21/12/2026)

**Referência preservada:** v19 `b3b245a` (12/12 + 11/11 + 5/5 com Qwen/Tavily reais). O teste orgânico posterior mostrou descrição curta e fontes duplicadas de Hollow Knight; perda de contexto na data de lançamento; "Acredito" tratado como entidade em uma contestação; autoria de Dom Casmurro inconclusiva em lote (símbolo da prata correto); cidade Kyoto confundida com protocolo homônimo, embora o país tenha sido respondido corretamente. Saudação e agradecimento adequados. A transcrição comprova falhas nas respostas, mas não contém os traces da pesquisa nem confirma quais novos fatos foram persistidos.

**Causas identificadas no código:** perguntas factuais elípticas sem pronome não entravam no fluxo contextual; o reconhecimento de fragmentos podia substituir uma nova propriedade pela anterior; expressões de opinião e contrações da voz passiva dificultavam vincular a alegação ao assunto; o tipo literal indicado pelo usuário não acompanhava a busca/verificação; a apresentação reproduzia rótulos internos e URLs, enquanto os cartões globais de duas fontes podiam ocultar a evidência do segundo fato. A causa específica da não confirmação da autoria de Dom Casmurro continua indeterminada sem trace.

**Mudanças:** vincular perguntas elípticas e referências nominais inequívocas ao alvo recente; preservar propriedade solicitada e rejeitar correspondência com descrição genérica para nova propriedade/contestação contextual; separar prefixo de crença, sujeito e alegação; manter tipo literal como pista não probatória para busca e verificação (sem criar categoria/identidade nova); recusar descrição reduzida a título de outro assunto; reforçar termos bilíngues de relações e busca alternativa já limitada, sem usar o valor sugerido como consulta. Exibir valores comprovados em frases concisas, sem URLs repetidas no corpo; usar títulos seguros e até duas fontes aceitas por fato (até quatro cartões em lote), preservando todas as provas no SQLite/trace. Nenhuma regra por entidade, alteração de banco, relaxamento de validação, mudança de modelo/contexto ou nova inferência para apresentação. O enquadramento de elipses é deliberadamente conservador; não resolve toda ambiguidade possível.

**Validação:** 1.303 testes Python aprovados (181 semânticos) e 63 testes JavaScript aprovados; novos cenários com entidades fictícias, troca de atributo, contestação, desambiguação por tipo, consulta alternativa sem alegação e apresentação de fontes em lote. Manter todos os critérios de v19. Executar o validador real e repetir as conversas orgânicas em chats novos; conferir eventos SQLite para comprovar aprendizado e recuperação. Fatos anteriores incorretos não são apagados automaticamente; devem ser revalidados de acordo com a política existente. Não atribuir aprovação real à v20 antes do relatório do PC.

### v7-context-21 — reparar regressões de campo da v20 (21/12/2026)

**Resultado real da v20** (`5d0afe6`, relatório 142608): REPROVADO, 10/12, 3/5 verificações de classificação longitudinal e bateria inédita bloqueada. Referência v19 `b3b245a`: 12/12, 11/11, 5/5. O lote, contestação, fonte oficial, persistência, recuperação básica, entidade contextual e identificação do atributo passaram. As categorias dos eventos novos 6–8 estavam corretas; as duas verificações longitudinais falharam por identidade/recuperação e atributo não salvo, não por categorização trocada.

**Causas comprovadas:** na v19 o título apresentado com nome alternativo entre parênteses era um sujeito único, escopo vazio; na v20 o plano separou os dois nomes em sujeito/escopo, acionando indevidamente a extração de atributo com escopo. O evento 6 foi encontrado no reinício, mas o seletor não o usou e o pedido "Fale sobre..." aceitou saída de conversa livre com alegações falsas. O atributo contextual recebeu, na primeira busca, um texto editorial e uma notícia comercial sem cobertura suficiente; a alternativa trouxe trecho relevante de segundo publicador, mas a proposta continuou específica demais (motivação e dor emocional), suportada por apenas um. Rejeição correta; não houve evento do atributo. A variação de fontes e saída do modelo não permite atribuir toda a mudança exclusivamente ao prompt.

**Correção generalista:** conservar prompts v19 no caminho ordinário, adicionar as instruções novas somente aos respectivos casos. Para introdução com título alternativo explicitamente escrito pelo usuário, usar o teste conservador de aliases já existente (vocabulário compartilhado, mesma numeração, título literal); consolidar sujeito completo e escopo vazio apenas se ambos os campos são nomes da mesma entidade, sem mesclar versões/qualificadores distintos. Reaproveitar escopo literal em continuação. Tratar introduções explícitas como pedidos factuais, sem aceitar resposta livre; leitura direta apenas se descrição validada corresponde univocamente ao título completo e contém o tipo pedido, mantendo validade e contestação. Outros casos passam pela seleção semântica normal. A alternativa já existente, se traz prova nova mas mantém proposta sem corroboração, pode acionar uma redução focalizada do valor a uma única característica comum, seguida de revisão integral; não reaproveitar afirmação rejeitada, não repetir busca nem aceitar fonte insuficiente. No máximo duas inferências adicionais de foco/revisão, dentro do orçamento e apenas após nova evidência e falha, sem modificar parâmetros de hardware, limites de contexto ou critérios de confiança. Preservar a apresentação da v20, cartões e títulos das fontes; descrição de entidades com escopo em formato natural.

**Validação controlada:** 1.307 testes Python, incluindo 185 semânticos; caso de título separado reproduzido com entidade sintética, recuperação sem inferência quando título e tipo são inequívocos, proteção contra fusão de versões e escopos diferentes, bloqueio de resposta livre a pedido factual, alternativa com característica comum e caso negativo sem segunda confirmação. O teste do validador que simulava falha de recuperação foi mantido como teste negativo de ausência de shortlist, uma vez que um título/identidade exatos podem agora ser recuperados independentemente de erro do seletor. Critérios de campo inalterados; permitir recuperação com até uma inferência no teste unitário, nunca exigir inferência desnecessária. Não migrar/deletar fatos antigos automaticamente. Aprovação com Qwen/Tavily reais e reteste orgânico ainda pendentes; não garantir que todos os fatos disponham de evidência suficiente.

### v7-context-22 — proteger agradecimentos e identidade de escopo (21/12/2026)

**Referência preservada:** v21 `72c21f6` (relatório real 144002): 12/12 critérios históricos, 5/5 verificações de classificação, descrição geral e atributo aprendidos; descrição recuperada pelo evento 6, zero pesquisas e zero inferências. Bateria inédita 8/11: os quatro fatos foram aprendidos/classificados. Em "Obrigado pela ajuda!", o modelo emitiu plano factual para Nova Zelândia, pesquisou e criou evento 12, substituindo o evento 11. A continuidade e a recuperação offline leram corretamente o evento 12, mas falharam na invariância do evento esperado. Logo, a origem das três reprovações foi uma operação indevida durante o agradecimento. Também houve escopo literal indevido "A" na afirmação sobre a capital, originado do artigo inicial; a classificação do país estava correta. O relatório não permite inferir o raciocínio interno do modelo. Respostas sem URLs duplicadas, apresentação preservada.

**Correção restrita:** reconhecimento de agradecimento isolado com complemento social, por correspondência da mensagem inteira, preservando perguntas/contestações/pesquisas anexas. Encaminhar agradecimento inequívoco diretamente à resposta conversacional (uma geração sem contexto factual; se o modelo emitir plano factual ou formato inválido, resposta social segura), sem consulta, classificação, pesquisa, escrita de conhecimento nem alteração da âncora contextual. Antes de utilizar o escopo, distinguir artigo gramatical isolado de identificador literal (por exemplo, grupo A, rótulo entre aspas ou parênteses). Somente texto do usuário, atual ou turno recente sobre a entidade, pode sustentar o identificador; não usar texto gerado pelo modelo como evidência. Limpar artigo indevido antes de pesquisa/persistência, inclusive em âncoras herdadas; não selecionar registro com escopo de artigo sem qualificativo explícito. Preservar registros antigos e identificadores válidos, sem migração automática, sem regra por assunto, sem novas chamadas ou mudança dos prompts factuais. Taxonomia, fontes, limites, apresentação e hardware da v21 intactos.

**Regressão controlada:** reproduzir o plano real com escopo A e ação facts em agradecimento na bateria integral: 12/12, 11/11, 5/5; evento da contestação mantido na continuidade e no reinício; cinco requisições da bateria inédita. Testes adicionais garantem que agradecimento acompanhado de pergunta continua factual e que um identificador explícito não é apagado; registro antigo mal qualificado permanece no SQLite mas não é recuperado como identidade sem escopo. Validador inclui verificação explícita de escopo vazio para o país da amostra, sem alterar a quantidade de critérios nem introduzir regra de produção. 1.310 testes Python (188 semânticos) aprovados com serviços simulados. Validação real da v22 pendente.

### v23 — consistência híbrido/local e regressões orgânicas da v22 (21/12/2026)

Base preservada: commit remoto `fd1c3df68864eedf9f3e6e72631840431c7cf1f9` (v22); nenhuma migração ou alteração no banco do usuário. Logs orgânicos: 2203 (lançamento, independence), 2207 (lote, recuperação futura parcial), 2209 (descrição, conflict_or_copy), 2211 (país, independence), 2215/2217 (eventos 7/8), 2219 (chat, sem evento nem pesquisa). Edimburgo em modo local foi geração livre, não aprendizado. Os metadados detalhados dos chats não vieram no extrato; portanto, não se atribui uma rejeição específica ao Tavily sem evidência.

- Pedidos explícitos de descrição sem artigo não podem terminar em conversa factual livre; o plano é reparado ou informa que falta confirmação, em ambos os modos.
- Pedidos coordenados com ponto/interrogação ou entidade em minúsculas exigem cobertura integral. Uma resposta local não pode ocultar outro pedido; correspondência de visão geral não substitui atributo específico.
- Reaproveitamento limitado a provas vigentes de mesma entidade/escopo, não contestadas, com cobertura e termos da relação. Nova extração e revisão obrigatórias antes de persistir atributo novo, inclusive offline. Se insuficiente, pesquisa alternativa somente no híbrido. Não altera a política de independência, autoridade ou privacidade.
- Penaliza discrepância entre título e URL da Wikipédia no ranking, sem bloquear redirecionamentos válidos. Prioriza relação e título; uma revisão que acusa cópia (sem conflito) pode buscar evidência nova, sem aproveitar as provas rejeitadas. Conflitos continuam bloqueados. Diagnóstico diferencia cópia e conflito.
- Registros antigos potencialmente incorretos (ex.: Kyoto/protocolo) não apagados automaticamente; revalidação específica por evidência permanece necessária. Não há regras por entidade em produção.
- Regressões simuladas acrescentadas e validador real opcional `--contexto --ineditos --regressoes`: preserva 12 critérios, 11 verificações e 5 classificações e acrescenta descrição híbrida, consistência local e recuperação parcial explícita. Validação com Qwen/Tavily reais permanece pendente no PC do usuário.
- Resultado local: 1.315 testes da suíte integral aprovados com dependências do projeto, mais a regressão adicionada posteriormente de cópia/conflito (194 testes semânticos aprovados, incluindo os 188 anteriores). Estes testes usam serviços simulados; não equivalem a aprovação com os serviços reais.

### v24 — regressão de seleção de fontes, confirmação complementar (21/12/2026)

Relatório real v23 (152912): 12/12 principais, 5/5 classificações, 9/11 inéditos; recuperação parcial correta e sem rede no modo local, mas o símbolo do elemento da amostra não foi consolidado. Três verificações novas não executadas devido à dependência da aprovação dos inéditos. Base preservada: commit remoto `e82e78bbe2600e9f7f45e00c06a41c2a5aa84949`.

- Comparação real v19/v21/v22/v23: as mesmas três URLs aparecem no lote. A v23 priorizou título exato de uma fonte institucional e inverteu S1/S2 em relação às versões anteriormente aprovadas. O extrator propôs o valor correto, mas a revisão aceitou somente S2; a tentativa aberta encontrou um único candidato elegível e nenhuma evidência nova. Não é falha de recuperação do banco. Sem os trechos completos da execução, não se afirma que a ordem seja a única causa do julgamento do modelo.
- Restaurar a ordem de relevância do conteúdo da v22 para fatos sem tipo explícito, sem desfazer a penalização de título/URL inconsistente da v23. Preservar o tipo literal para desambiguação. Manter vocabulário relacional bilíngue, sem duplicação de termos conhecidos.
- Quando a revisão positiva de fato não escopado provém de exatamente um editor e a independência é insuficiente, usar uma consulta complementar no catálogo confiável, excluindo esse editor e removendo os trechos idênticos já examinados; preservar a prova anterior fundamentada para formar um novo pacote de revisão. Não pesquisar a resposta alegada; não aceitar fonte única comum, conflito, cópia, evidência irrelevante ou revisão sem suporte. Sem alteração dos limites de 6 pesquisas e 12 inferências, taxonomia, banco, contexto 4096 e funcionamento offline.
- Acrescentar regressões simuladas de ranking, complementação com editor novo e persistência/recuperação offline, e rejeição quando a pesquisa não traz evidência independente nova. As três verificações reais adicionais deixam de depender da aprovação dos 11 inéditos quando a base 12/12 está aprovada. Aprovação integral continua exigindo todos os critérios.
- Validação local: 1.319 testes aprovados, incluindo 197 semânticos. Serviços simulados; aprovação real pendente.
