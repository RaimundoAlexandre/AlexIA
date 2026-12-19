# Continuidade conversacional — rodada de 18/12/2026

Base remota conferida: `065cc8e4cd235df783c39c43e0408afcc64333ae`,
`feature/cognitive-coordinator`, PR #19 em rascunho. Esta etapa é
uma correção de infraestrutura de compreensão, não uma declaração de
qualidade semântica universal.

## Causas reproduzidas

| Sintoma | Causa observada | Correção |
| --- | --- | --- |
| Pedido de desenho com vírgula cai no modelo | Gramática não consumia pontuação após o destinatário | Consumir pontuação separadora sem alterar mensagem original |
| "E um gatinho agora?" em modo Híbrido pesquisa a web | "Agora" bastava para classificar atualidade | Distinguir marcador elíptico de objeto temporal explícito; preservar pedidos de pesquisa e atualidade |
| Pronome ou mudança sutil perde resposta anterior | Seleção temática antecipada e reclassificação de perguntas isoladas | Janela realmente adjacente, cinco pares no máximo, análise provisória e interpretação pelo modelo |
| Cor do desenho em pedido informal | Sufixo de capacidade quebrava gramática; ausência de caminho semântico para edição | Aceitar confirmação breve delimitada; proposta de parâmetros pelo Qwen com validação e renderização local |
| T006 dispara busca pública | Classificador trata autoria do próprio modelo como fato externo | Resposta local sobre o perfil configurado; se desconhecido, não inventar autoria |

A mudança tem aplicação geral a mensagens adjacentes, inclusive código,
comparações, explicações e tarefas com entidade alternada. O protocolo
de edição é especificamente para o rasterizador existente. O frontend
não foi redesenhado. Consultas explícitas de mensagem, memória estruturada,
limites de contexto, exclusividade da geração, proteção de dados e
arquitetura portátil permanecem. A janela SQL não depende de classe ou
nome de exemplo; o delta histórico usado na persistência não foi reduzido.
A poda por caracteres descarta resposta anterior sem a pergunta respectiva.
A poda por tokens ainda pode remover a âncora de um diálogo longo; não
se promete uma memória semântica ilimitada. O índice temático existente
permanece persistido, mas não seleciona mais a janela recente da rota.

## Evidência e execução

Ambiente isolado Linux, SQLite temporário, dependências disponíveis;
sem GGUF, endpoint llama.cpp local indisponível. Sem acesso à máquina
Windows de referência. Rede e modelo simulados nos testes de rota,
payload HTTP interceptado em teste adicional. Nenhuma cota externa consumida.

Antes: os testes novos de pontuação, atualidade, pronome e janela
reproduziram falhas. Depois: 12 testes novos aprovados (`test_conversation_continuity.py`),
incluindo paráfrase/forma alternativa, isolamento, falha sem retry,
mudança de tema, proteção de parâmetros, origem do modelo, payload final
e limite de caracteres.

Com o mesmo conjunto de módulos materializados, a revisão-base executou
387 testes: 376 aprovados, 10 falhas e 1 erro. A candidata executou
399: 388 aprovados, 10 falhas e 1 erro, com a mesma lista de testes
não aprovados (validação/migração Python, verificação de nomes
indisponível: pyflakes não instalado). A causa completa desses 11
resultados ainda não foi demonstrada; não os classificamos como aprovados.
A suíte contém o corpus padrão de 100 mensagens pelo backend com modelo
simulado. O manifesto de 10.000 e o corpus de carga não foram repetidos,
conforme a nova orientação do criador. Não é checkout completo de todas
as suítes do repositório. Node: 50/50; sintaxe JS e compilação Python OK.
A suíte visual Playwright não iniciou: falta o executável Chromium
instalado pelo Playwright; o wrapper Chromium do sistema também não tem
o binário subjacente. Não equivale a aprovação visual.

Os dois cenários do usuário (animais e telefone/câmera) foram usados
para verificar encaminhamento, histórico e ausência de pesquisa
espúria; a saída semântica nesses casos é simulada. Não houve teste A/B
com modelo real, comparação de precisão nem medição de VRAM/latência no
PC alvo. A hipótese de que o Qwen possa interpretar melhor o histórico
contíguo continua sujeita ao teste prático, inclusive em mudanças sutis,
retorno distante e texto com gralhas. A origem exata da interrupção
observada na máquina do usuário e a cor da saída efetivamente exibida
nessa revisão também não foram verificadas nessa máquina.

## Próxima etapa

Manter o Qwen3-8B Q4_K_M e o contexto 4096. O usuário pode usar
conversas novas para testes práticos: desenho e alterações sucessivas,
alternância de entidade mantendo a tarefa, mudança de objetivo, e uma
retomada após comentário social. Avaliar primeiro se a mensagem atual
foi compreendida e se o assunto mudou de maneira correta. Quando houver
nova falha, comparar a mesma sequência com Qwen direto e payload real
da AlexIA na máquina alvo. Não aumentar modelos, contexto ou dependências
antes de determinar a camada responsável. Manter a PR em rascunho.

## Segunda rodada de regressão: pesquisa indevida e edição de saída

Os testes manuais seguintes revelaram três chamadas externas indevidas:
um relato de tristeza com "hoje", uma troca de entidade após pedido de
emoji e uma edição de formatação com "agora". A análise de atualidade
anterior ainda aceitava marcadores temporais sem identificar a tarefa.
O módulo research_intent.py passa a exigir uma moldura de consulta,
um objeto informativo e um marcador temporal para inferir atualidade.
Comandos explícitos de pesquisa, consultas locais de relógio e negações
de pesquisa mantêm precedência. Não se trata de um classificador
semântico universal: uma solicitação elíptica de informação atual
ainda pode exigir esclarecimento em vez de executar uma busca sem alvo.

A saída imediatamente anterior pode carregar um artefato de exibição
validado (desenho literal ou trecho único colorido). Alterações isoladas
preservam texto, cor e estilo não solicitado; um exemplo ASCII fornecido
em uma conversa de desenho é guardado em cerca tipada. A resposta
semântica opcional ALEXIA_DISPLAY_EDIT propõe exclusivamente mudanças
de apresentação, não conteúdo novo. O renderer usa texto literal e
classes da paleta existente. Nenhuma migração, novo modelo, serviço,
dependência ou chamada obrigatória extra. O estado fica na mensagem
persistida, não em variáveis globais ou preferências permanentes.
Não cobre múltiplos trechos, desenhos arbitrários fora dos limites
validados, retomadas distantes ou todos os pedidos compostos. A retirada
da última cor de um trecho pode deixá-lo sem o marcador de estado.
Para relatos pessoais e confirmações, o prompt orienta naturalidade,
concisão e honestidade emocional; não se substitui o modelo por frases
programadas de empatia.

Verificação local: 405 testes Python, 394 aprovados, 10 falhas e 1 erro;
os mesmos 11 nomes já não aprovados na base de 399 testes, sem nova
falha. Os 18 testes de continuidade passaram (seis novos métodos);
52 testes Node passaram, incluindo cor + negrito e arte literal.
Compilação Python e checagem de sintaxe JS aprovadas. A comparação
abrange apenas os módulos/suítes materializados, com modelo e web
simulados. Não houve teste com GGUF real, validação visual em navegador
ou medição nova de recursos no PC alvo. O diagnóstico dos 11 resultados
preexistentes e a aprovação prática seguem pendentes.

## Terceira rodada de regressão: transições informais e estilo parcial

O teste manual seguinte manteve a sequência de emojis de animais e
criou uma história sem relatar chamadas web indevidas. Ainda houve
esclarecimento desnecessário em pergunta imediatamente referencial,
negação incorreta da possibilidade de pesquisa pela aplicação, perda de
uma história após vários assuntos, e falhas na revisão de código.
Não se declara aprovação da compreensão geral.

O prefixo discursivo "hum, agora" impedia a gramática fechada de
reconhecer o pedido explícito de desenho. Interjeições comuns passam
a ser aceitas sem relaxar as restrições do alvo e dos parâmetros.
Um trecho colorido de uma única palavra pode receber negrito inicial
ou final, preservando a cor e o texto; uma solicitação explícita de
repetir o mesmo nome/palavra pode atravessar uma confirmação positiva
adjacente. Não se atravessam assuntos independentes. Letras combinantes
e múltiplos trechos não são tratados como uma palavra editável por essa
operação. O renderer existente suporta os dois casos sem HTML livre.

O contexto de continuidade orienta resolver referências pelo diálogo
antes de pedir esclarecimento. Ao discutir buscas da própria aplicação,
orienta distinguir modo Local/Híbrido do modelo. Na formatação de cores,
o prompt distingue a mensagem do console Python (atualmente texto
simples): não imprimir marcadores de mensagem nem prometer cores do
console. Não foi implementada renderização colorida no console nessa
rodada. A validação estática Python também não garante o comportamento
ou o alinhamento visual de uma saída; testar funcionalmente é diferente.

408 testes Python disponíveis: 397 aprovados, mesmos 10 resultados
reprovados e 1 erro da base de 405; 21/21 testes de continuidade e
53/53 testes Node (inclui edição parcial). Não houve teste com Qwen
real, navegador ou hardware alvo. As próximas mudanças estruturais
devem investigar recuperação seletiva de artefatos/assuntos distantes,
orçamento real de tokens e revisões de código com evidência do
comportamento esperado, antes de expandir regras de frase. 

## Isolamento de contexto em comparações completas

O teste de integração caso 7 demonstrava a inclusão indevida de decisões
de um projeto anterior no payload da pergunta de física. A causa era
interpretar "mesma" como referência histórica mesmo quando a condição
era compartilhada por dois termos explícitos de uma comparação causal.

A análise agora distingue esse uso restrito, mantendo os outros sinais
referenciais e as perguntas elípticas. A regressão falhou antes da mudança
em três comparações distintas e passou depois, com controles de referência
real. O teste de integração com quatro combinações SINAPSE/feedback passou.
Na validação seletiva, 392 testes passaram (modelo e rede simulados).
T006 e uma paráfrase também retornaram a origem Qwen/Alibaba diretamente,
com configuração Qwen simulada, sem geração ou pesquisa, após T001–T005.

A validação global não está concluída: foi observada interferência de estado
de encerramento entre suítes independentes; os testes de desenho passaram
quando isolados. A validação orgânica com o modelo e o hardware reais fica
para o usuário. Não houve mudança de modelo, dependências ou arquitetura.

## Retomada explícita de artefatos anteriores

A janela recente não alcançava uma obra depois de seis assuntos
independentes. A retomada explícita de uma história, conto, poema ou
crônica pode agora consultar até 200 mensagens da conversa corrente,
anteriores à pergunta, em busca de um pedido de criação e sua resposta
adjacente concluída. Uma única correspondência é entregue pelo canal
protegido de referências do SQLite, fora da sequência recente. Não
há consulta externa, nova dependência ou geração adicional. Se não
houver correspondência segura, houver várias ou o par superar 2400
caracteres, o contexto informa a limitação; não escolhe arbitrariamente.

Não é busca semântica universal, não identifica revisões compostas e
não comprova que a resposta antiga efetivamente contenha uma obra:
o modelo deve conferir o registro. Regressão reproduzida antes da
mudança; depois, 23 testes de continuidade e 11 de recuperação por ID
passaram com modelo simulado, incluindo isolamento de chats e ambiguidade.
A aprovação do comportamento com Qwen real fica para testes orgânicos.

## Prioridade de contexto para tarefas independentes

A compactação eliminava referências locais SINAPSE antes de retirar
turnos antigos, mesmo quando a tarefa atual era independente e a
retirada dos turnos permitiria conservar toda a evidência. Uma regressão
com orçamento simulado reproduziu essa perda.

A rota indica preferência pela evidência local apenas em tarefas
independentes de explicação, programação, aconselhamento técnico ou
raciocínio, sem pesquisa externa. Nesse caso, o ajuste do prompt
remove primeiro os turnos antigos completos quando houver pressão de
contexto. Nas retomadas, pesquisas externas e demais caminhos, a
precedência anterior é mantida. A evidência ainda pode ser compactada
ou omitida se não couber; a pergunta atual e as fontes obrigatórias
continuam protegidas. A janela e as reservas não foram alteradas.

Validação técnica seletiva: 10 testes de integração de contexto,
77 do provedor local, 12 de integração e medição SINAPSE e uma
regressão de propagação pela rota, todos aprovados (100 ao todo).
Tokenização e geração simuladas; nenhuma conclusão sobre desempenho
ou qualidade semântica com Qwen real. A ampliação da janela será
avaliada separadamente após a validação orgânica.

## Preservação da grafia de identificadores Python

O caso T046 (`list(RANGE(4))`) ainda chegava ao modelo sem uma
resposta local verificada: a SINAPSE corretamente se abstinha de
calcular a expressão modificando a grafia. A rota agora reconhece
consultas isoladas sobre o retorno de chamadas simples, com uma
variante de maiúsculas/minúsculas de um nome nativo Python.

A análise preserva a grafia original, examina uma expressão AST
restrita e informa `NameError` **se o identificador não estiver
definido**; não executa nem corrige silenciosamente o código. A
regra é geral para nomes nativos minúsculos. Expressões compostas,
argumentos não literais e menções anteriores do identificador
mantêm o fluxo normal de análise. A SINAPSE mantém seu verificador
de range e seus critérios de abstenção. Não é um interpretador,
e não resolve automaticamente nomes definidos pelo usuário.

Reprodução pela rota pública: as consultas de grafia divergente
antes acionavam o modelo. Depois, retornam a explicação local;
range minúsculo mantém a resposta SINAPSE, e uma definição prévia
preserva o caminho contextual do modelo. 74 testes direcionados
aprovados; geração e rede simuladas. Validação real permanece
reservada aos testes orgânicos do usuário.

## Perguntas autocontidas com introdução, revisão Python e isolamento dos testes

Uma declaração breve de situação seguida de pergunta causal com sujeito
explícito, ou pergunta sobre mecanismo nomeado, não recebia a mesma
seleção de contexto de uma explicação direta. Isso conservava histórico
SQL em uma pergunta de biologia. A classificação agora reconhece essa
estrutura restrita, mantendo a pergunta integral e as proteções existentes
para referências e pedidos compostos. Perguntas elípticas continuam
recebendo contexto anterior. Não é classificação semântica universal.

A revisão Python detecta divisão, divisão inteira e módulo por zero
literal entre constantes numéricas nativas, sem execução. A evidência
identifica o bloco e a linha, distingue recuperação de sintaxe e deixa
explícito que a exceção depende de a expressão ser avaliada. Ela não
contradiz mais esse diagnóstico com uma afirmação de ausência de problemas.
Operandos dinâmicos e formatação de strings não recebem esse diagnóstico.

O teste de encerramento automático da última aba usava o bloqueio global
da aplicação e o deixava encerrando, como esperado em produção, mas
impedia as suítes seguintes de enviar mensagens no mesmo processo.
O teste passa a usar uma instância independente de GenerationGate.
Nenhuma mudança na política de encerramento em produção.

Antes: duas regressões novas falharam; a sequência das suítes de abas
e desenhos produziu 31 erros por encerramento. Depois: 246 testes
direcionados (análise, continuidade, revisão, rotas, abas, desenhos
e integração SINAPSE) e 25 de coordenação, orçamento, contexto e reuso
verificado aprovados. Também 53 testes Node e a sintaxe do frontend
passaram. Ambiente isolado Linux com dependências disponíveis; modelo
e internet simulados nos testes pertinentes. Não foi repetida a bateria
de 1.000/10.000 casos. Expansão da janela, mudança de modelo, treinamento,
benchmark físico e integração master continuam condicionados à etapa
orgânica e à aprovação. O contexto permanece em 4096.

### Fechamento técnico da candidata para ensaio orgânico

Na mesma candidata, sem novas alterações de produção após a revisão acima:
290 testes adicionais de memória, segurança, pesquisa, validação,
provedor e exclusividade passaram. O corpus padrão de 100 mensagens
(3 métodos de teste, modelo simulado) também passou. O teste existente
de navegador foi concluído em Chromium isolado (9 resoluções, CSS/DOM,
cores, recuperação de resposta e categorias de avaliação), reutilizando
o binário de teste disponível; não utilizou navegador ou hardware do
criador. A soma desta rodada é de 564 métodos Python sem falhas e 53
testes Node. Não é uma execução integral de todas as suítes do repositório.

Microbenchmark local de 30 iterações por etapa (240 operações,
zero rede e zero geração neural): análise da pergunta mediana
0,0687 ms/p95 0,1272 ms; revisão Python 0,2996/0,5378 ms;
seleção histórica 0,2056/0,3105 ms. São medições isoladas em Linux,
não demonstram ganho comparativo nem latência/VRAM/RAM no PC alvo.

| Item do cronograma | Estado desta candidata |
| --- | --- |
| 1. Inconsistências de código | Causas reproduzidas nesta rodada corrigidas e verificadas |
| 2. Coerência e precisão | Melhorias implementadas; semântica real ainda não avaliada |
| 3. Compreensão e raciocínio contextual | Melhorias implementadas; semântica real ainda não avaliada |
| 4. Revisão da integração cognitiva | Revisão seletiva e regressões concluídas |
| 5. Verificação técnica | Regressões selecionadas e navegador aprovados |
| 6. Ensaios orgânicos | A realizar pelo criador na candidata |
| 7. Correções decorrentes | Dependem dos resultados do item 6 |
| 8. Expansão de contexto | Adiada conforme orientação; manter 4096 |
| 9. Desempenho | Microbenchmark técnico feito; medições físicas e Qwen pendentes |
| 10. Treinamento do Qwen | Adiado até estabilização; não treinado |
| 11. Alternativas de modelo local | Adiadas; nenhum modelo instalado |
| 12. Consolidação na master | Candidata documentada; merge somente após aprovação |

A conclusão técnica é limitada às causas reproduzidas e aos contratos
exercitados. Não se declara aprovação dos 12 itens, nem validação neural,
de pesquisas reais, desempenho físico ou portabilidade Windows.
O recurso de imagem fotográfica não é comprovado por estes testes.
Manter a PR em rascunho, sem mudança de versão, dependências ou modelo.

## Rodada orgânica: relógio e calendário (18/12/2026)

O novo chat do criador reproduziu data inventada para "que dia é hoje pf"
e pesquisa externa indevida para "e qual é a data de hoje?". A consulta
local já existia, mas as variantes de cortesia informal e a conjunção
inicial não satisfaziam o reconhecimento integral da pergunta.
A análise passa a reconhecer pedidos isolados de dia, data, hora e
cortesia, além de hoje/amanhã/ontem. Consultas de dia são formatadas
por extenso em português; de data, no formato DD/MM/AAAA, conforme
a orientação do criador. A referência "e a data?" pode retomar o
dia de uma sequência imediatamente anterior de consultas de calendário;
não atravessa mudança de assunto. Datas relativas são calculadas no
relógio local no momento da resposta. O reconhecimento é conservador,
não se aplica a fusos de outras localidades, eventos ou pedidos compostos.
Não modifica preferências globais, histórico, aprendizado ou modelo.

Antes: regressão reproduziu consulta indevida à SINAPSE nas duas
modalidades. Depois: 209 testes direcionados passaram, incluindo
as duas perguntas originais, controles de escopo, passagem de ano e
retomada de amanhã. Relógio fixo, Qwen/SINAPSE/rede monitorados para
demonstrar zero chamadas nesse caminho. A validação orgânica no
computador do criador permanece pendente. Próxima pendência: fatos
históricos e exigência de evidências; não corrigida nesta etapa.

## Rodada orgânica: detalhes históricos sem evidência

A curiosidade histórica sobre Aracati e o resumo sobre McDonald's e
seu fundador não satisfaziam os padrões de consulta factual objetiva
e chegavam ao Qwen sem pesquisa, no modo Híbrido. Os testes da rota
reproduziram a entrega de uma resposta inventada simulada, com zero
chamadas à pesquisa.

Pedidos explícitos e específicos de curiosidades/fatos históricos,
fundação ou fundador em escopo geral passam a exigir evidência. A
solução não é uma lista de respostas para cidades ou empresas: o
reconhecimento usa a estrutura do pedido, exclui temas pessoais ou
ficcionais explícitos e mantém os filtros de privacidade existentes.
A seleção de páginas desconsidera palavras genéricas de solicitação;
o termo específico da entidade ainda precisa corresponder à página.

Em modo Híbrido, a rota pesquisa o pedido atual, sem encaminhar
histórico. Se não obtiver evidência suficiente, informa a limitação
sem improvisar. Em modo Local ou sem autorização para pesquisa,
preserva eventual resposta local verificada, mas se abstém nesses
pedidos específicos se não houver evidência. A resposta de pesquisa
é retida se não tiver referência válida, houver referência removida
ou contiver ano literal entre 1000 e 2099 ausente dos títulos/trechos
das fontes disponibilizadas; os links reais permanecem consultáveis.
Essa checagem é de integridade mínima, não prova a associação
semântica entre cada afirmação e cada fonte, nem elimina toda
alucinação. Não foi acrescentada inferência, modelo, serviço ou
dependência. Não houve pesquisa real nem alteração de cotas.

278 testes seletivos passaram (rotas, análise, pesquisa e
coordenação; rede e modelo simulados). Incluem a reprodução dos
pedidos históricos, controle pessoal/ficcional, proibição de busca,
fonte irrelevante, citação inválida e ano inventado com citação válida.
A conferência orgânica permanece pendente. Retomadas pedindo fontes
de respostas anteriores serão tratadas no próximo item, sem enviar
a transcrição nem fatos não verificados ao provedor.

## Rodada orgânica: recuperação de fontes e identificação de localidades

O pedido retrospectivo "faltou a fonte das informações" e variantes
("ainda n vi a fonte dos fatos", "de onde você tirou essas informações?")
não eram reconhecidos como recuperação de proveniência. O Qwen
podia inventar bibliografias. Agora a rota lê a resposta concluída
imediatamente anterior no SQLite, valida seus links HTTPS registrados
e preserva a referência explícita ao ID original quando o pedido
é repetido. Não atravessa assunto distinto, resposta pendente nem
conversa diferente. Links do texto gerado não são promovidos a fontes;
registros truncados fora do prompt não são recuperados como evidência.
A interface identifica "Fontes registradas · resposta anterior" e
exibe o endereço completo clicável. Se não há registro utilizável,
a AlexIA admite a falta, sem fabricar links nem repetir pesquisa.
Uma nova pesquisa deve ser solicitada; ela não verificaria
retroativamente o texto anterior apenas por encontrar links.
Nenhum histórico ou dado pessoal é enviado nessa recuperação.

Novo teste orgânico: "conhece a cidade de Aracati, CE?" ainda
acionava geração sem a proteção de detalhes históricos porque era
uma consulta geral de localidade. A família de pedidos explícitos
sobre cidades/municípios nomeados passa à rota de evidências no
modo Híbrido. A busca mantém uma chamada Basic, com preferência
não exclusiva por IBGE, portais governamentais e Wikipédia. O
filtro exige o nome inteiro da localidade e, quando informada como
sigla separada por pontuação, evidência da UF correspondente.
Preserva a proteção de privacidade, proibição de pesquisa, escopo
local e as verificações de citações/anos da rodada anterior.
Não é um cadastro de fatos sobre Aracati, nem garantia semântica
da resposta gerada. Não se consultaram serviços reais.

Antes: as regressões de recuperação de fontes e consulta de
localidade falhavam com resposta simulada do Qwen. Depois:
285 testes Python seletivos passaram, incluindo filtro de links
privados/inválidos, isolamento e retomada, ausência de fontes,
controle de localidade semelhante e preferência institucional por
uma única busca simulada. Sintaxe JavaScript aprovada e teste de
navegador isolado passou em 9 resoluções, inclusive no painel de
links registrados. Validação orgânica com o Qwen e fontes reais
permanece pendente.

### Correção após novo teste orgânico: pesquisa de localidades

O teste real mostrou recusa com uma fonte confiável, erro na janela
de contexto e consulta informal de Fortaleza sem verificação.
A seleção continua preferindo duas fontes; uma única fonte com
trecho utilizável permite síntese citada e ressalva explícita de
ausência de confirmação independente. A fonte primária solicitada
continua obrigatória. Nenhuma fonte validada ainda resulta em recusa
segura. A compactação agora avança mesmo que os primeiros limites
não alterem os trechos, removendo instruções redundantes antes de
reduzir evidências. Se necessário, a geração de pesquisa reserva
400 tokens de saída para recuperar espaço de prompt, sem aumentar
a janela de 4096 e sem uma geração adicional nesse ajuste.
A verificação de anos considera os trechos efetivamente enviados.
Perguntas informais com nome único e inicial maiúscula herdam o
tema geográfico somente de uma sequência curta de perguntas de
localidade, sem listas fixas de cidades ou envio do histórico.
A consulta ao provedor mantém o alvo atual explicitamente como
cidade; o texto original do usuário permanece intacto.
Validação automatizada seletiva, sem consultas reais à internet;
a qualidade da síntese e a latência real ainda dependem de teste
orgânico com o Qwen.

### Segundo teste orgânico: qualificador geográfico e pedido de fontes

A consulta "conhece a cidade Aracati também no ceara?" incorporava
indevidamente o qualificador ao nome pesquisado. O analisador
separa estados por extenso ou sigla e reconhece também a forma
isolada "Aracati, CE". A pesquisa geral de município usa uma
consulta curta em português, com as mesmas preferências de domínio,
sem aumentar a quantidade de chamadas. O filtro exige nome e UF
quando informada, sem cadastrar cidades. Declarações pessoais
não são interpretadas como consultas de município.

"e as fontes da informação?" agora recupera exclusivamente os
metadados do turno anterior. Uma correção explícita solicitando
apresentação das fontes, quando não houver registros, pode iniciar
nova pesquisa do município identificado na pergunta original,
sem reutilizar fontes da capital nem enviar o histórico. A nova
pesquisa é identificada como tal e respeita modo Local e proibição
de pesquisa. Não atribui retroativamente evidência à resposta antiga.
O prompt evita estatísticas não solicitadas e lista de fontes
duplicada; o painel segue com os links consultados e citações inline.
Uma referência isolada na lista final não serve como evidência
de uma afirmação. Testes simulados: 253 aprovados; validação real
ainda pendente.

### Terceiro teste orgânico: identificação e síntese de municípios

O transcript incluiu perguntas informais sem a palavra cidade, UF
sem vírgula, pedido de fato interessante, "cadê as fontes?" e
retomada de duas cidades mencionadas pelo usuário. Esses casos
agora seguem o fluxo de evidências. O índice local de nomes/UF
(5.571 registros, aproximadamente 87 KB, licença MIT preservada)
foi extraído do catálogo aberto municipios-brasileiros, sem
incorporar população, história, clima ou atrações. Ele não é
uma base de respostas. Municípios homônimos em diferentes UFs
pedem esclarecimento; consultas explicitamente geográficas
continuam aceitas mesmo fora do catálogo brasileiro.
A validação rejeita números e nomes compostos sem suporte nos
trechos enviados em perguntas geográficas; é uma barreira
conservadora, não uma prova de correção semântica.

O resumo de duas cidades seleciona os dois alvos distintos nas
mensagens do usuário, não nas respostas anteriormente geradas.
Recupera evidências válidas da mesma conversa quando existentes,
consulta apenas alvos sem evidências, limita a duas fontes por
município, preserva os registros no orçamento de 4096 e usa um
único prompt de síntese com alvos explícitos, sem histórico
alucinado. O painel agrupa os quatro links, quando disponíveis,
por cidade. Ausências de fontes são explicitadas. A reformatação
reutiliza as fontes anteriores e não aumenta a quantidade de
chamadas se as duas cidades já possuírem fontes válidas.
256 testes seletivos Python aprovados e sintaxe JS validada.
Foi adicionada regressão visual ao script existente, mas a
execução do navegador ficou bloqueada por ausência do binário
Chromium no ambiente; validação visual e funcionamento com
Qwen/Tavily reais continuam pendentes.

### Quarto teste orgânico: página institucional indicada e aparência das fontes

As construções "quero que me fale um pouco sobre a Cidade de
Fortaleza CE", "pesquise sobre Fortaleza" e "essas duas cidades"
agora entram nos fluxos de evidências apropriados. Corrigir a
apresentação ("deixe a apresentação mais bonita") reaproveita o
contexto de resumo, inclusive quando a resposta anterior não
gravou metadados; não pede ao modelo que acrescente fatos
usando uma resposta anterior não verificada.

A pesquisa geral de municípios privilegia páginas panorâmicas
do domínio municipal correspondente à UF, sem fixar URLs de
cidades no código. Documentos estreitos de manejo de fauna,
licitações, contratos e semelhantes são descartados para uma
apresentação geral. A correção explícita com uma URL institucional
pública HTTPS, vinculada ao município da pergunta adjacente,
executa uma consulta Tavily delimitada à página e aceita somente
o endereço correspondente com conteúdo aproveitável. Se a busca
não devolver a página, não afirma tê-la consultado. Não há acesso
direto a URL arbitrária, não se envia o texto histórico, não
se altera a configuração de cota e não se adiciona um provedor.
Os resultados corrigidos podem ser reaproveitados nos resumos.

O painel de cartões aprovado foi mantido. Fontes verificadas
não devem ter rodapé de links duplicado gerado pelo modelo.
Links de origem não verificada em parágrafos isolados "Fonte:"
ganham o mesmo formato compacto, com rótulo de verificação
não confirmada; nunca se transformam em fonte consultada.
Links registrados mostram domínio e título, preservando o URL
integral no destino clicável. Títulos recebidos do serviço
são normalizados para texto, sem tags HTML literais.
259 testes Python seletivos e sintaxe JS aprovados.
A regressão visual foi atualizada, mas permanece sem execução
porque o Chromium do ambiente não está disponível. A busca
real na página indicada e a qualidade do Qwen ainda dependem
de validação orgânica.
