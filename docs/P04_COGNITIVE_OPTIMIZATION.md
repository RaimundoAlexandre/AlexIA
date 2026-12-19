# P04 — Inteligência integrada e eficiência

Base P03 aprovada e consolidada na master:
`8d65c527fa7992a3d5be81d73b961fead1e82900`.
Validação do proprietário: sete critérios funcionais de memória satisfeitos.

## Escopo aprovado

Extrair mais qualidade e eficiência do Qwen3-8B Q4_K_M e da SINAPSE
com os 4096 tokens atuais, sem acrescentar modelo, dependência obrigatória,
fila de geração, serviço pago ou aumento de hardware. Preservar memória,
avaliações, privacidade, pesquisa e respostas diretas já aprovadas.
Não confundir economia de chamadas, entrega de evidência e qualidade
semântica real. O escopo permanece congelado; não criar novas prioridades.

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
