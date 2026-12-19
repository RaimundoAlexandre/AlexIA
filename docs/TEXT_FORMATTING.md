# Formatação de respostas: cores e desenhos em texto

## Cores

O renderizador da interface aceita `[color=red]texto[/color]` com a paleta
fechada e aliases semânticos definidos no CSS. A aplicação cria elementos
e nós de texto, sem interpretar HTML, CSS ou atributos vindos do modelo.
Trechos incompletos, desconhecidos ou aninhados não ativam cores; Markdown
comum e código delimitado continuam protegidos. Links válidos mantêm a
verificação de protocolo original. A cópia nativa usa o texto exibido e o
histórico preserva a marcação original.

A revisão T104/T119–T125 introduz uma janela de até cinco perguntas
adjacentes para recuperar a âncora da formatação, mantendo no máximo
dois turnos completos na seleção enviada ao modelo. Um assunto novo
interrompe a retomada. A orientação é condicional e não abre outra geração.
A versão da aplicação e a política de pesquisa não foram alteradas.

A rota pública, SQLite temporário e payload real do provedor foram
verificados com a conclusão HTTP simulada para nove turnos selecionados
(T104, T119–T126): uma conclusão por turno, nenhuma pesquisa externa,
marcação preservada no armazenamento; T126 não recebeu instruções de cor.
Isso verifica a entrega do contexto, não a qualidade da geração real.
O criador relatou aprovação manual da coloração. Validação visual da tabela,
cópia e reabertura com Chromium permanece prevista na suíte de navegador.

## Desenhos monoespaçados — T107–T110

Um marcador discursivo inicial "agora" não deve transformar um pedido de
criação de arte em texto numa pesquisa externa. A análise anterior
confundia esse marcador com uma consulta temporal. A nova rota local
reconhece pedidos isolados, com formato textual explícito, das formas
geométricas suportadas: coração, círculo, losango, triângulo, quadrado,
retângulo e estrela. O rasterizador calcula a ocupação de uma grade;
o coração usa a desigualdade implícita
`(x² + y² − 1)³ − x²y³ ≤ 0`.
A grade tem 7 a 31 linhas, 13 por padrão, com proporção aproximada de
células monoespaçadas. Contorno ou preenchimento são parâmetros.
A saída delimitada como text não habilita o executor Python. Não há
dependências de produção adicionais, arquivos de modelo ou chamadas de
rede. Não é uma resposta pré-gravada para uma frase específica.

O reconhecimento exige que o pedido completo caiba na gramática:
formas desconhecidas, símbolos personalizados, outras dimensões ou
tarefas compostas seguem o modelo local. Consultas explícitas e dados
realmente atuais preservam a elegibilidade de pesquisa. Uma crítica
adjacente à última forma conhecida altera contorno ou resolução,
respeitando as restrições explícitas. Crítica reiterada pede referência.
O contexto não atravessa conversas nem uma mudança de assunto.

## Validação desta revisão

- A rota de mensagens inicialmente reproduziu a pesquisa indevida em
  modo Híbrido (uma chamada externa simulada). Após a alteração,
  as formas suportadas têm zero chamadas ao modelo e à pesquisa.
- Sete testes Python de arte passaram, incluindo matriz de 350
  configurações geométricas (sete formas × 25 alturas × dois estilos),
  controles negativos, persistência SQLite, críticas, isolamento e
  preservação de consultas externas legítimas.
- Reexecução dos enunciados T107–T109 na rota: desenho preenchido,
  contorno alternativo e solicitação de referência, sem inferência
  nem pesquisa. T110 seguiu a rota habitual sem pesquisa, com modelo
  simulado; não se declara aprovação do conteúdo de T110.
- Suítes selecionadas: 48 testes Node, 8 de cores/contexto,
  77 do provedor e 9 de integração de contexto, todos aprovados.
- Na suíte de 104 testes de rotas, após materializar os seis pacotes
  SINAPSE versionados, 93 passaram; 10 falharam e 1 gerou erro, os
  mesmos nomes que na revisão anterior a esta revisão. O ambiente
  não dispõe do Pyflakes requerido; a causa de cada pendência da
  suíte integral não foi validada.
- A execução do Chromium local está bloqueada pela falta do binário.
  A aceitação com Qwen real, o ensaio oficial de 10.000 casos e as
  medições físicas no Windows/pendrive ainda não foram executados
  nesta revisão.

Medição isolada da análise e rasterização de um coração padrão neste
ambiente de desenvolvimento (1000 execuções após a primeira): primeira
0,791 ms; mediana 0,129 ms; p95 0,302 ms. Não inclui SQLite, transporte
HTTP ou navegador e não é uma medição no computador do usuário.


## Revisão: edição contextual e cor em desenhos

O teste manual após a aprovação das palavras coloridas revelou duas causas
distintas: a pergunta curta sobre contorno podia perder a forma anterior;
a cor antes do bloco podia ser interpretada como Markdown (inclusive
linhas horizontais), em vez de colorir caracteres monoespaçados.

As formas locais agora têm um estado compacto no identificador do bloco:
`text-art-{forma}-{linhas}-{fill|outline}-{cor|none}-{flags}`.
As duas flags indicam tamanho e estilo explicitamente pedidos. A mensagem
já persistida é suficiente para retomar o desenho; nenhuma tabela, cache
global, dependência ou configuração adicional é necessária. O backend
reconhece somente a resposta adjacente da conversa e valida toda a
geometria ao decodificar o estado. Blocos text antigos, quando coincidem
com o rasterizador e a pergunta anterior, permanecem editáveis.

Pedidos isolados de mudança de cor, preenchimento/contorno e quantidade
de linhas mantêm as demais propriedades. Um assunto novo encerra a
continuidade implícita; não se busca um desenho remoto no histórico.
O renderer usa os mesmos elementos pre/code, aplica somente classes da
paleta existente e nunca habilita a execução Python para esse formato.
As cores permanecem independentes da geometria e os espaços não passam
pelo parser de ênfase, listas ou divisores. Respostas não suportadas
continuam na rota habitual, sem garantia de qualidade do Qwen.
A correção não pretende resolver toda a recuperação conversacional.

Validação: 14 testes de arte (incluindo a matriz anterior de 350
configurações), 50 testes Node de formatação e recuperação, 8 de
cores/contexto, 9 de integração contextual e 77 de provedor passaram.
A suíte de 104 rotas manteve as mesmas 10 falhas e 1 erro da referência;
há indisponibilidade de Pyflakes no ambiente. Os testes de cor real e
white-space no Chromium foram ampliados, mas dependem do binário de
navegador ausente. A aprovação visual em Windows e o ensaio com Qwen real
continuam pendentes. A bateria não substitui a campanha de 10.000 casos.

## Revisão: variações linguísticas e recuperação de erro de desenho

A sequência manual "faça pra mim um coração em texto pf", "eu falei
um coração", a pergunta de capacidade seguida de "se sim desenhe
pra mim" e "isso n é um coração" reproduziu quatro classificações
genéricas na revisão 9be340f. O problema foi reproduzido no código
publicado; não é necessária a hipótese de instalação desatualizada
para explicar essas falhas.

O reconhecimento passou a decompor uma solicitação em molduras de
discurso/cortesia, modal, ação, destinatário, alvo, suporte textual e
modificadores. A última parte precisa ser inteiramente interpretada.
A confirmação em uma segunda oração é aceita apenas quando retoma
a ação da pergunta de capacidade, sem introduzir outra tarefa.
A gramática inclui pedido nominal isolado com meio textual explícito.
Não é um classificador semântico universal: pedidos fora da gramática,
formas não suportadas, símbolos diferentes de asteriscos, restrições
incompatíveis e tarefas compostas seguem o fluxo habitual.

Uma correção nominal ("eu pedi ...") exige um desenho na conversa
adjacente. Caso exista arte válida, mantém os parâmetros; caso a
resposta anterior tenha sido gerada incorretamente pelo modelo, a
recuperação usa os parâmetros do pedido original, não a figura errada.
Uma troca nominal explícita modifica a forma; a crítica repetida
a uma tentativa geométrica válida pede referência em vez de repetir
indefinidamente. Uma edição de cor/contorno de um desenho antigo
inválido também pode recuperar o pedido completo imediatamente
anterior. O classificador e a rota usam a mesma janela de turnos
adjacentes, sem buscar temas antigos, mensagens futuras ou outras
conversas.

Validação desta revisão:
- 22 testes de arte aprovados; incluem 1.120 combinações positivas
  distintas (7 alvos × 10 construções × 4 meios textuais × 4 molduras
  de cortesia), 84 combinações negativas, 8 pedidos independentes
  com parâmetros e a matriz anterior de 350 configurações geométricas.
  São subcasos determinísticos, não 1.120 conversas com Qwen real.
- Os quatro pedidos manuais foram reproduzidos pela rota completa em
  ambos os modos, sem chamadas a Qwen, pesquisa ou consulta SINAPSE.
  Também foram testados persistência, desenhos antigos incorretos,
  isolamento entre chats, corte temporal e preservação de parâmetros.
- 50 testes Node, 8 de cores/contexto, 9 de integração contextual e
  77 de provedor passaram. Total de 166 métodos/casos de teste destas
  suítes, sem somar subcasos como testes de integração independentes.
- 104 testes da suíte geral de rotas: 93 passaram, 10 falharam e um
  gerou erro, com os mesmos nomes da comparação anterior. Pyflakes
  indisponível neste ambiente; não declarar aprovação integral.
- O teste do classificador e rasterizador em processo neste ambiente
  (1.000 repetições da pergunta longa, antes da última revisão de
  controles negativos) apresentou mediana de 0,265 ms e p95 de
  0,513 ms; não inclui SQLite, navegador, transporte ou Windows.
- Qwen/llama.cpp real, inspeção da instalação do usuário, Chromium e
  a bateria oficial de 10.000 casos ainda pendentes. Não foram feitas
  mudanças no frontend, modelo, dependências, banco ou versão.


## Continuidade e falhas manuais posteriores (18/12/2026)

A vírgula entre o destinatário e o alvo não deve invalidar um pedido
isolado de desenho. Uma confirmação de capacidade separada por vírgula
pode seguir parâmetros de edição completos, inclusive uma transposição
adjacente no modal reconhecido; o texto original permanece intacto.

Além da gramática fechada, a rota oferece ao Qwen o estado da última
arte validada quando não há resposta local completa e a consulta não
exige pesquisa. Uma resposta semântica exclusiva `ALEXIA_ART_EDIT`
com objeto JSON pode alterar apenas cor da paleta, altura de 7–31 linhas
e contorno booleano. Parâmetros omitidos são preservados. O aplicativo
valida todos os campos e produz novamente o mesmo protocolo de cerca
tipada que o frontend já renderiza. Nenhum HTML/CSS livre, nenhuma
segunda chamada obrigatória. Se o usuário iniciou outro assunto, a
resposta natural permanece inalterada. A saída tipada persistida
continua editável mesmo se a formulação original não couber na gramática
determinística. A seleção é restrita à saída imediatamente anterior;
edições de arte arbitrária e retomadas distantes não são alegadas.

A validação semântica foi feita com proposta de Qwen simulada; a prova
de que o modelo real escolhe corretamente a ação ainda depende dos
testes práticos. Conferir os resultados em CONVERSATIONAL_CONTINUITY.md.

## Arte fornecida pelo usuário e composição de estilo

O formato fenced `text-art-custom-none` representa uma referência ASCII
validada que não deve ser substituída pela geometria predefinida.
`text-art-custom-red` (ou outra cor da paleta) conserva as mesmas linhas
e aplica uma classe de cor ao elemento monoespaçado. Cabeçalhos inválidos
não ativam o tratamento especial. O conteúdo é texto, nunca HTML ou
código executável. A requisição original é preservada; o corpo interno
do desenho mantém espaços e quebras (normalização CRLF para LF e
limites da entrada).

Para uma única saída colorida, `[color=yellow]**Jesus**[/color]` combina
as duas camadas sem reescrever o nome. Alterações determinísticas ou a
proposta JSON validada ALEXIA_DISPLAY_EDIT podem preservar a cor
enquanto alteram o estilo, ou vice-versa. O estado é limitado ao último
par de mensagens e não garante a edição de Markdown arbitrário.
O cache do asset app.js foi incrementado para art4.
