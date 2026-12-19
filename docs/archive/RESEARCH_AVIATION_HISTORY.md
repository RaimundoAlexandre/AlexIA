# Histórico de pesquisa e validação de fontes — 15–16/12/2026

Registro histórico transferido do README sem alteração dos resultados ou do código de pesquisa.

## Cautela factual em pesquisas históricas de aviação

- Para pesquisas que mencionem Santos Dumont, 14-Bis ou Demoiselle, a AlexIA prioriza fontes aeronáuticas, governamentais e museológicas. O domínio federal `gov.br` é tratado como host exato, evitando priorizar automaticamente qualquer subdomínio jornalístico apenas por terminar em `.gov.br`.
- O 14-Bis é descrito como biplano canard, com grande plano de sustentação frontal e pequena asa traseira. A formulação correta do marco de 1906 é "primeiro voo público bem-sucedido de um avião movido a motor a gasolina", conforme a ANAC; não o primeiro voo motorizado de asa fixa do mundo, pois a própria ANAC registra os voos motorizados dos irmãos Wright em 17/12/1903.
- O contexto separa o voo de 23/10/1906 (cerca de 60 m em Bagatelle, conquista da Taça Archdeacon) do voo posterior de 12/11/1906 (220 m em cerca de 21 s). Horários só são incluídos quando o trecho citado os vincula explicitamente à data correspondente.
- O Demoiselle é descrito como monoplano; sua cauda articulada em junta universal fazia as funções de profundor e leme, enquanto o controle de rolamento era realizado por torção das asas. O MUSAL registra seu uso como transporte pessoal preferido de Santos Dumont e a divulgação dos planos. A resposta não deve generalizar "competição e transporte aéreo" como objetivo principal sem fonte específica.
- Uma divergência de data na página de A União (23 e 26 de outubro) é identificada para que ela não seja usada como autoridade cronológica. Referências numéricas devem continuar alinhadas aos links exibidos no painel.
- As referências numéricas do texto devem corresponder aos identificadores das fontes entregues ao modelo; não podem ser inventadas, renumeradas ou associadas a afirmações que os trechos não comprovem.

## Integridade determinística das citações em pesquisas web

- Cada resultado recebe um identificador estável por resposta (`S01`, `S02` etc.). As fontes selecionadas para o contexto do Qwen são colocadas primeiro na mesma ordem em que aparecem no painel da interface; fontes adicionais continuam disponíveis no painel, identificadas como não enviadas ao modelo.
- O modelo deve copiar o marcador exato `[[SRC:S01]]` junto à afirmação sustentada pelo trecho. Ele não escolhe o número da referência nem fornece o link.
- Depois da geração, o backend valida cada marcador contra a lista de IDs realmente enviada ao modelo e o converte no número que corresponde à mesma fonte no painel. Marcadores desconhecidos, fontes que não foram enviadas e referências numéricas livres (`[8]`) são removidos, com aviso visível na resposta.
- O contexto agora recebe até quatro trechos de até 800 caracteres cada (antes eram 280), mantendo a pesquisa Tavily no modo Basic de um crédito por consulta e sem aumentar o contexto de 4.096 tokens.
- Testes cobrem a ordem das fontes, a estabilidade dos IDs, os trechos ampliados, a conversão de citações válidas, a remoção de referências inventadas e a compatibilidade com mensagens antigas.
- Limite importante: a validação garante que um marcador só pode apontar para uma fonte realmente enviada e que o número exibido corresponde ao link correto. Ela não prova automaticamente que o conteúdo dessa fonte sustenta semanticamente a frase; isso ainda depende da qualidade do trecho e da geração do modelo.

## Controle de qualidade de fontes históricas — 15/12/2026

- Consultas históricas identificadas pelo assunto agora usam uma política de evidências mais restrita. Os domínios institucionais, governamentais e museológicos configurados são priorizados; quando pelo menos um deles é encontrado, somente esses resultados são encaminhados ao Qwen e exibidos no painel.
- Se a pesquisa não encontra uma fonte desse conjunto, a AlexIA informa que não há evidência institucional suficiente, em vez de preencher as vagas com páginas arbitrárias.
- A consulta Tavily Basic inclui uma lista de exclusão para redes sociais e plataformas de vídeo em pesquisas históricas. A mesma lista é aplicada localmente, e a página de A União já identificada com divergência de data é removida dessas fontes.
- A preferência histórica do UOL foi restringida ao domínio editorial `economia.uol.com.br`; isso impede que subdomínios educacionais ou genéricos, como Brasil Escola, sejam aceitos automaticamente apenas por compartilharem o domínio `uol.com.br`.
- O contexto do Qwen deixou de conter instruções contraditórias de referência numérica. Agora solicita somente marcadores [[SRC:Snn]], que o backend converte para os números da interface.
- Os guardrails históricos explicitam que a cauda em junta universal e o controle de rolamento por torção das asas são características do Demoiselle, não devem ser atribuídas ao 14-Bis. Também separam a Taça Archdeacon de 23/10 do prêmio do Aeroclube da França de 12/11.
- A busca permanece em uma única chamada Tavily Basic por pergunta; sem Google/Gemini automático, sem aumento de contexto, VRAM ou camadas de GPU.

### Reforço das diferenças entre 14-Bis e Demoiselle — 15/12/2026

- O contexto histórico agora proíbe explicitamente atribuir ailerons ao Demoiselle: o controle lateral descrito para ele é por torção/empenamento das asas. Os ailerons mencionados nas cronologias de novembro de 1906 pertencem ao 14-Bis.
- O contexto também evita chamar 23/10/1906 de primeiro voo da aeronave sem qualificação: o marco a destacar é o voo público de cerca de 60 metros. Testes curtos anteriores, incluindo referências a setembro, só devem ser citados quando sustentados por uma fonte recuperada.
- Os testes de regressão verificam a rejeição de `brasilescola.uol.com.br` como fonte preferencial genérica e a preservação do domínio editorial da reportagem do UOL.

### Correção de apelido, cronologia e atribuição de fontes — 15/12/2026

- As instruções históricas identificam *Oiseau de Proie* (Ave de Rapina) como o nome documentado associado ao 14-Bis, mas exigem que ele apareça em uma fonte da pesquisa atual antes de ser mencionado. O apelido *Le Voleur* (O Ladrão) não deve ser inventado nem repetido sem evidência explícita.
- A orientação distingue o marco de 23/10/1906 do início da carreira aeronáutica de Santos Dumont: seu trabalho com balões e dirigíveis é anterior ao 14-Bis.
- A expressão histórica atribuída à ANAC só pode ser creditada à agência quando uma fonte da própria ANAC estiver incluída no conjunto apresentado ao modelo. Atribuições a instituições ausentes não devem ser geradas.
- O backend aplica uma proteção determinística adicional: remove apelidos não presentes nas fontes, elimina atribuições à ANAC sem fonte da agência e corrige a afirmação de que 23/10/1906 iniciou a carreira de Santos Dumont. A interface informa quando essas correções são aplicadas.
- Testes cobrem a remoção de afirmações não comprovadas, a preservação de atribuições quando a fonte institucional está presente e a não interferência em consultas sem relação com o assunto.

- Reivindicações sobre o Demoiselle como meio de transporte pessoal preferido, ou atribuições ao MUSAL/fontes museológicas, também exigem uma página de museu/MUSAL nos resultados atuais. O pós-processamento remove a frase quando essa fonte não aparece; testes verificam os cenários com e sem uma fonte museológica.

### Ajustes após o teste seguinte do 14-Bis/Demoiselle — 16/12/2026

- A validação de atribuição à ANAC agora reconhece construções como “segundo registros da ANAC” e também remove sentenças que começam atribuindo diretamente uma afirmação à agência quando nenhuma fonte ANAC está no painel.
- O pós-processamento remove comparações não sustentadas sobre o Demoiselle (por exemplo, “mais complexo e evoluído”), bem como conclusões causais sobre eficácia do projeto inferidas apenas de uma distância de voo maior.
- Marcadores numéricos isolados como `[1]` são removidos do texto da resposta e identificados no aviso das fontes, evitando referências soltas sem associação a uma afirmação.
- Quando a Tavily retorna o próprio endereço de um PDF como título, a AlexIA agora apresenta um rótulo neutro (por exemplo, “Documento PDF — mctic.gov.br”), sem inventar o título real do documento.
- Foram adicionados testes de regressão para a forma plural “registros da ANAC”, atribuições diretas, comparações sem suporte, conclusões de eficácia, citações órfãs e títulos de PDF que são apenas URLs.


### Correção da configuração canard e das inferências sobre o voo — 15/12/2026

- O contexto diferencia explicitamente o plano horizontal dianteiro da configuração canard e os ailerons: não são o mesmo componente nem exercem a mesma função.
- A orientação histórica informa que o aileron octogonal do 14-Bis foi introduzido após o voo de 23/10/1906 e instalado nas células externas das asas, não na parte dianteira.
- A resposta não deve concluir que o voo de 12/11/1906 indicou melhorias no projeto apenas por ter percorrido uma distância maior. Alterações entre os voos e resultados posteriores devem ser descritos separadamente, sem causalidade não declarada pela fonte.
- O pós-processamento corrige a confusão explícita entre canard e ailerons e remove a inferência causal não sustentada.
- Testes de regressão cobrem a frase observada no teste manual e a preservação dos dados objetivos de distância e duração.


### Validação CI após as correções canard/ailerons — 15/12/2026

- **258/258 testes automatizados Python aprovados**.
- Compilação Python: **OK**.
- Verificação de sintaxe JavaScript com Node.js: **OK**.
- CI de push #376 e CI da PR #377 concluídos com sucesso no commit `5d4500a5a8aaddb3cfcaff1ce7f4de4a4d6a7fc3`.
- A validação confirma o pós-processamento e as instruções por testes automatizados. Ainda falta repetir o teste manual no Windows com Qwen3-8B e Tavily real; a CI não comprova sozinha a qualidade semântica de toda geração do modelo.


## Correção de estouro de contexto em pesquisas históricas — 15/12/2026

- O erro ocorria porque uma regra histórica extensa era anexada integralmente ao contexto e permanecia protegida junto às fontes, mesmo depois da remoção de mensagens antigas e fontes adicionais.
- O contexto de pesquisa foi reduzido a instruções essenciais de evidência/citação e um bloco histórico compacto. Sínteses e consultas anexadas também passaram a ter limites de tamanho.
- Quando o orçamento apertar, o provedor local remove fontes adicionais e depois encurta instruções redundantes do cabeçalho de pesquisa; mantém a pergunta atual e pelo menos uma fonte identificada.
- O prompt de sistema de pesquisa continua responsável pelas regras essenciais de segurança, citação e uso de evidências. Não houve aumento da janela de contexto, do orçamento de saída, das camadas de GPU ou da reserva de memória.
- Testes verificam que instruções longas podem ser reduzidas sem remover a primeira fonte e que a geração ainda falha corretamente quando nem a pergunta, o cabeçalho mínimo e a evidência cabem.


### Validação CI da correção de contexto — 15/12/2026

- **259/259 testes automatizados Python aprovados**.
- Compilação dos módulos Python: **OK**.
- Verificação de sintaxe JavaScript com Node.js: **OK**.
- CI de push #392 e CI da PR #393 concluídos com sucesso no commit `6465dc74f3da0a97b453a49fd18ecf7b2b08b4c9`.
- Os testes confirmam que instruções redundantes do cabeçalho podem ser removidas antes da primeira fonte e que o erro continua sendo emitido quando nem o cabeçalho mínimo, a pergunta e a fonte cabem na janela.
- A validação manual com Qwen3-8B e Tavily no Windows ainda está pendente; os testes automatizados não substituem a execução real do modelo.
