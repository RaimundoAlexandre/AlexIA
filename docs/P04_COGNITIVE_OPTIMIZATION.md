# P04 — Inteligência integrada e eficiência

Base P03 aprovada e consolidada na master:
`8d65c527fa7992a3d5be81d73b961fead1e82900`.
Validação do proprietário: sete critérios funcionais de memória satisfeitos.

## Revisão de prioridades — 20/12/2026

A [ordem oficial atualizada no roadmap](ROADMAP.md#ordem-oficial-da-p04--revisão-aprovada-em-20122026)
é a referência para novas intervenções. A primeira entrega é o catálogo
controlado da SINAPSE; a segunda, o ciclo completo de aprendizado.
As seções históricas abaixo não modificam a ordem aprovada.
A primeira intervenção do aprendizado está documentada no
[registro de auditoria Astra](P04_LEARNING_AUDIT.md).

## Escopo histórico aprovado antes da revisão de prioridades

Extrair mais qualidade e eficiência do Qwen3-8B Q4_K_M e da SINAPSE
com os 4096 tokens atuais, sem acrescentar modelo, dependência obrigatória,
fila de geração, serviço pago ou aumento de hardware. Preservar memória,
avaliações, privacidade, pesquisa e respostas diretas já aprovadas.
Não confundir economia de chamadas, entrega de evidência e qualidade
semântica real. O escopo permanecia congelado até a revisão aprovada de 20/12/2026,
registrada abaixo; as intervenções históricas permanecem como evidência.

Referências de pesquisa já selecionadas: [DSPy](https://dspy.ai/) para
avaliação modular, [CoALA](https://arxiv.org/abs/2309.02427) para arquitetura
cognitiva, [HippoRAG](https://arxiv.org/abs/2405.14831) para recuperação
associativa, [MemGPT](https://arxiv.org/abs/2310.08560) para gestão de memória.
São referências metodológicas; nenhum framework foi integrado.

## Primeira intervenção — reduzir tokenizações idênticas

Auditoria do provedor local: o ajuste de contexto executa o contador real
do servidor a cada candidato, podendo repetir exatamente o mesmo prompt
quando um limite de compactação não modifica os trechos. A recuperação de
uma saída truncada ou insuficiência de espaço também pode recontar o mesmo
prompt por variar somente a reserva de saída, não o texto de entrada.

- Recontar após mudanças reais de conteúdo, não quando a compactação avança
  para o próximo limite sem alterar os registros.
- Reutilizar contagens bem-sucedidas de prompts idênticos em um cache de
  até oito entradas, restrito à própria invocação do provedor. A chave é
  a sequência exata de papéis e conteúdos, incluindo contexto e histórico.
  Nenhuma persistência, cache global, compartilhamento entre usuários ou
  armazenamento de respostas. Exceções não são armazenadas; o fallback
  conservador de tokenização permanece inalterado.
- Não alterar ordenação de evidências, seleção de histórico, instruções,
  orçamento, número de gerações ou política de fontes.

### Comparação reproduzida (contador e transporte simulados)

| Cenário | Antes | Depois |
| --- | ---: | ---: |
| Compactação com limites sem efeito: contagens | 8 | 6 |
| Retentativa com prompt idêntico: contagens | 2 | 1 |
| Solicitação seguinte com mesmo texto | nova contagem | nova contagem |

No primeiro cenário, 555 caracteres de mensagens finais nas duas versões,
com o mesmo SHA-256 do JSON de mensagens
`051ca7bf1221dfe723c4891a3f8d0962d66d28ce1337583b9719a997244d0eef`.
No segundo, os dois prompts de geração são idênticos e o orçamento de
saída aumenta como antes. Controle de feedback confirma nova contagem
quando a retentativa efetivamente remove um registro.

Resultados: duas regressões reproduzidas antes da intervenção e corrigidas;
80/80 testes do provedor local, 915/915 Python, Pyflakes e conferência da
árvore. Contagem simulada de caracteres não equivale a tokenização Qwen.
As reduções de 25% e 50% são apenas do número de contagens nos casos
específicos, não da latência geral, dos tokens de geração ou da VRAM.
Medir essas grandezas no runtime real na validação agrupada da P04.

## Continuação no escopo existente

Próxima análise: relevância, compactação e entrega de evidências SINAPSE
ao Qwen, seguida da qualidade da geração e validação proporcional.
Usar os casos existentes de P01 e os problemas observados no teste real:
formato de listas, explicação SQLite e exemplo de autenticação que
contradizia a orientação de hash. Não transformar essas observações em
novas etapas nem criar uma resposta fixa para cada pergunta. Comparar
entrega de evidências e qualidade semântica antes de promover mudanças.
Não executar a bateria histórica de 10 mil casos ou GitHub Actions.

## Segunda intervenção — preservar referências completas da SINAPSE

O bloco local tem limite de 750 caracteres e até dois registros aprovados.
Oito perguntas compostas, usando o acervo distribuído e índices SQLite
temporários, recuperaram duas referências cada. Em cinco delas (física,
hardware e Windows), uma era descartada ao montar o bloco devido ao
cabeçalho longo, antes mesmo do ajuste de tokens do Qwen.

Se um bloco não determinístico tiver dois registros válidos e perder um por
falta de espaço, testar cabeçalho compacto mantendo, quando couber, a
orientação específica do especialista. Se necessário, manter apenas o
cabeçalho que identifica dados locais, proíbe tratá-los como comandos e
distingue pesquisa web. O provedor mantém suas instruções gerais de
fidelidade às evidências, condições, unidades e incerteza. Omissão de
orientação auxiliar específica é a contrapartida dessa compactação;
qualidade neural precisa de teste real. Se ambos ainda não couberem,
preservar a política anterior. Não truncar fatos, IDs, datas ou URLs,
alterar ranking, resposta determinística ou contexto de pesquisa externa.

| Indicador do conjunto dirigido | Antes | Depois |
| --- | ---: | ---: |
| Perguntas com dois registros preparados completos | 3/8 | 8/8 |
| Registros completos preparados | 11/16 | 16/16 |
| Limite do bloco SINAPSE | 750 caracteres | 750 caracteres |

Os cinco casos passaram na regressão com acervo real e índice descartável;
o teste também confirma que o ajustador os mantém quando há orçamento.
Os três controles que já cabiam conservaram os mesmos tamanhos (652, 689,
703 caracteres). 916/916 Python, 37/37 SINAPSE e Pyflakes aprovados.
Este resultado mede a preparação do contexto, não a entrega real ao Qwen.
Um ensaio adicional, usando o contador conservador de contingência e
o prompt geral num transporte simulado, ainda omitiu evidências em quatro
casos e rejeitou o orçamento em um; não prova que o tokenizador real faça
o mesmo. Não flexibilizar a reserva de saída nem a detecção de runtime
para forçar a entrega. A próxima análise da P04 deve verificar essa etapa
com o tokenizador real e avaliar seletivamente a redundância do prompt.

## Terceira intervenção — entrega de evidências ao provedor local

Reprodução pela rota real de mensagens, incluindo classificador,
memória SQLite e acervo local SINAPSE: mesmo após preparar as duas
referências completas, o prompt geral acrescido das orientações
de análise podia consumir o orçamento de entrada. No cenário dirigido
de contingência, sete perguntas chegaram à geração sem as referências
completas e uma excedeu o orçamento. A contagem usou o estimador
conservador existente após simular indisponibilidade do tokenizador;
o transporte HTTP da geração também foi simulado. Não é benchmark
de inferência real com Qwen.

Separar, sem reescrever, os módulos do prompt geral dedicados a memória
estruturada e recuperação de mensagens arquivadas. Só selecionar o perfil
reduzido quando a rota registrar solicitação independente, rápida, sem
histórico selecionado, memória pessoal, preferência aplicável, revisão
Python, artefato ativo, pedido atual/factual externo ou dados de pesquisa,
e houver dois registros locais completos. O provedor revalida formato
das referências, histórico e modo. Mantém identidade, precisão, adaptação
de estilo, privacidade, análise, feedback, orientações de formato,
detecção e fatos de runtime quando pertinentes, além das regras de
fidelidade a dados locais. O prompt geral anterior foi preservado
byte a byte; os perfis específicos anteriores mantêm precedência.

| Indicador (oito casos dirigidos) | Antes | Depois |
| --- | ---: | ---: |
| Duas referências completas no payload de geração | 0/8 | 8/8 |
| Solicitações que chegaram ao transporte de geração | 7/8 | 8/8 |
| Prompt geral base para o perfil novo (caracteres) | 4456 | 2501 |
| Contexto / saída rápida / margem de segurança (tokens configurados) | 4096 / 1000 / 256 | 4096 / 1000 / 256 |

Cada novo caso entregou a pergunta original, ambas as referências
sem truncamento (IDs, notas, revisões e URLs) e uma única chamada
de geração, sem pesquisa externa. Controles preservam histórico,
memória estruturada relevante, regras gerais quando não há opt-in
ou duas referências válidas, modo thinking e recuperação por ID.
A orientação aprendida permanece no perfil reduzido. 30/30 testes
de continuidade, 81/81 do provedor, 919/919 Python e Pyflakes aprovados.
A redução de 43,9% refere-se aos caracteres do prompt base nesse
perfil, não ao total de tokens, à latência, à VRAM ou à qualidade
das respostas. O runtime Qwen/llama.cpp nem seu tokenizador real
estavam disponíveis neste ambiente; validar esses pontos de forma
agrupada ao final da P04. Não alterar a lista de prioridades.
