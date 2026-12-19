# Arquitetura cognitiva adaptativa da AlexIA

Especificação de referência aprovada conceitualmente em 17/12/2026.
Não confundir o desenho com funcionalidades já implementadas. Avaliações,
treinamento do Qwen e expansão de nichos estão fora desta etapa.

## Etapa de continuidade — implementação 18/12/2026

A rota de mensagens passa a ler os últimos dez registros adjacentes do chat
antes da classificação. A categoria estimada não determina por si só o
antecedente: o Qwen recebe os turnos recentes segundo o orçamento existente.
Consultas literais e memória persistente continuam separadas. Uma edição de
arte com estado verificável pode ser renderizada diretamente ou, em caso de
frase não reconhecida, receber uma proposta semântica limitada na mesma
geração; o aplicativo valida os parâmetros antes de aplicá-los. Não há um
novo modelo, treinamento ou chamada obrigatória adicional. O estado atual
é restrito a desenhos suportados e a janela recente, não uma solução geral
de referências de longo prazo. Evidências, limitações e rota de avaliação:
[CONVERSATIONAL_CONTINUITY.md](CONVERSATIONAL_CONTINUITY.md).

## Fluxo principal (alvo)

```mermaid
flowchart TD
    A["Pergunta"] --> B["Coordenador: intenção, atualidade e restrições"]
    B --> C{"Pesquisa explícita ou atualidade exige fonte nova?"}
    C -->|Sim| N
    C -->|Não| D{"Cache aplicável e válido?"}
    D -->|Resposta| E{"Validação rápida aprovada?"}
    E -->|Sim| Z
    E -->|Não| H
    D -->|Evidências completas| P
    D -->|Parcial ou ausente| H["Consulta seletiva: SINAPSE, memória, ferramentas"]
    H --> I{"Evidências suficientes e atuais?"}
    I -->|Sim| P
    I -->|Não| K{"Pesquisa necessária segundo intenção e evidências?"}
    K -->|Não| P
    K -->|Sim| N{"Rede permitida e disponível?"}
    N -->|Sim| O["Pesquisa online"]
    N -->|Não| W["Registrar limitações"]
    O --> P
    W --> P
    P["Contexto unificado: origem, relevância, tokens"] --> Q{"Resultado completo verificado?"}
    Q -->|Sim| V
    Q -->|Não| R["Qwen: conhecimento paramétrico, interpretação e raciocínio"]
    R --> V["Validação proporcional"]
    V --> X{"Aprovado?"}
    X -->|Sim| Z
    X -->|Não| Y{"Orçamento de correção disponível?"}
    Y -->|Sim| U["Classificar falha e revisar contexto ou obter evidência"]
    U --> P
    Y -->|Não| F["Fallback conservador"]
    F --> Z["Formatador unificado"]
    Z --> END["Resposta final"]
```

O caminho de pesquisa explícita não elimina a recuperação de memória relevante
ou evidências locais: o contexto final agrega ambas quando pertinentes.
Conhecimento paramétrico não é evidência independente; não realizar uma
inferência preliminar universal. Uma resposta candidata pode ser reaproveitada
se aprovada. Informação atual ou incerta pode exigir pesquisa complementar.
Sem rede, não inventar resultados ou referências. Respeitar modo Local,
proibição explícita, autorização e proteção de dados pessoais.

## Governança e memória (alvo)

```mermaid
flowchart TD
    A["Conhecimento candidato"] --> B["Verificar fontes, validade e procedência"]
    B --> C{"Aprovado?"}
    C -->|Não| D["Rejeitar ou manter em investigação"]
    C -->|Sim| E["Classificar nicho, comparar versões e conflitos"]
    E --> F{"Conflito resolvido?"}
    F -->|Não| D
    F -->|Sim| G["Transação: registro e versão"]
    G --> H["Invalidar cache dependente"]
    H --> I["Conhecimento disponível na SINAPSE"]
```

```mermaid
flowchart TD
    A["Interação"] --> B{"Memória relevante e permitida?"}
    B -->|Não| C["Não persistir candidato"]
    B -->|Sim| D["Classificar escopo e procedência"]
    D --> E{"Conflito?"}
    E -->|Não| F["Registrar ou consolidar"]
    E -->|Sim| G["Investigar contexto e atualidade"]
    G --> H{"Resolvido?"}
    H -->|Sim| F
    H -->|Não| I["Preservar divergência, não assumir verdade"]
    F --> J["Atualizar memória e versão de dependências"]
```

Validação obrigatória antes de incorporar conhecimento geral confiável.
Memória pessoal não é verdade universal. Cache de evidências e de respostas
deve respeitar escopo, versões, validade temporal, dependências e contexto.
Resposta pronta válida não exige nova inferência; resultados determinísticos
também podem dispensá-la após validação técnica. Formatação comum para todos.

## Limites e armazenamento (alvo)

- Uma geração inicial e até duas retentativas como orçamento inicial, incluindo
  chamadas preliminares; também limitar tempo, tokens, ferramentas e pesquisa.
  Classificar falhas antes de corrigir: formatação não exige regenerar; falta
  de evidência pede recuperação; erro factual exige revisão; esgotamento pede
  fallback. Validar a resposta corrigida antes da entrega.
- Gravações internas agrupadas e curtas, com operações pendentes recuperáveis.
  Não confundir com fila de geração. Não acumular tudo até o encerramento.
  Garantir visibilidade consistente de versões e invalidação de cache, e
  preservar histórico, privacidade, avaliações existentes e portabilidade.
- Comparar SQLite journal convencional e WAL em SSD/NVMe e mídia USB
  NTFS/exFAT/FAT32. Usar bancos descartáveis para interrupção, reconexão,
  recuperação, integrity_check e foreign_key_check. Medir latência p50/p95,
  volume escrito, bloqueios, RAM e integridade; não presumir que WAL é melhor.
- Medir ganho real de cache e consultas seletivas antes de ampliar a arquitetura.
  Preservar a reserva flexível de 20%, o orçamento de armazenamento de 40 GB,
  a margem de 18 GB e o Qwen3-8B instalado. Não criar outro modelo obrigatório.

## Entregas incrementais

1. Centralizar as decisões existentes do roteamento (pesquisa e consulta SINAPSE)
   em funções puras, testar equivalência e proibição explícita. **Nesta entrega.**
   O fluxo existente, incluindo exclusões atuais da SINAPSE, continua ativo;
   esta etapa não implementa a integração plena. Não alterar avaliações.
2. Medir a linha de base e comparar recuperação de evidências, memória e
   pesquisa com o Qwen real. Corrigir omissões com testes pareados.
3. Implementar contexto unificado e validação proporcional com orçamento global.
4. Avaliar cache e governança; implementar apenas benefícios demonstrados.
5. Comparar persistência, segurança e desempenho em armazenamento portátil.

Critérios de aceitação: zero regressões nas rotas aprovadas, nenhuma pesquisa
proibida, nenhuma promoção de dados sem validação, ausência de geração extra
desnecessária, ganhos mensurados e nenhuma alegação de qualidade do modelo
baseada somente em testes simulados.

## Entrega incremental: orçamento de geração

O orçamento de três tentativas reais de conclusão é compartilhado entre a
rota e o provedor local, incluindo recuperação de resposta vazia/truncada
e revisão estática de Python. Cada chamada HTTP de conclusão é debitada
antes do envio, inclusive quando falha. Uma nova solicitação recebe um
orçamento independente; chamadas diretas ao provedor também são limitadas.
A proteção não altera os tokens por geração nem reintroduz filas de geração.
Quando o orçamento se esgota, a recuperação não inicia nova inferência e
as salvaguardas de resposta incompleta/código inválido continuam ativas.
Testes unitários isolados cobrem escopo, falhas, concorrência e limite.
A validação integrada do HTTP e o limite de tempo global continuam pendentes.

## Entrega incremental: composição complementar de evidências

O montador de prompt permite coexistência de evidência local, memória,
histórico e pesquisa externa quando todos cabem no orçamento existente.
A evidência local permanece opcional: é descartada antes do histórico e
das fontes externas. Mensagens arquivadas protegidas conservam prioridade.
O conjunto mínimo de fontes externas e a pergunta atual continuam protegidos.
Nenhuma ampliação da janela nem chamada adicional ao modelo foi introduzida.

Regressão isolada das funções de montagem e compactação, com contador de
orçamento simulado: 4/6 antes da correção e 6/6 após. Os testes não medem
uso semântico das evidências pelo Qwen. O roteamento atual ainda exclui
consultas SINAPSE em pesquisas; a ativação seletiva do envio conjunto é
uma próxima etapa, não está implementada nesta entrega.

CI: a execução 50181380404 e a nova tentativa falharam sem passos/logs
acessíveis, com 404 BlobNotFound no download. Falhas similares já constam
em docs/CI_RECOVERY.md e precedem esta branch, inclusive na master.
A causa exata desta execução não pôde ser confirmada. A suíte integral
continua pendente; não alterar cobrança ou configurações do GitHub.

## Entrega incremental: consulta complementar após pesquisa explícita

A consulta de evidências SINAPSE passa a ser opcional após uma pesquisa
explícita bem-sucedida, somente em perguntas independentes de natureza
não atual e intenções admitidas. Preserva opt-in, exclusões de respostas
literais, ferramentas, migração documentada e revisão Python. Nenhuma
verificação determinística substitui pesquisa solicitada; conflitos locais,
registros sem correspondência e registros que não cabem são descartados.
A proveniência e revisão das referências são mantidas e o texto distingue
evidência local de evidência web. Continuam fora dessa expansão pesquisas
automáticas, assuntos atuais, continuidade ambígua e falhas de rede.
Não amplia a janela de contexto, não adiciona chamadas de geração nem altera
avaliações. A suite completa e a medição com Qwen real permanecem pendentes.


## Entrega incremental: preservação seletiva de evidências

O montador de contexto tenta manter a primeira referência SINAPSE, na ordem
de relevância da consulta, quando o bloco de duas referências ultrapassa
o orçamento. Reduz apenas registros completos reconhecidos, preservando
cabeçalho, conteúdo, data e URL. Se ainda não couber, descarta o bloco
restante antes de tocar histórico e fontes web. Blocos não reconhecidos
continuam atômicos. Com o limite atual de dois registros, há no máximo uma
contagem de tokens adicional por montagem que necessite da compactação.
Mensagens protegidas, fontes externas obrigatórias e a pergunta atual
mantêm a prioridade anterior.

O diagnóstico da geração distingue envio integral, parcial e omissão,
sem registrar o texto das evidências. O prompt de pesquisa, quando contém
evidência local, explicita que ela não é uma fonte web e não autoriza
atribuir marcadores externos a fatos sustentados apenas por ela.

Validação isolada em Python das funções reais extraídas e contador
simulado: 13/15 antes da mudança no montador; 15/15 após (seis testes
de compactação/diagnóstico e nove do montador, incluindo regressões).
Adicionada regressão integrada com HTTP simulado, ainda não executada.
A CI continua falhando sem diagnóstico acessível; execução integral e
impacto no tokenizer/Qwen real pendentes. Não se declara melhoria
semântica ou ganho de latência sem benchmark.


## Entrega incremental: validação proporcional de citações

A validação de identificadores de pesquisa passa por um módulo específico,
sem inferência adicional. Preserva integralmente blocos delimitados por
crases ou tis, inclusive incompletos, e trechos inline delimitados por
crases. Citações desconhecidas e referências numéricas legadas continuam
sendo removidas do texto comum. Não colapsa espaços ou quebras de linha
globalmente; altera apenas o espaço adjacente ao marcador descartado.
Marcadores dentro de código não contam como referências verificadas.
A validação comprova associação dos identificadores às fontes disponíveis,
não a veracidade de cada afirmação. Não é um parser Markdown completo:
código sem delimitação e formatos ambíguos ainda exigem atenção.

Dez testes isolados do módulo executados em Python 3.13 e aprovados.
Adicionada uma regressão da rota existente; execução integral pendente.
Preservados o contrato dos metadados, tratamento de avisos e respostas
legadas, validação estática Python, avaliações e limites de geração.


## Entrega incremental: classificação de resultados de validação

A política determinística distingue ausência de código, aceitação,
advertência, revisão e retenção de solução inválida. Reutiliza o relatório
da análise estática Python e as regras de intenção já existentes. Somente
soluções reparáveis com orçamento disponível e contexto autorizado solicitam
revisão; a reclassificação após a revisão não abre um novo ciclo. O orçamento
compartilhado de três chamadas continua valendo também para as recuperações
internas do provedor.

Respostas geradas sem código e sem recuperação protegida de mensagens
perdem notas de sucesso estático antigas copiadas do histórico, usando
o removedor de rodapés existente. Se o texto gerado ficar vazio depois
das verificações, a rota marca a mensagem como falha em vez de persistir
uma resposta vazia concluída. Respostas literais e determinísticas não
passam por essa transformação.

Quatro testes unitários novos da política e dez regressões de citações
executados isoladamente e aprovados. Duas regressões da rota adicionadas,
ainda não executadas. A política não é uma validação factual universal;
não altera avaliações, armazenamento, dependências nem configuração do Qwen.


## Entrega incremental: invalidação por conteúdo dos pacotes SINAPSE

A preparação de índices tinha cache apenas por área e caminhos, podendo
continuar usando uma versão revogada enquanto o processo estivesse ativo.
A nova preparação lê o pacote relevante e compara seus bytes à última
versão preparada naquela localização. Não depende de timestamps de FAT
ou do tamanho do arquivo. Mantém no máximo seis entradas e reutiliza a
validação e o índice se o conteúdo permanece igual. Uma revisão diferente,
inclusive rollback A -> B -> A, substitui a preparação anterior e verifica
a revisão do índice. Índices ausentes podem ser reconstruídos. Pacotes
inválidos ou ausentes não autorizam fallback para dados revogados.
A publicação do índice continua atômica no mesmo volume e a consulta
continua verificando os digests das linhas e as datas de validade.

Sete testes isolados aprovados em Python 3.13, com funções reais de
preparação/consulta extraídas do módulo e bancos SQLite temporários.
Nos seis casos comparáveis com a preparação anterior, cinco falhavam
(quatro assertivas e um erro de abertura). A nova regressão de capacidade
também passou. Retirado o reset manual do teste existente de revogação;
a suíte completa ainda precisa ser executada.

Medição exploratória: 1.000 consultas quentes por versão, ordem alternada,
pacote sintético de 3.258 bytes, ambiente Linux de trabalho.
Mediana anterior 0,1371 ms, nova 0,1733 ms; p95 anterior 0,2032 ms,
novo 0,2465 ms. A diferença não representa desempenho em pendrive nem
garantia de escalabilidade. O custo adicional de ler os pacotes e guardar
uma cópia dos bytes deve ser medido em volumes reais conforme cresçam.
A leitura representa um snapshot por consulta; coordenação transacional
de futuras escritas e invalidadores continua pendente. Não foi criado
cache de respostas, nova dependência ou banco permanente.

Auditoria adicional: pesquisa web já possui cache de 128 entradas por
900 segundos, favicon possui cache limitado próprio e a memória usa
índices incrementais. A política de chaves e validade da pesquisa
precisa de revisão antes de introduzir um cache global.


## Entrega incremental: isolamento e validade do cache de pesquisa

Reaproveita o cache volátil de evidências externas (128 entradas, 900 segundos
para consultas elegíveis), separando as chaves pelo provedor, texto com caixa
preservada, tópico, modalidade de identificação de canal e modelo Google,
conforme aplicável. Consultas classificadas como currency/current_information
e consultas explicitamente autorizadas não leem nem gravam cache.
Resultados vazios não são armazenados. Expiração não é renovada por leitura;
inserções removem entradas expiradas e não expulsam uma entrada diferente
ao substituir a mesma chave. Cópias independentes protegem dados aninhados
contra alterações posteriores dos consumidores. Não há cache de resposta
completa, persistência, nova dependência ou chamada adicional ao Qwen.

Sete testes unitários do cache executados em Python 3.13.5 e aprovados.
Quatro regressões dos provedores com transporte simulado adicionadas;
execução integrada ainda pendente. A validade é uma política de reuso,
não uma confirmação factual nem classificação temporal universal.
Repetição de consultas atuais pode consumir mais cota de pesquisa;
não modifica configuração, credenciais, cobrança ou escolha de provedor.
O limite é por entradas, não um teto medido de bytes; custo de cópias e
memória deve ser avaliado nos benchmarks. Privacidade permanece sujeita
ao detector existente, sem garantia de reconhecimento de todos os dados
pessoais. A interface de teste _CACHE.clear() permanece disponível.


## Entrega incremental: avaliar reutilização antes de criar cache de respostas

A SINAPSE já possui caminho determinístico sem chamadas ao Qwen. Reaproveitar
uma resposta direta não economizaria gerações, apenas poderia reduzir o tempo
local de consulta. Não habilitar cache de respostas completas nesta entrega:
uma resposta gerada também depende de contexto, preferências, orientações de
avaliações, modelo, configurações, evidências, permissões e atualidade.
Essas dependências precisam de validação antes de qualquer reuso.

O benchmark existente recebe a opção `--direct-reuse-only`. Compara 1.000
pares de consultas fixas (quatro casos determinísticos e dois controles
sem resposta direta), alternando a ordem dos métodos. A reutilização
experimental compara bytes dos seis pacotes e data, inclui o custo dessa
leitura, não guarda controles sem resultado verificado e invalida entradas
se a revisão mudar. A igualdade integral entre as respostas e o fragmento
esperado são obrigatórios. Mede mediana, p95, acertos e faltas. Utiliza
índices descartáveis, não usa histórico real nem chama serviços externos.
As perguntas e a chave experimental são fixas; não constituem política
segura de cache para conversas. O ensaio depende de pacotes vigentes.
Não mede qualidade semântica nem latência do Qwen.

Seis testes da lógica do benchmark foram executados isoladamente em
Python 3.13.5 com consultas e revisões simuladas; todos aprovados.
A execução do benchmark com a SINAPSE completa e os pacotes reais ainda
está pendente, assim como a suíte integrada. Não há resultado de ganho
de desempenho a declarar.

A linha de diagnóstico já existente do pipeline passa a incluir
`qwen_attempts`, obtido do orçamento compartilhado de chamadas HTTP
de conclusão. Falhas controladas do modelo também registram a contagem
e pedidos explícitos de execução Python registram zero. O campo não
inclui texto, hashes de perguntas, dados pessoais ou uma nova escrita
em banco. A contagem não inclui tokenização, pesquisa externa ou
carregamento do modelo. A mudança na rota aguarda validação integrada.


## Entrega incremental: porta de entrada dos conhecimentos curados

A validação estrutural dos pacotes SINAPSE passa a residir em
`backend/memory/knowledge_governance.py`. O snapshot inteiro é validado
antes de retornar registros aprovados. Chaves JSON repetidas, campos
desconhecidos, versões e datas inválidas, identificadores duplicados
inclusive entre estados diferentes, estados desconhecidos e termos
duplicados são rejeitados. Os estados reconhecidos são approved, pending,
rejected e revoked. Somente approved fornece evidências; os demais são
excluídos do índice, sem promoção automática. As fontes aprovadas
continuam limitadas a HTTPS e aos domínios já permitidos. A revisão do
índice derivado passa a sinapse-v3, forçando a revalidação da preparação
sem migrar bancos pessoais. As regras de conflito entre valores canônicos
na recuperação permanecem existentes, inclusive entre áreas.

Oito testes unitários do módulo executados em ambiente Python isolado
e aprovados. A triagem estática dos seis pacotes atuais encontrou
40 registros compatíveis com os campos, identificadores, domínios e
restrições de termos revisados; os arquivos de conhecimento não foram
alterados. Testes integrados de reconstrução ainda pendentes.
A estrutura válida e uma URL permitida não comprovam a verdade de uma
afirmação. A curadoria, a investigação de divergências e a procedência
continuam necessárias. Não há ingestão automática de conteúdo web nesta
entrega.

## Critérios de aceitação atuais e protocolo histórico

Em 18/12/2026, o responsável cancelou a meta fixa de 10.000 casos
automatizados. A prioridade são os 100 testes manuais reais, apoiados
por regressões automatizadas pertinentes, sem uma meta artificial de
volume. O [protocolo anterior](COGNITIVE_ACCEPTANCE.md) e seus resultados
continuam disponíveis para reprodução opcional; não são uma etapa
obrigatória da rodada atual. Casos não executados, indisponíveis ou
interrompidos não contam como aprovados. As referências aos 10.000 casos
nas entregas abaixo são históricas e não restabelecem a exigência.


## Entrega incremental: precedência de decisões e memória contextual

O módulo `memory_policy.py` define a mesma regra de precedência para a
projeção do contexto e a persistência de registros por conversa. Uma
sugestão pendente repetida pela AlexIA não substitui uma decisão cuja
evidência é uma mensagem do usuário. Mensagens antigas também não
substituem fontes com identificadores mais recentes. Decisões explícitas
novas do usuário continuam possíveis; uma mensagem atual na projeção
pode atualizar a memória antes de possuir um identificador de origem.
O registro de observações não aplicadas permanece na tabela existente
de eventos (`observed_not_applied`); a procedência da decisão atual
não é alterada. Gravações com origem em outra conversa são recusadas.
A instrução de contexto distingue sugestões aprovadas explicitamente
pelo usuário das sugestões pendentes.

Seis testes unitários da política executados em Python 3.13.5 e aprovados.
Três regressões da integração com SQLite e contexto acrescentadas;
execução integral ainda pendente. Não exige migração nem cria tabela,
cache ou inferência. Não altera preferências globais ou avaliações.
Não constitui resolução semântica universal de conflitos: a decisão
ainda depende da extração conservadora existente, e divergências em
texto livre não são automaticamente consolidadas. A auditoria de
conflitos de conhecimentos entre áreas SINAPSE e o protocolo de
persistência portátil permanecem etapas posteriores.


## Entrega incremental: auditoria global de afirmações SINAPSE

A seleção em tempo de resposta só compara referências recuperadas das
áreas escolhidas. Para detectar divergências fora dessa seleção sem
aumentar a latência do atendimento, acrescenta-se uma auditoria global
offline dos pacotes configurados. Compara identificadores canônicos
iguais, valores e intervalos de validade [revisão, expiração). Valores
iguais em áreas diferentes são compatíveis; versões com intervalos não
sobrepostos não configuram conflito temporal. Agrupa referências
equivalentes e informa as alternativas divergentes, respectivas fontes,
áreas, IDs e período de sobreposição. Registros não aprovados não entram
na comparação. Pacotes inválidos, ausentes e JSONs de áreas ainda não
configuradas impedem aprovação do relatório.

Executar na raiz: `python scripts/audit_sinapse_knowledge.py`.
A opção `--packs` permite verificar uma coleção candidata antes de
qualquer publicação. Retorno 0 se consistente, 1 se houver erro ou
conflito. O processo é somente leitura e não cria índices, não consulta
a internet nem chama o Qwen. A suíte unittest também contém um teste
da coleção distribuída, sem exigir a execução manual desse comando.

Nove testes isolados da auditoria foram executados com arquivos reais
temporários em Python 3.13.5, usando a validação estrutural do projeto;
todos passaram. Uma conferência independente dos seis JSONs no GitHub
identificou 40 registros aprovados, 39 afirmações canônicas e nenhum
par de valores conflitantes em períodos sobrepostos. A propriedade
math.hypotenuse é compartilhada por matemática e programação com valor
euclidean-norm. Nenhum pacote foi modificado. O teste integrado da
coleção distribuída e a execução integral da suíte ainda estão pendentes.
Não constitui confirmação factual do conteúdo ou descoberta de
contradições semânticas entre identificadores diferentes.

A auditoria não altera o caminho de execução das consultas. Mantém
isolamento de áreas indisponíveis e a verificação de conflitos já
existente no atendimento. Não bloqueia automaticamente a aplicação se
alguém editar os pacotes em execução. Uma futura publicação de
conhecimento deve aplicar a auditoria à coleção candidata completa
antes da troca dos arquivos e tratar concorrência, atomicidade e
recuperação; ainda não existe esse publicador automático.


## Entrega incremental: ensaio de persistência e recuperação SQLite

O fluxo de finalização existente agrupa resposta, memória e avanço do
índice de turnos em uma transação. A inicialização recupera mensagens
pendentes como falhas; o ensaio verify_database.py testa cópias e
migrações. Não alterar journal_mode, synchronous ou a persistência de
produção sem comparar a segurança e o desempenho nos volumes de destino.

Novo ensaio independente: `python scripts/benchmark_sqlite_recovery.py
--iterations 1000`. A opção `--directory` seleciona o volume onde serão
criados os bancos sintéticos temporários. Compara DELETE e WAL com
synchronous=FULL, usando uma transação por conjunto de solicitação,
resposta e memória. Um subprocesso termina por os._exit(73) antes ou
depois de confirmar uma transação de 96 solicitações, 96 respostas e
96 registros de memória. Confere integralmente estados e conteúdo
recuperados, integrity_check e foreign_key_check; erro ou modo de
journal diferente do solicitado interrompe o ensaio. Os bancos de teste
são removidos ao final; não abre nem modifica o banco da AlexIA.

Quatro testes automatizados do ensaio passaram em Linux, Python 3.13.5,
SQLite 3.46.1. O benchmark separado de 1.000 transações por modo também
passou em todos os quatro cenários de interrupção (antes/depois de commit
em DELETE/WAL). Resultados exploratórios, uma rodada, ordem DELETE e WAL:

| Modo | Mediana (ms) | p95 (ms) | Bytes abertos no fim da carga | Bytes fechados |
| --- | ---: | ---: | ---: | ---: |
| DELETE | 1,0928 | 1,4573 | 897024 | 897024 |
| WAL | 0,2233 | 0,6907 | 4951568 | 897024 |

A leitura de espaço inclui os arquivos auxiliares presentes no fim da
carga; não mede pico nem amplificação física de escrita. WAL apresentou
menor latência neste ambiente, mas maior espaço ocupado durante a sessão.
Não equivale a validação em Windows, NTFS, FAT32, exFAT, SSD ou pendrive;
encerrar um subprocesso não simula perda de energia ou desconexão física.
O esquema é sintético, não a transação real do backend. Ainda faltam
ensaios com a aplicação completa, ordem alternada/repetições, dispositivos
reais, falhas de E/S e recuperação de publicação de conhecimentos.
Nenhuma configuração de produção foi modificada, e estes testes
intermediários não contam como casos da bateria final de 10.000.


## Entrega incremental: transições de estado na finalização

Os caminhos comum e de execução Python compartilham a inserção da
resposta dentro da transação BEGIN IMMEDIATE já existente. O novo
módulo exige transação ativa, mensagem de origem da conversa indicada,
papel user e estado pending. Se a atualização condicional não afetar
uma linha, nenhuma resposta é inserida e a rota devolve conflito 409
(no caminho comum, conversa ausente continua 404). Falhas só alteram
mensagens ainda pendentes, evitando rebaixar uma resposta confirmada
ou substituir o diagnóstico de uma falha anterior. Retry continua
precisando reativar a mensagem explicitamente, conforme fluxo existente.
O módulo não confirma transações: memória, eventos, índice de turnos
e atualização da conversa permanecem na transação do chamador.

Sete testes executados em Python 3.13.5 com SQLite real em memória,
incluindo falha de inserção por trigger, quatro pontos de rollback
sintético, metadados, duplicidade, estado e origem. Todos aprovados.
Duas regressões de rota adicionadas (a primeira testa falhas após
gravação real de memória e de turnos, recuperação por retry e erro
tardio; a segunda testa mudança de estado durante geração).
A execução destas regressões integradas ainda está pendente. A
proteção da transação não elimina toda falha de transporte ou de
diagnóstico após commit; o cliente ainda pode receber erro embora
a resposta esteja gravada. Não altera avaliações, configuração
SQLite, esquema, política de preferências ou dados originais.
Não conta para a bateria final de 10.000 casos.


## Entrega incremental: recuperação de resposta após falha de comunicação

A interface distingue estado persistido concluído, falho, pendente e
inconclusivo. Após erro no envio ou na nova tentativa, consulta somente
o histórico, em até quatro tentativas com intervalos de 0/250/500/1000 ms
e timeout de 2 s por consulta de recuperação. Trocar de conversa ou
perder a sessão interrompe novas consultas. Quando conhecido, usa o
ID da pergunta; se o POST não retornou um ID, exige uma única pergunta
com conteúdo igual e ID posterior ao maior ID exibido antes do envio.
Confirma estado completed apenas com uma resposta assistant imediatamente
posterior na lista ordenada. Não repete POST, não repõe automaticamente
o texto no campo de envio após uma tentativa ambígua e não declara
falha sem confirmação. Se a pergunta continua pendente ou não pode ser
confirmada, orienta conferir o histórico antes de repetir. Sem tentativa
de POST, preserva a restauração do rascunho.

Oito testes Node.js da lógica isolada executados e aprovados, com
leituras simuladas. A suíte de browser ganhou uma regressão de resposta
HTTP perdida, estado pendente seguido de confirmado e contagem de POSTs
e mensagens exibidas; ainda não executada. O teste Node passa a integrar
a CI já existente. Nenhum novo endpoint, dependência, alteração no banco
ou nas avaliações. Atualização do identificador de cache do script.

Limitações: o caminho sem ID usa uma heurística baseada no histórico
exibido, não um token persistente de idempotência; não garante identidade
inequívoca em presença de alterações externas concorrentes. A recuperação
é limitada, não aguarda indefinidamente o modelo, e a consulta normal
ao reabrir a conversa não possui o timeout específico de recuperação.
O usuário pode precisar reabrir o histórico após uma interrupção longa.
Não é garantia de entrega exatamente uma vez para reenvios manuais.
Não há novas consultas em envios bem-sucedidos. Os testes intermediários
não contam para os 10.000 casos finais.


## Entrega incremental: publicação transacional de coleções curadas (etapa offline)

Cria-se um repositório separado de revisões de conhecimento. Cada versão
contém a coleção completa de pacotes configurados e recebe um identificador
SHA-256 calculado a partir dos hashes dos arquivos. O publicador não
altera pacotes distribuídos nem dados pessoais. Copia uma candidata
para área temporária no mesmo volume, sincroniza os arquivos, valida
estrutura e conflitos e verifica se os bytes mudaram durante a cópia.
Somente uma revisão completa, validada e identificada pode ser publicada.
A troca do indicador active usa os.replace; a revisão anterior permanece
preservada. Repetição da mesma coleção reutiliza sua revisão.

O escritor exige revisão esperada e bloqueio exclusivo entre instâncias
cooperantes. Uma publicação concorrente ou bloqueio deixado por processo
interrompido é recusado. Após falha anterior à troca do indicador,
a revisão anterior continua ativa; após falha posterior à troca,
é obrigatório inspecionar o resultado antes de repetir. Não restaura
automaticamente uma revisão antiga. A reativação é explícita e revalida
o conteúdo escolhido, o que não substitui autorização editorial para
reintroduzir conhecimentos anteriormente revogados. Um indicador ou
revisão ativa corrompidos exigem intervenção de manutenção; não se faz
fallback silencioso nem remove bloqueio automaticamente. A imutabilidade
é uma convenção operacional do publicador, não proteção contra agentes
com acesso de escrita ao sistema de arquivos.

Ferramenta de manutenção separada:
scripts/publish_sinapse_knowledge.py, comandos inspect, publish e activate,
com --store obrigatório e --expected obrigatório nas alterações.
Usar somente armazenamento separado e coleções curadas; manter o
repositório local de revisões fora do versionamento Git. Não existe
ingestão automática da internet nem ativação nas respostas da AlexIA.
A integração do indicador com a leitura dos pacotes, a seleção de uma
única revisão por consulta e a invalidação dos índices dependentes são
a próxima etapa. A ativação no repositório de revisões NÃO modifica a
coleção atualmente utilizada pelo backend.

Treze testes automatizados executados em Linux/Python 3.13.5 com arquivos
reais temporários e os módulos existentes de governança e auditoria.
Todos aprovados. Incluem versão inicial, atualização, reativação explícita,
conflitos, pacotes ausentes/excedentes/inválidos, revisão esperada
desatualizada, idempotência por conteúdo, falhas injetadas antes e
depois da troca de indicador, alterações externas, indicador inválido,
bloqueio e separação da origem/destino. A CLI e a suíte integral ainda
precisam de validação no repositório completo. Não há resultado de
desempenho, resistência a perda de energia ou desconexão física.
Sincronização de diretórios é efetuada em POSIX; não há equivalente
portável na biblioteca padrão para Windows. A garantia de atomicidade
depende do sistema de arquivos e do armazenamento. Não há política
automática de remoção de revisões: retenção, recuperação de bloqueios
órfãos e limites de armazenamento continuam pendentes. Nenhuma
configuração de produção, banco pessoal, avaliação ou pacote original
foi alterado. Não conta para a bateria final de 10.000 casos.


## Entrega incremental: leitura de uma revisão publicada por consulta

O backend reconhece o repositório local data/knowledge, ignorado pelo
Git. Não cria o repositório nem publica conhecimentos ao iniciar.
Se a pasta não existe, mantém os pacotes distribuídos. Se a pasta
existe, mas o indicador ou algum arquivo da coleção é inválido, não
usa os pacotes antigos nem as evidências do cache. A SINAPSE lê uma
única vez o indicador, captura os bytes dos seis pacotes da revisão
indicada e verifica seu identificador por SHA-256. A seleção das áreas
usa somente esses bytes, inclusive se a ativação mudar no meio da
consulta. Consultas iniciadas depois da troca leem a nova revisão.
Não há nova auditoria global por pergunta: a publicação já executou
a auditoria; a leitura confirma o conteúdo identificado. Isso pressupõe
um publicador confiável, não constitui autenticação criptográfica.

Os índices SQLite continuam com os mesmos nomes e são revalidados por
conteúdo. O bloqueio existente cobre preparação e leitura entre threads
cooperantes. Não cria um conjunto de índices para cada revisão nem
mantém cópias de todas as coleções em RAM. Uma falha ao consultar uma
área de uma coleção publicada impede o uso parcial das referências.
No modo original, preserva o isolamento existente entre áreas. Perguntas
sem áreas selecionadas não leem o repositório. Nove identificadores
utilizados por verificações determinísticas possuem contratos explícitos
de área, afirmação e valor: incompatibilidade impede publicação da
resposta verificada pelo especialista ou entrega da referência
complementar. A regra não verifica semanticamente o texto da nota.

Treze testes novos e vinte regressões anteriores (publicação e cache)
executados em ambiente isolado, usando funções reais extraídas do
módulo SINAPSE, publicador e SQLite em arquivos temporários: 33/33
aprovados. Incluem troca de revisão entre duas áreas, rollback,
revogação, adulteração de área não selecionada, ausência de indicador,
falhas e compatibilidade de contratos. Os módulos completos e a nova
regressão da consulta ponta a ponta permanecem sujeitos à CI.
Os benchmarks existentes que usam pacotes distribuídos isolam o
repositório local, assim como os testes de coleção e escala alterados.

Benchmark exploratório isolado, 1.000 consultas por estratégia,
ordem alternada, seis pacotes sintéticos totalizando 13.146 bytes,
40 registros, uma área consultada, índices quentes, Linux/Python
3.13.5: sem repositório mediana 0,1936 ms, p95 0,3615 ms; com coleção
publicada mediana 0,3779 ms, p95 0,6336 ms. Diferença mediana 0,1843 ms.
A leitura integral aumenta o custo conforme os pacotes crescem; não
extrapolar para pendrive nem para coleção de grande escala. Não chama
Qwen nem usa rede. Nenhuma coleção nova foi ativada nesta entrega.

Limites: a ausência da pasta inteira é indistinguível de uma instalação
que nunca teve publicação; remoção integral do repositório pode
reabilitar pacotes distribuídos. Falta uma política persistente de
ativação obrigatória, recuperação e retenção. Não remover revisões
durante consultas em execução. Não foi implementada sincronização
entre leitores de processos distintos, nem comprovação de integridade
em perda de energia. O digest identifica bytes, não protege contra
um agente que possa reescrever os arquivos e o indicador. O usuário
não deve publicar coleções reais antes da validação integrada.
Nenhuma alteração nos dados pessoais, avaliações, modelo ou pacotes
distribuídos. Os testes intermediários não contam para os 10.000 finais.


## Entrega incremental: proteção contra perda do repositório e retenção

Antes de ativar uma coleção publicada, grava e sincroniza o marcador
persistente adjacente ao repositório (data/knowledge.required na
instalação). Se a pasta de revisões desaparecer e o marcador permanecer,
a leitura recusa o retorno aos pacotes distribuídos. Uma ativação inicial
interrompida após a criação do marcador também falha de modo conservador.
Não remove o marcador nem reativa versões antigas automaticamente.
Uma instalação que nunca publicou mantém o comportamento original
sem criar arquivos na consulta. Coleções anteriores à implementação
do marcador recebem a proteção na próxima publicação ou reativação
explícita, inclusive sem troca de revisão. A proteção não detecta
perda simultânea do repositório e do marcador; ambos devem ser
preservados juntos em backups e migrações. Um marcador parcial ou
repositório perdido exige restauração de manutenção, não reenvio
automático. Não é uma garantia contra perda física do volume.

Limites iniciais conservadores: oito revisões e 64 MiB (67.108.864 bytes)
de conteúdo lógico JSON retido. Não se trata de cota física do volume,
nem inclui índices, metadados do sistema de arquivos ou resíduos de
staging de uma interrupção. Uma coleção que exceda o teto não é lida
integralmente; a leitura limita os bytes pelo tamanho observado e
recusa alteração de tamanho durante a leitura. A capacidade é verificada
antes da cópia, e uma revisão já existente não ocupa outro slot.
O limite bloqueia novas publicações, sem apagar revisões existentes
ou alterar o indicador ativo. A seleção de uma revisão existente
continua permitida com as verificações anteriores. A revisão retida
incompleta impede o inventário e novas publicações, sem impedir a
leitura da coleção ativa íntegra. A ferramenta ganha o comando
inventory, somente leitura. Não há poda automática nem política de
arquivo externo ainda; manutenção deve ocorrer offline, com backup,
e sem leitores em andamento. Os limites são parâmetros provisórios
a revisar com medições de escala, RAM e armazenamento portátil,
não um aumento do orçamento global de 40 GB.

Doze novos testes da política de retenção e um novo teste de
consulta com índice quente e repositório removido foram executados
junto com os 33 testes anteriores: 46/46 aprovados no Python 3.13.5,
Linux, com arquivos temporários e SQLite real, incluindo funções
extraídas da SINAPSE. A CLI e a integração completa ainda dependem
da suíte do repositório. Não foi ativada coleção real nem executada
limpeza de dados. Nenhuma alteração em avaliação, modelo, banco
pessoal ou pacotes distribuídos. Testes intermediários não integram
a bateria final de 10.000 casos.
