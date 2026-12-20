# SINAPSE na AlexIA

Revisão de 17 de dezembro de 2026 · versão experimental na branch `feature/alexia-performance-portability`

O objetivo é dar a cada área um procedimento de conferência. Esta versão de desenvolvimento cobre **programação, matemática, SQLite, hardware, Windows e física**. São 40 registros nos seis pacotes, com seis índices independentes e as mesmas sete famílias de verificação direta. As expansões Windows e física fornecem evidências, não novas respostas determinísticas; a validação integrada permanece pendente. O Qwen continua sendo o único modelo. Uma pergunta aberta ainda pode produzir uma resposta errada do modelo.

## Catálogo controlado — P04 (20/12/2026)

A hierarquia lógica é categoria → subcategoria → assunto → conhecimento.
O catálogo imutável em `backend/memory/knowledge_taxonomy.py` fixa 13
categorias, seus nomes de exibição e identificadores estáveis. A função
`require_location` rejeita qualquer par não autorizado, inclusive categorias
pessoais. O futuro mecanismo de aprendizagem deve utilizá-la antes de gravar;
a validação estrutural não comprova que a classificação ou o fato estejam corretos.

| Categoria | Subcategorias |
| --- | --- |
| Tecnologia | Programação, hardware, software, redes, inteligência artificial, segurança, bancos de dados |
| Ciências | Física, química, biologia, astronomia |
| Matemática | Aritmética, álgebra, geometria, estatística |
| História | Civilizações, acontecimentos, personalidades |
| Geografia | Países, cidades, clima, meio ambiente |
| Saúde | Anatomia, medicina, nutrição, saúde mental |
| Entretenimento | Animes e mangás, jogos eletrônicos, filmes e séries, música, quadrinhos, cultura geek |
| Educação | Idiomas, gramática, literatura, metodologias de ensino |
| Economia e finanças | Investimentos, contabilidade, economia |
| Direito e sociedade | Legislação, política, sociologia, cidadania |
| Artes e cultura | Pintura, fotografia, arquitetura, filosofia, tradições |
| Engenharia | Mecânica, elétrica, eletrônica, construção |
| Cotidiano | Culinária, transporte, manutenção, atividades domésticas |

Os seis pacotes físicos (40 registros) permanecem byte a byte inalterados.
Programação, hardware, Windows e dados mapeiam para Tecnologia
(programação, hardware, software e bancos de dados, respectivamente);
física para Ciências; matemática se divide por registro nas subcategorias
adequadas. Bancos de dados é uma subcategoria de compatibilidade para SQLite.
A construção de índices recusa nomes de pacotes fora da lista existente,
sem criar arquivos. Não adicionar pacotes vazios à publicação existente:
isso invalidaria revisões já publicadas. Novas categorias lógicas ainda
não têm conhecimentos nem roteamento de pesquisa próprios. Não há criação
autônoma de categorias, migração dos dados ou aprendizado automático nesta
intervenção. Assuntos e referências cruzadas serão tratados pelo aprendizado.

Validação local (Python 3.12.16): 6 novos testes de catálogo, 126 testes
direcionados de conhecimento/SINAPSE (incluindo os 6 novos), suíte integral
954/954 após disponibilizar o Pyflakes já declarado pelo projeto; análise
estática dos módulos alterados aprovada. Auditoria dos pacotes: 40 registros
aprovados, 39 afirmações distintas, sem erros ou conflitos estruturados.
Não foi executado Qwen real nem CI; não há medição de qualidade semântica.

## Como testar com segurança

Na cópia de desenvolvimento, escolha o provedor local e marque **Configurações → SINAPSE · Conhecimento local → Usar**. Salve as preferências. O recurso começa desligado e funciona independentemente do aprendizado com avaliações. A suíte automatizada usa dados temporários.

| Pergunta | O que observar |
| --- | --- |
| Calcule a hipotenusa com catetos 3 e 4 em Python. | Resultado 5, fórmula, chamada a `math.hypot` e duas referências locais. |
| Calcule a hipotenusa com um cateto de 3. | Pede a outra medida. |
| Em Python, o que retorna list(range(6, 0, -2))? | A lista contém 6, 4 e 2. |
| Qual a diferença entre COUNT(*) e COUNT(valor) no SQLite? | Consulta fixa com 7, NULL e 7, contagens 3 e 2. |
| Como calcular a hipotenusa em Python? | Pode enviar duas notas ao Qwen para explicar o método. |
| Calcule a média de 2, 3 e 4. | Média 3, com a soma usada no cálculo. |
| Converta 8 GiB para MiB. | 8192 MiB. Uma pergunta com bits em vez de bytes fica fora dessa conversão direta. |
| Em Python, como percorrer duas listas em paralelo? | Recupera a nota de `zip` para orientar a explicação do modelo. |
| Como configurar notificações push em JS? | Não associa a pergunta ao método de arrays. |
| Como calcular a média da coluna em SQLite? | Prioriza a nota sobre `AVG()`, incluindo o tratamento de `NULL`, sem acrescentar a fórmula genérica fora de contexto. |

No topo, **SINAPSE · LOCAL** indica que o recurso está ligado. A identificação **SINAPSE · Referências locais** na resposta indica uma verificação direta com referências. Perguntas abertas podem seguir para o modelo. O log de duração registra a decisão no campo `sinapse`, sem incluir a pergunta nesse campo.

A interface aguarda no mínimo um segundo entre o envio e a apresentação de uma resposta bem-sucedida, inclusive em uma nova tentativa. O tempo de processamento conta nesse intervalo. Falhas, abertura do histórico, medições da API e gravação da resposta continuam sem a pausa visual.

A API indica `source=sinapse` nas respostas diretas. As referências são endereços da documentação guardados no pacote. Não houve consulta à internet durante a verificação. Desmarcar e salvar interrompe o uso do SINAPSE sem apagar histórico ou preferências.

## Teste de qualidade das respostas

Com a AlexIA fechada e o modelo instalado, execute `.\.venv\Scripts\python.exe -X utf8 scripts\validate_answers.py` na raiz. O roteiro compara quatro perguntas em dois modos (contínuo e controlado), com aprendizado desligado e ligado. As duas usam o provedor local e o SINAPSE. O teste usa uma avaliação fictícia para gerar orientações; a revisão de erros só é enviada em mensagens com sinal de correção. A ordem se alterna e o servidor recebe uma mesma semente por par. Não há pesquisa externa nem leitura de conversas ou votos pessoais.

O arquivo `Logs/respostas-*.txt` reúne os 16 textos gerados (oito em cada modo), o tempo por resposta depois de preparar o modelo, a origem e as orientações aplicadas. A primeira pergunta trata do atalho e a segunda muda para o espelho. A terceira pergunta como funciona uma garrafa térmica e a quarta retoma esse assunto com água gelada. Confira a precisão, o português, o encadeamento da explicação e a presença de instruções não solicitadas. A avaliação é qualitativa. O histórico da continuação pode variar entre as conversas e uma única rodada não demonstra causalidade.

### Avaliação independente dos quatro especialistas

Com a AlexIA fechada, execute na raiz:

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts\validate_answers.py --sinapse
```

O ensaio de componente compara 12 casos novos (oito de cobertura e quatro controles negativos), 24 respostas, com a mesma semente por par e ordem alternada. Usa os pacotes atuais e índices temporários, sem histórico pessoal, aprendizado ou pesquisa externa. O relatório `Logs/qualidade-sinapse-*.txt` separa correspondência das notas e modo de resposta da avaliação semântica humana. A referência em respostas diretas pode revelar a condição; a avaliação não é totalmente cega. O texto de evidência preparado não comprova uso pelo modelo. Casos divergentes devem ser investigados, sem alterar os critérios depois de observar o resultado; qualquer caso usado para corrigir código passa à regressão e exige novos casos independentes para medir generalização. Esta é uma amostra exploratória, não uma certificação de acurácia. Referências: [DSPy — avaliação](https://github.com/stanfordnlp/dspy/blob/main/docs/docs/learn/evaluation/overview.md) e [DSPy — conjuntos de dados](https://github.com/stanfordnlp/dspy/blob/main/docs/docs/learn/evaluation/data.md).

## Como os especialistas respondem

O SINAPSE usa os valores da pergunta para explicar o resultado em poucas frases. Por exemplo, ao calcular `list(range(10, 1, -3))`, mostra a lista e explica por que o 1 fica de fora. Para uma comparação entre `COUNT(*)` e `COUNT(preco)`, usa o exemplo de um produto sem preço e explica por que o preço zero entra na contagem. Os exemplos de SQL usam dados fictícios.

Cada verificador prepara a explicação a partir do próprio cálculo, sem outra chamada ao modelo. A AlexIA mantém as referências disponíveis no fim. Nas perguntas abertas, a orientação ao Qwen favorece um tom de conversa e exemplos breves quando forem úteis. Os pedidos de transcrição literal preservam o texto original.

## Decisões de arquitetura

1. **Três funções centrais.** Identidade e diretrizes continuam sob controle da aplicação. A memória privada fica em `data/alexia.sqlite3`. Evitamos copiar as regras em vários arquivos editáveis e criar divergências.
2. **Conhecimento por nicho.** Os pacotes em `backend/memory/conhecimento/` são a origem dos registros. Cada área tem um índice SQLite reconstruível em `data/indexes/sinapse/`. Os caminhos derivam da instalação. Cada índice é publicado por substituição de um arquivo temporário no mesmo volume. Nenhuma gravação simultânea em vários bancos é necessária.
3. **Seleção.** O analisador existente identifica a intenção. A consulta considera até duas áreas e exige correspondência em todos os grupos de termos de uma nota. O primeiro grupo é indexado. Há sinônimos explícitos e normalização de acentos. A seleção desiste se há áreas demais ou empate no corte. O conjunto de termos vem dos pacotes, sem guardar o texto das consultas.
4. **Validade.** Cada pacote tem versão, revisão e vencimento. Só entram notas aprovadas, com URL permitida e identificador único na área. Os resumos SHA-256 conferem se o registro lido coincide com o pacote da sessão. Não autenticam a origem do pacote. O piloto foi revisado em 17/12/2026 e exige nova revisão antes de 17/12/2027. Não renovar datas automaticamente.
5. **Resposta.** Se a pergunta inteira corresponder a uma operação suportada, o especialista responde diretamente. Uma regra de estilo não substitui o cálculo confirmado. Se for uma pergunta aberta, o modelo recebe até duas notas com origem em no máximo 750 caracteres. O ajuste da janela remove esse bloco antes de eliminar histórico. Não é feita uma geração adicional para escolher a área.
6. **Prioridades.** Recuperação literal, solicitações explícitas de pesquisa, dados atuais, evidências da revisão estática de código e respostas internas têm tratamento próprio. Uma nota revisada não dispensa pesquisa atual quando solicitada. O SINAPSE não concede permissões de rede, arquivos ou execução de código.
7. **Aprendizado.** A aplicação já guarda preferências explícitas e orientações comportamentais separadamente. Uma correção de preferência substitui a anterior no mesmo escopo. A preferência específica tem prioridade no limite de texto. O comando explícito precisa começar a mensagem. Excluir a conversa remove o texto do histórico, mas conserva a preferência e os sinais consolidados. Votos e sugestões não se tornam fatos técnicos. Os pesos do Qwen permanecem inalterados.

## Limites dos especialistas

| Área | Conferência implementada | Limite |
| --- | --- | --- |
| Matemática | Pitágoras comparado com `math.hypot`, raiz inteira conferida por desigualdade, mediana por posição e média por fração conferidas com `statistics`. | Formas reconhecidas com inteiros limitados a nove dígitos, média e mediana de 2 a 31 valores. Unidades mistas exigem outra análise. |
| Programação | `range` de Python 3 com um a três inteiros, passo zero, sentido e limite exclusivo. Mostra no máximo 24 elementos. Também orienta o cálculo de hipotenusa em Python. | Não executa código arbitrário. A validação estática do projeto continua sendo uma etapa separada. |
| SQLite | Compara `COUNT(*)`, `COUNT(coluna)` e `COUNT(NULL)` em um banco temporário com consulta fixa. | Não executa o SQL fornecido pela pessoa nem consulta suas tabelas. |
| Hardware | Conversão entre bytes, kB, MB, GB, KiB, MiB e GiB. Orientação sobre memória de vídeo dedicada ou compartilhada. | Entrada inteira. Não usa a nota para inferir a quantidade de memória disponível no PC. |

A seleção diferencia a média aritmética em matemática da agregação `AVG()` do SQLite, que ignora `NULL` e possui regras de conversão de tipos. Preserva as duas notas quando há indícios explícitos de comparação entre os métodos. A regra é limitada às expressões reconhecidas, sem pretensão de classificação semântica universal. Referências: [SQLite, funções de agregação](https://www.sqlite.org/lang_aggfunc.html), [Python, statistics](https://docs.python.org/3/library/statistics.html) e [The Distracting Effect: Understanding Irrelevant Passages in RAG, ACL 2025](https://aclanthology.org/2025.acl-long.892/).

Os verificadores diretos preservam a grafia de `list` e `range` em vez de confirmar a função nativa a partir de identificadores parecidos. Expressões com `!` junto a números ficam fora da gramática matemática direta, pois o símbolo pode representar fatorial. Nesses casos o modelo geral recebe a tarefa sem um resultado determinístico indevidamente certificado. Referência: [Python — análise léxica](https://docs.python.org/3/reference/lexical_analysis.html#identifiers).

O reconhecimento combina palavras e regras locais em português. Por exemplo, “percorrer duas listas em paralelo” aponta para `zip` quando a pergunta é sobre Python. A cobertura ainda depende das formas previstas. Se duas notas selecionáveis atribuírem valores diferentes à mesma propriedade (`claim` e `value`), o SINAPSE informa a divergência antes de escolher uma resposta. Ele não identifica todas as contradições escritas em texto livre.

## Nichos planejados

Windows e informática cotidiana foram implementados na branch feature/sinapse-windows-knowledge e aguardam validação integrada. Física cotidiana foi implementada na branch feature/sinapse-everyday-physics; validação integrada pendente.

| Ordem | Nicho | Pergunta de teste | O que verificar |
| --- | --- | --- | --- |
| 1 | Windows e informática cotidiana (implementado, validação pendente) | Se eu apagar um atalho da área de trabalho, o arquivo original também será apagado? | Distinguir o atalho do próprio arquivo na área de trabalho. Evitar ensinar a apagar o original sem que a pessoa peça isso. |
| 2 | Física do dia a dia (implementado, validação pendente) | Por que o espelho do banheiro embaça quando tomamos um banho quente? | Explicar a condensação do vapor em gotículas na superfície mais fria. Usar um exemplo cotidiano se ajudar a entender. |

Em cada área, testar variações inéditas e casos em que o especialista deve deixar a pergunta com o modelo geral. Aplicar os [critérios de cobertura](#critérios-para-ampliar-a-cobertura) antes de habilitar o novo índice.

## Pontos-chave da revisão geral

| Prioridade | Componente | Evidência e ação recomendada |
| --- | --- | --- |
| 1 | Correção e transparência | Manter o resultado verificado acima da preferência de estilo. Medir a qualidade das respostas abertas do Qwen com e sem evidências em perguntas inéditas. |
| 1 | Privacidade, dados e recuperação | Manter o modo local, autorização específica e separação por conversa. O ensaio de restauração verifica integridade, chaves estrangeiras e contagens antes e depois de migrar uma cópia. |
| 1 | Inicialização e portabilidade | A abertura verifica dependências, reaproveita o ambiente válido e pode reconstruí-lo com pacotes locais. A velocidade em um pendrive depende do dispositivo e do estado da instalação. |
| 1 | Pesquisa e fontes | Preservar o tratamento de homônimos, a distinção entre fonte local e pesquisa atual e o aviso quando faltam fontes. Os testes de provedor simulados não comprovam disponibilidade das APIs. |
| 1 | Memória e desempenho | O índice marca a última resposta persistida por conversa e reaproveita os turnos relevantes. Uma edição ou exclusão histórica invalida o índice, permitindo reconstrução no próximo uso. |
| 2 | Busca interna | A busca aceita variações de acentos e maiúsculas, incluindo `programacao` para `PROGRAMAÇÃO`. A normalização por linha ainda requer medição em acervos maiores. |
| 2 | Aprendizado | Preservar sinais após exclusão, reversão de voto e preferência por assunto. Separar uma possível fila de fatos candidatos das regras já confirmadas. |
| 2 | Modelo, RAM e VRAM | O ensaio local mede os processos Python e llama-server antes, durante e após as respostas e o encerramento do servidor. Separar cache do sistema, RAM e VRAM. A referência é 16 GB de RAM, 8 GB de VRAM e 40 GB totais de armazenamento. |
| 2 | Interface e ciclo de vida | Confirmar uma aba ativa, exclusão protegida, ausência de fila de geração, retomada e encerramento. Repetir no Windows depois de integrar uma nova versão. |
| 2 | Executor Python | A interface usa o console local sob demanda. O laboratório WASI continua separado para testes da API anterior. |
| 3 | Evolução e manutenção | Manter as alterações isoladas, testes por regressão e commits rastreáveis. Separar a coordenação de mensagens do código de pesquisa e persistência ao evoluir as rotas. |

## Operação no Windows

Use o PowerShell na raiz da instalação. Feche a aplicação antes de preparar outro computador, testar a restauração ou executar o ensaio de hardware.

| Ação | Comando e resultado |
| --- | --- |
| Preparar o pendrive | Com internet, use `.\Preparar_Modo_Offline.bat`. Os pacotes da aplicação ficam em `data/cache/wheels`. Use Python e arquitetura compatíveis no destino. O modelo e o runtime precisam estar instalados à parte. |
| Abrir sem baixar dependências | `.\Iniciar_AlexIA.bat --offline` evita o índice de pacotes. Se o ambiente estiver danificado, o iniciador tenta reconstruí-lo com o cache e preserva o anterior. O modo de pesquisa da AlexIA é uma configuração independente. Escolha **Local** para as respostas. |
| Conferir o banco | `.\.venv\Scripts\python.exe scripts\verify_database.py` ensaia a restauração em duas cópias temporárias. Acrescente `--keep` somente para conservar ambas em `data/backups`. Contêm dados privados e exigem espaço na unidade. O original nunca é substituído pelo ensaio. |
| Conferir o console Python | O interpretador já acompanha a pasta `Aplicativo/Pacotes`. Use `python -I backend/tools/browser_python.py --offline` para verificar a cópia. [Detalhes do console](PYTHON_EXECUTOR.md). |
| Medir o Qwen e o SINAPSE | `.\.venv\Scripts\python.exe scripts\benchmark_sinapse_hardware.py` exige o modelo e o runtime locais e as portas livres. Grava em `Logs/sinapse-hardware-*.json`. Não altera as preferências nem abre conversas. |

O ensaio de hardware aquece o modelo e alterna a ordem de cinco perguntas com e sem o SINAPSE, duas vezes, totalizando 20 respostas. A mediana do modelo exclui os pares com resposta direta. O relatório distingue RAM disponível no sistema, memória residente do Python e do servidor e VRAM global da placa. A leitura da GPU pode ficar indisponível. A amostragem pode perder picos e não isola o cache do Windows. O ensaio não atribui toda a VRAM à AlexIA. Confere a saída do servidor que iniciou.

A configuração de referência é Ryzen 5 5500, 16 GB de RAM, RTX 3070 Ti com 8 GB e contexto de 4.096 tokens. A reserva de 20% é uma referência flexível. Ao final do ensaio, a soma dos tamanhos lógicos na pasta, inclusive dados, modelos, ambientes, backups e `.git`, é comparada com 40 GB decimais. A margem de 18 GB livres é verificada na unidade da instalação. A medição ignora links e junções, sinaliza leituras incompletas e exclui o cache nativo externo do laboratório. Ela não remove arquivos nem bloqueia a abertura.

## Validação reproduzível

Na raiz da cópia de desenvolvimento com as dependências instaladas, use os comandos abaixo no PowerShell.

```powershell
python -m unittest discover -s tests -v
python scripts/benchmark_pipeline.py --iterations 1000
python scripts/benchmark_sinapse.py
python scripts/benchmark_incremental.py
node --check frontend/assets/app.js
```

O ensaio do SINAPSE usa 24 notas e depois 60 mil registros sintéticos em pasta temporária. O ensaio da memória usa uma base SQLite em memória e verifica se os dois caminhos produzem o mesmo contexto e histórico selecionado na amostra. São sete repetições medidas por caminho após aquecimento, em ordem alternada. Nenhum desses tempos inclui geração pelo Qwen.

### Resultados desta revisão

No [teste do iniciador no Windows, execução 967](https://github.com/RaimundoAlexandre/AlexIA/actions/runs/49987456591), o tempo do comando `Iniciar_AlexIA.bat --offline` até receber o HTML foi de **2,015 s** sem banco anterior, seguido de **1,247 s** e **1,238 s** em duas reaberturas. O ambiente Python já estava instalado. A sessão ativa encerrou o servidor nas três tentativas e uma abertura extra durante a primeira sessão reutilizou o mesmo processo. Na rodada anterior, com PowerShell na abertura comum, o tempo foi 5,067 s. Há variação entre máquinas virtuais e execuções.

Esse tempo não inclui baixar dependências, renderizar a tela no navegador, carregar o Qwen ou obter sua primeira resposta. A medição no computador de uso com o modelo instalado continua necessária.

No [Windows do GitHub Actions, execução 966](https://github.com/RaimundoAlexandre/AlexIA/actions/runs/49987036709), o conjunto dos quatro índices ocupou **80 KiB**. Consultar uma área levou entre 0,161 e 0,167 ms de mediana em mil repetições por cenário. Duas áreas levaram 0,323 ms de mediana. A consulta inicial de cada área, com a criação do índice, levou de 2,43 a 3,78 ms.

| Histórico sintético | Primeira indexação | Releitura completa por turno | Atualização incremental por turno |
| ---: | ---: | ---: | ---: |
| 24 mensagens | 4,64 ms | 1,79 ms | 0,32 ms |
| 240 mensagens | 20,39 ms | 16,51 ms | 0,33 ms |
| 2.400 mensagens | 227,87 ms | 158,51 ms | 0,40 ms |

No [teste separado de Python isolado no Windows](https://github.com/RaimundoAlexandre/AlexIA/actions/runs/49985365268), o preparo levou cerca de 64 s. Os três processos seguintes executaram o cálculo de teste entre 0,74 e 0,91 s cada. A meta de 5 s foi atendida com o cache pronto. Ainda há custo de preparação em um computador novo.

### Histórico da versão com 12 notas

Medições no Linux de desenvolvimento com Python 3.12.16 e no [Windows do GitHub Actions, execução 961](https://github.com/RaimundoAlexandre/AlexIA/actions/runs/49983268170) com Python 3.11.9. O Windows executou 18 testes do SINAPSE e 5 de integração com rotas. O armazenamento e o processador são diferentes dos da instalação pessoal.

| Medição em mil repetições por cenário | Linux | Windows |
| --- | ---: | ---: |
| Primeira consulta de cada área, incluindo criação do índice, uma amostra por área | 3,93–7,85 ms | 2,68–4,14 ms |
| Uma área, intervalo entre as três medianas | 0,136–0,140 ms | 0,175–0,184 ms |
| Duas áreas, mediana | 0,274 ms | 0,341 ms |
| Duas áreas, percentil 95 | 0,453 ms | 0,460 ms |
| Tema sem correspondência no índice preparado, mediana | 0,007 ms | 0,007 ms |
| Três índices | 60 KiB | 60 KiB |

No cenário sintético do Windows, buscar uma área levou 0,086 ms de mediana com seleção prévia, 0,098 ms com banco único e 0,513 ms abrindo todos os bancos. Para duas áreas, o banco único ganhou com 0,119 ms contra 0,169 ms da abertura seletiva. O piloto mantém os nichos separados pela facilidade de atualizar cada pacote e evita a varredura geral. Uma coleção maior pode justificar um catálogo unificado. O ensaio sintético mede acesso por chave exata, não qualidade de recuperação semântica.

No Linux, 90 pedidos de resposta direta em 30 conversas temporárias passaram pela API com o cliente de teste em processo. A mediana foi 9,60 ms, com persistência, sem Qwen. A verificação de integridade SQLite passou após as exclusões. A bateria de 30 perguntas foi usada para ajustar a seleção e não é uma avaliação independente de acurácia geral.

Na revisão de escala, três etapas juntas (montagem da memória, seleção do histórico e persistência) tiveram medianas de 2,23 ms para 24 mensagens, 20,66 ms para 240 e 183,35 ms para 2.400. Foram sete medições após uma de aquecimento, com histórico sintético repetido em memória. O resultado indica trabalho crescente, não explica sozinho a latência de inferência.

### Critérios para ampliar a cobertura

- Separar perguntas inéditas das usadas no desenvolvimento. Comparar respostas com o SINAPSE ligado e desligado no mesmo modelo e no mesmo computador. Medir recuperação incorreta, omissão de fontes necessárias, acerto factual, recusa indevida, latência e tamanho do contexto.
- Antes de adicionar um nicho, exigir origem revisada, período de validade, condições de aplicação, contraexemplos, entradas ambíguas e um verificador quando existir uma regra objetiva.
- Avaliar [FTS5 e BM25](https://www.sqlite.org/fts5.html) quando a busca por termos começar a perder cobertura. [Embeddings](https://www.sbert.net/examples/sentence_transformer/applications/semantic-search/README.html) dependem de ganho medido em paráfrases em português e cabimento no orçamento de RAM e disco. Nenhum segundo modelo foi instalado.
- O cruzamento atual combina no máximo duas áreas. Uma tabela de relações pode ser útil se os testes exigirem associações que os termos não encontram. Evitar anexar todos os bancos à mesma conexão. O [SQLite documenta limites para bancos anexados](https://www.sqlite.org/limits.html) e [condições para atomicidade entre arquivos](https://www.sqlite.org/lang_attach.html).

### Projetos de referência para a próxima evolução

| Projeto | Ideia aproveitável | Decisão inicial |
| --- | --- | --- |
| [LlamaIndex — Router Retriever](https://developers.llamaindex.ai/python/framework/integrations/retrievers/router_retriever/) | Catálogo de especialistas com descrição, seleção de um ou vários candidatos e condições de recusa. | Avaliar um catálogo próprio, sem incorporar o framework nem uma chamada obrigatória ao modelo. |
| [Haystack — Routers](https://docs.haystack.deepset.ai/docs/routers) | Contratos entre componentes, encaminhamento condicional e testes isolados. | Modularizar somente onde a expansão de nichos demonstrar necessidade. |
| [DSPy, ICLR 2024](https://proceedings.iclr.cc/paper_files/paper/2024/hash/f1cf02ce09757f57c3b93c0db83181e0-Abstract-Conference.html) | Separação de tarefas e avaliação de estratégias com métricas e conjuntos independentes. | Aproveitar metodologia sem adicionar dependências de otimização ao runtime. |
| [LightRAG](https://github.com/HKUDS/LightRAG) | Relações explícitas entre conceitos e recuperação local/global. | Avaliar relações tipadas e revisadas no SQLite antes de grafos automáticos ou modelos adicionais. |
| [PAL, ICML 2023](https://proceedings.mlr.press/v202/gao23f.html) | Separar interpretação e cálculo por ferramenta computacional. | Evoluir verificadores existentes; execução arbitrária permanece condicionada ao isolamento do laboratório. |
| [Toolformer, NeurIPS 2023](https://proceedings.neurips.cc/paper/2023/hash/d842425e4bf79ba039352da0f658a906-Abstract-Conference.html) | Decidir quando chamar ferramentas e quais argumentos usar. | Estudar roteamento e contratos; não pressupor treinamento ou resultados equivalentes. |
| [Mem0 — memória](https://github.com/mem0ai/mem0/blob/main/docs/core-concepts/how-it-works.mdx) | Recuperação seletiva e atualização explícita de lembranças. | Manter separação entre memória privada, feedback e fatos técnicos. O recurso de grafo da plataforma não é requisito local. |
| [RAGFlow — requisitos](https://ragflow.net/docs) | Processamento de documentos, recuperação e proveniência. | Não incorporar a pilha completa: a configuração inicial recomendada de 16 GB de RAM e 50 GB de disco não cabe no orçamento atual junto ao modelo. |
| [SQLite FTS5](https://www.sqlite.org/fts5.html) | Busca textual, classificação BM25 e normalização. | Comparar com a recuperação atual em corpus maior e perguntas inéditas antes de migrar. |

**Controle de escopo (decisão do projeto, 17/12/2026).** As referências acima não constituem novas entregas obrigatórias. A prioridade é concluir e validar os quatro especialistas e, na ordem já planejada, avaliar os nichos Windows/informática cotidiana e física do dia a dia. Catálogo de especialistas, novos contratos, FTS5, relações entre conceitos e ferramentas adicionais só avançam se resolverem uma necessidade comprovada do escopo existente e se a solução atual for insuficiente. Antes de adotar uma mudança, estabelecer uma linha de base, comparar em casos inéditos e controles negativos, demonstrar benefício perceptível em qualidade, confiabilidade, segurança, manutenção ou uso de recursos, verificar regressões e custo total. Preferir a menor alteração suficiente; se o ganho não justificar a complexidade, manter a solução existente. Preservar execução local e portátil, privacidade, gratuidade, o orçamento total de 40 GB e a margem de armazenamento de 18 GB; avaliar no hardware de referência (Ryzen 5 5500, 16 GB RAM e RTX 3070 Ti de 8 GB), sem torná-lo limite permanente. Reserva flexível de 20% permanece como aviso. Não adicionar modelos, serviços, frameworks ou funcionalidades fora do escopo sem justificativa demonstrada e aprovação para mudanças significativas. A otimização geral de desempenho permanece no final da fila, mas nenhuma alteração deve introduzir regressão relevante sem avaliação. Registrar motivos de seleção e abstenção sem armazenar texto privado em índices reutilizáveis. Não confundir recuperação relevante com comprovação da resposta. Medir ganhos de precisão e omissões antes de ampliar a complexidade. Nenhuma dependência externa, serviço ou segundo modelo foi instalado por esta pesquisa. Licenças e compatibilidade devem ser verificadas antes de reutilizar código.

### Segunda rodada de recuperação

Em 22 perguntas adicionais, a versão inicial encontrou 10 das 12 notas esperadas e ficou em silêncio em 9 dos 10 controles. As omissões ocorreram quando a pessoa descreveu operações de lista sem saber o nome dos métodos. Na pergunta inversa sobre catetos, a fórmula de Pitágoras era pertinente, mas a referência a `hypot` apontava na direção errada. O ajuste seguinte reconhece a intenção de juntar elementos ou ordenar por descrição e filtra essa indicação de função no cálculo inverso. Essas entradas agora são casos de regressão. Uma avaliação independente continua necessária.
