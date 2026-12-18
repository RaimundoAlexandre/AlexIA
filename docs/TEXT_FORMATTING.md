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
