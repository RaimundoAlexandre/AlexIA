# P01 — diagnóstico da inteligência integrada

Base estável: `b7eb34deb3b8f437eba81f97a7964b04d1e0978f` (0.4.5).
Branch separada `feature/p01-cognitive-diagnostics`. Esta etapa não muda
o pipeline de produção, modelo, repertório, interface, configuração, banco
pessoal ou dependências. Não iniciar os 10 mil testes nem GitHub Actions.

## Protocolo A/B reduzido

Reutiliza oito casos previamente definidos de integração: Python, SQLite,
retomada contextual, cálculo, física e desambiguação de histórico. Dois braços
(16 solicitações), mesma semente e histórico por par, ordem AB/BA alternada,
aprendizado desligado e modo Local. Usa o backend e o provedor reais, banco
descartável e cópia lógica dos pacotes distribuídos (não consulta revisões
publicadas particulares). Não usa pesquisa externa. Resposta direta é
contabilizada separadamente. Avaliar o texto contra o critério antes de ler a
chave final; não confundir entrega de referência com precisão semântica.

O relatório agora distingue chamadas Python ao provedor das tentativas
HTTP de conclusão debitadas pelo orçamento interno, incluindo retentativas.
Soma tokens de prompt e saída informados pelo servidor apenas quando todas
as tentativas têm cobertura, preservando ausência de dados como indisponível.
Distingue evidência completa, parcial, omitida e desconhecida, e registra
IDs das notas **preparadas**, não necessariamente todos os IDs entregues.
A entrega é observada na geração aceita pelo provedor; não prova uso pelo
modelo ou qual versão foi preservada em uma revisão posterior.

Mediana e p95 (posto superior; oito casos por braço, amostra pequena)
abrangem os casos bem-sucedidos e rejeições de contexto; o número de
rejeições é separado. A preparação inicial do servidor é medida à parte,
sem a confundir com a latência dos pares. Não captura prompts, credenciais,
dados reais nem texto de raciocínio. Usa somente diagnósticos existentes;
se o formato de log mudar, os contadores ausentes ficam desconhecidos.
O caso específico de orçamento insuficiente é registrado, sem afrouxar
limites ou repetir automaticamente; outras falhas interrompem o ensaio.

## Linha de base técnica (19/12/2026)

Python 3.12.16/Linux, Pyflakes 4.1.0; árvore base conferida por hash.
`python scripts/benchmark_pipeline.py --iterations 30`, 8 etapas,
240 operações medidas, aquecimento interno, nenhuma chamada externa
ou geração. SQLite em memória com 240 mensagens sintéticas.

| Etapa | Mediana (ms) | p95 (ms) |
| --- | ---: | ---: |
| Classificação | 0,1120 | 0,1357 |
| Revisão Python | 0,2770 | 0,5814 |
| Seleção histórica | 0,3291 | 0,3829 |
| Recuperação da memória | 4,6662 | 4,8290 |
| Persistência da memória | 6,1386 | 6,7833 |
| Seleção de fontes | 0,3767 | 0,4035 |
| Ajuste de prompt (estimativa) | 0,0046 | 0,0085 |
| Citações | 0,0105 | 0,0174 |

Sem comparação anterior nas mesmas condições. Não são resultados do
Ryzen 5 5500 nem latência ponta a ponta. A recuperação e persistência
foram as etapas mais lentas neste microbenchmark (não um gargalo real
demonstrado).

Ensaio adicional via transporte simulado, com a **estimativa conservadora
de tokens existente** (`_estimate_prompt_tokens`) e contexto padrão de
4096, data de referência 19/12. Sem modelo real, sem uso real de tokens:

| Indicador | SINAPSE OFF | SINAPSE ON |
| --- | ---: | ---: |
| Casos | 8 | 8 |
| Rejeição por orçamento | 3 | 3 |
| Resposta determinística | 0 | 1 |
| Chamadas de conclusão simuladas | 5 | 4 |
| Referências preparadas (chamadas ao provedor) | 0 | 5 |
| Entregues integralmente | 0 | 2 |
| Omitidas | 0 | 2 |
| Entrega desconhecida | 0 | 1 |

Nos casos 3, 6 e 8 (retomadas de SQLite/SSD) o estimador rejeitou o prompt
nos dois braços **antes da chamada de conclusão**; caso 3 selecionou
sqlite-count no braço SINAPSE. Python zip e SQLite AVG prepararam
referências, mas as perderam no ajuste; vento e condução chegaram ao
payload. A mediana permitiu resposta direta sem inferência.
São resultados de um cenário de contingência, não confirmação de falha
do tokenizador real. A regressão de capacidade com contador simulado
constante preserva os caminhos; testes específicos verificam retentativa,
dados faltantes e rejeição de contexto sem abortar os outros pares.
Não recomendar aumento de contexto/alteração de prompt sem a medição
com modelo real. Validação direcionada: 3 testes P01, 12 de medição
e 3 do corpus de qualidade (18/18); Pyflakes e git diff --check aprovados.
Nenhuma suíte completa repetida porque não houve mudança de produção.

## Próxima ação — PC do criador

1. Trocar para a branch P01 e obter o commit, encerrar a AlexIA normalmente
   (serviço e modelo devem estar parados).
2. Na raiz da instalação, executar uma única vez no PowerShell:

   ```powershell
   .\.venv\Scripts\python.exe scripts\validate_answers.py --p01
   ```

3. O relatório `Logs/p01-integracao-*.txt` contém respostas sintéticas A/B,
   critérios e diagnóstico. Enviar esse arquivo para avaliação. Nenhuma
   história pessoal é utilizada; o script consulta apenas os pacotes
   distribuídos, não usa rede externa, não instala modelos e conserva as
   configurações originais. O servidor local do ensaio é encerrado ao fim.
   Se faltar modelo ou houver outra instância ativa, não executar o teste.

Avaliar qualidade humana, evidências entregues, tokens, rejeições, número
real de tentativas e duração. A presença do GGUF e do runtime local é
indispensável para essa etapa; o ambiente de desenvolvimento não os possui.
Comparar respostas pareadas antes de investigar mudanças de roteamento,
contexto ou desempenho. Não consolidar na master nem iniciar P02 sem
avaliar os resultados. Nenhuma conclusão sobre qualidade real do Qwen,
economia de tempo real, RAM/VRAM ou precisão geral foi emitida.

## Resultado real do primeiro ensaio e correções dirigidas

Relatório do criador de 19/12/2026 (Qwen real, Windows), candidata
`2441f4f4ccc06633f5e2a3d852d0342aa7a8c857`: 16/16 solicitações respondidas,
zero rejeição de contexto, zero retentativa, cinco de cinco referências
entregues integralmente. Preparação do servidor 7,74 s. Medianas OFF/ON
2,471/2,603 s; p95 3,466/5,340 s; 8/7 gerações. Tokens totais
11799/12889. A amostra não demonstra ganho geral de qualidade ou velocidade.
A contingência com estimativa de tokens não se reproduziu com tokenizador
real. Manter 4096 tokens, modelo, runtime, parâmetros e orçamento.

Causas observadas e mudanças:

1. Caso 3: ambas as respostas contradisseram COUNT(coluna) para string vazia,
   mesmo com a nota correta entregue. Verificação SQLite direta somente
   para retomada ancorada na comparação COUNT(*)/COUNT(coluna) anterior
   explícita, mesmo identificador ASCII e valor inequívoco (string vazia,
   NULL ou zero). Consulta fixa parametrizada em memória; sem acesso a banco
   do usuário, sem execução de SQL fornecido pelo usuário, sem presumir
   totais. Outros pedidos preservam a geração normal.
2. Casos 6/8: histórico recuperado, mas nenhuma referência SSD enviada.
   Reaproveita a referência distribuída ssd-interface apenas para
   clarificações/escolhas pronominais com âncora explícita nas duas últimas
   perguntas, atravessando no máximo uma clarificação genérica. Não infere
   equipamento nem velocidades; diferencia protocolo, formato e unidades.
3. Caso 7: Qwen contradisse a condição térmica da nota. Orientação breve
   para preservar fatos, condições, unidades e limites das evidências
   locais; reforço específico para física. Notas continuam dados separados,
   não instruções. Não é verificador semântico universal e não reexecuta
   inferência; avaliar resposta neural real.
4. Casos 5/7: o caminho independente com evidência estava optando pelo
   prompt geral. Agora pode usar o compacto existente somente quando
   independente, fast, sem pesquisa ou contexto de runtime/referenciado,
   com prioridade de evidência e uma única mensagem selecionada. Demais
   caminhos intactos. Sem alterar janela, limites de saída ou número
   máximo de retentativas.

Comparação do payload com transporte e contador simulados (mesmos oito
pares/seed/configuração, contador fixo 800; não é tokenização real):

| Indicador | Antes | Depois |
| --- | ---: | ---: |
| Caso 3, SINAPSE ON: tentativas Qwen | 1 | 0 |
| Caso 6, SINAPSE ON: nota SSD entregue | não | sim |
| Caso 8, SINAPSE ON: nota SSD entregue | não | sim |
| Caso 5, SINAPSE ON: caracteres do payload textual | 5423 | 2473 |
| Caso 7, SINAPSE ON: caracteres do payload textual | 5452 | 2502 |
| Casos 5/7: limite normal de saída | 1000 | 1000 |

Caracteres contam os conteúdos das mensagens, não bytes HTTP nem tokens.
Redução aproximada de 54% nos dois casos demonstrados; economia neural
real e qualidade ainda não confirmadas. Controles de assunto distante,
SQL ambíguo, dialeto distinto, diferença entre NULL/zero/string vazia,
histórico, evidência separada e caminho não independente passaram.

### Reteste dirigido substitui o ensaio completo

Com a AlexIA encerrada e branch P01 atualizada, execute na raiz:

```powershell
.\.venv\Scripts\python.exe scripts\validate_answers.py --p01-retest
```

Apenas os cinco casos alterados (3, 5, 6, 7 e 8), dez solicitações,
mesmas perguntas, IDs, sementes, alternância de ordem e critérios.
Enviar `Logs/p01-reteste-*.txt`. Comparar esses mesmos pares no relatório
anterior, não os totais dos oito casos contra os cinco. Não repetir
casos 1, 2 e 4 ou os testes manuais M01-M12 nesta etapa.
Não consolidar na master antes da confirmação orgânica do reteste.

Validação desta candidata: 898/898 testes Python aprovados (incluindo
corpus e escala já existentes), análise estática e diff-check sem erros.
Frontend/JS inalterados; não repetir Node nem disparar CI manualmente.
A master permanece na versão estável 0.4.5. Reteste com Qwen real pendente.
