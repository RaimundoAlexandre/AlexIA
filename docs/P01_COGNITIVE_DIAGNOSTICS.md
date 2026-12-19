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
