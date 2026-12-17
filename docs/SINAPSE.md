# SINAPSE na AlexIA

Revisão de 17 de dezembro de 2026 · versão experimental na branch `feature/sinapse`

O objetivo é dar a cada área um procedimento de conferência. A primeira versão cobre **programação, matemática e SQLite**. São 12 notas revisadas e cinco famílias de verificação. Uma pergunta aberta ainda pode produzir uma resposta errada do modelo.

## Como testar com segurança

Na cópia de desenvolvimento, escolha o provedor local e marque **Configurações → SINAPSE · Conhecimento local → Usar**. Salve as preferências. O recurso começa desligado e funciona independentemente do aprendizado com avaliações. A suíte automatizada usa dados temporários.

| Pergunta | O que observar |
| --- | --- |
| Calcule a hipotenusa com catetos 3 e 4 em Python. | Resultado 5, fórmula, chamada a `math.hypot` e duas referências locais. |
| Calcule a hipotenusa com um cateto de 3. | Pede a outra medida. |
| Em Python, o que retorna list(range(6, 0, -2))? | A lista contém 6, 4 e 2. |
| Qual a diferença entre COUNT(*) e COUNT(valor) no SQLite? | Consulta fixa com 7, NULL e 7, contagens 3 e 2. |
| Como calcular a hipotenusa em Python? | Pode enviar duas notas ao Qwen para explicar o método. |
| Como configurar notificações push em JS? | Não associa a pergunta ao método de arrays. |

A API indica `source=sinapse` nas respostas diretas. As referências são endereços da documentação guardados no pacote. Não houve consulta à internet durante a verificação. Desmarcar e salvar interrompe o uso do SINAPSE sem apagar histórico ou preferências.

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
| Matemática | Pitágoras comparado com `math.hypot`, raiz inteira conferida por desigualdade, mediana por posição comparada com `statistics.median`. | Formas reconhecidas com inteiros limitados a nove dígitos, mediana de 2 a 31 valores. Unidades mistas exigem outra análise. |
| Programação | `range` de Python 3 com um a três inteiros, passo zero, sentido e limite exclusivo. Mostra no máximo 24 elementos. Também orienta o cálculo de hipotenusa em Python. | Não executa código arbitrário. A validação estática do projeto continua sendo uma etapa separada. |
| SQLite | Compara `COUNT(*)`, `COUNT(coluna)` e `COUNT(NULL)` em um banco temporário com consulta fixa. | Não executa o SQL fornecido pela pessoa nem consulta suas tabelas. |

A seleção é lexical. Parafrasear uma pergunta pode mudar a cobertura. O tratamento de conflitos identifica registros repetidos e divergência entre verificações programadas. Ainda falta reconciliar afirmações contraditórias em linguagem natural entre fontes diferentes. A resposta livre do Qwen não recebe certificação automática.

## Pontos-chave da revisão geral

| Prioridade | Componente | Evidência e ação recomendada |
| --- | --- | --- |
| 1 | Correção e transparência | Manter o resultado verificado acima da preferência de estilo. Medir a qualidade das respostas abertas do Qwen com e sem evidências em perguntas inéditas. |
| 1 | Privacidade, dados e recuperação | Manter o modo local, autorização específica e separação por conversa. Ensaiar restauração dos dados privados em cópia descartável antes de mudar o esquema. |
| 1 | Inicialização e portabilidade | O BAT chama pip em toda abertura e só verifica se o executável da venv existe. Testar troca de unidade, ambiente inválido e execução offline. Verificar dependências antes de reinstalar. |
| 1 | Pesquisa e fontes | Preservar o tratamento de homônimos, a distinção entre fonte local e pesquisa atual e o aviso quando faltam fontes. Os testes de provedor simulados não comprovam disponibilidade das APIs. |
| 1 | Memória e desempenho | A leitura, a seleção de histórico e a persistência revisitam mensagens anteriores. Medir uma atualização incremental com marca de progresso por conversa e reconstrução em caso de inconsistência. |
| 2 | Busca interna | A busca por Alexandre funcionou na amostra. A consulta em minúsculas por programação não encontrou PROGRAMAÇÃO. Testar índice normalizado, acentos e correspondências parciais antes de alterar a busca. |
| 2 | Aprendizado | Preservar sinais após exclusão, reversão de voto e preferência por assunto. Separar uma possível fila de fatos candidatos das regras já confirmadas. |
| 2 | Modelo, RAM e VRAM | Medir os processos Python e llama-server antes, durante e após respostas e encerramento no Windows. Separar cache do sistema, RAM e VRAM. A referência é 16 GB de RAM, 8 GB de VRAM e 40 GB totais de armazenamento. |
| 2 | Interface e ciclo de vida | Confirmar uma aba ativa, exclusão protegida, ausência de fila de geração, retomada e encerramento. Repetir no Windows depois de integrar uma nova versão. |
| 2 | Executor Python | O laboratório WASI mediu reinícios rápidos após a preparação. A compilação inicial ainda é cara. O executor geral continua fora do chat. |
| 3 | Evolução e manutenção | Manter as alterações isoladas, testes por regressão e commits rastreáveis. Separar a coordenação de mensagens do código de pesquisa e persistência ao evoluir as rotas. |

## Validação reproduzível

Na raiz da cópia de desenvolvimento com as dependências instaladas, use os comandos abaixo no PowerShell.

```powershell
python -m unittest discover -s tests -v
python scripts/benchmark_pipeline.py --iterations 1000
python scripts/benchmark_sinapse.py
node --check frontend/assets/app.js
```

O último benchmark Python grava apenas na pasta temporária criada na unidade de trabalho. O primeiro cenário usa as 12 notas reais e mede a seleção após a análise da pergunta. O segundo compara estratégias com 60 mil registros sintéticos e abre e fecha conexões a cada iteração. A medição não inclui geração do modelo ou rede. A variação de memória residente é uma amostra do processo, sem medir pico ou VRAM.

### Resultados de referência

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

### Segunda rodada de recuperação

Em 22 perguntas adicionais, a versão inicial encontrou 10 das 12 notas esperadas e ficou em silêncio em 9 dos 10 controles. As omissões ocorreram quando a pessoa descreveu operações de lista sem saber o nome dos métodos. Na pergunta inversa sobre catetos, a fórmula de Pitágoras era pertinente, mas a referência a `hypot` apontava na direção errada. O ajuste seguinte reconhece a intenção de juntar elementos ou ordenar por descrição e filtra essa indicação de função no cálculo inverso. Essas entradas agora são casos de regressão. Uma avaliação independente continua necessária.
