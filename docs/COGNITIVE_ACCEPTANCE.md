# Aceitação da arquitetura cognitiva: 10.000 casos automatizados

Requisito solicitado em 17/12/2026. Plano inicial, ainda não executado.
Aplicar após a implementação da arquitetura cognitiva e antes da aprovação.
O objetivo é identificar falhas, regressões, gargalos e ajustes necessários.
A suíte anterior continua obrigatória; não basta repetir um teste simples
dez mil vezes.

## Distribuição proposta

| Família | Casos | Critérios principais |
| --- | ---: | --- |
| SINAPSE e especialistas | 2500 | Cálculos com oráculos independentes, recuperação, abstenção e conflitos |
| Coordenação, contexto e orçamento | 1500 | Roteamento, origem, limites de tokens, tentativas, caminhos determinísticos |
| Memória e isolamento | 1000 | Continuidade, escopo, divergências, exclusões, preferências |
| Pesquisa e cache | 1000 | Atualidade, privacidade, expiração, identidade, fontes e erros de rede simulados |
| Validação e correção | 1000 | Citações, código, revalidação e fallback; sem executar código gerado arbitrário |
| Governança, persistência e recuperação | 1000 | Estados, versões, integridade, atomicidade, interrupções simuladas |
| Integração ponta a ponta | 1000 | Backend, SQLite temporário, rotas e provedores simulados, sem dados pessoais |
| Desempenho e carga | 500 | Latência, p50/p95, recursos, crescimento e recuperação; cargas documentadas |
| Qwen real | 500 | Perguntas independentes, casos com oráculos objetivos e critérios verificáveis |
| **Total** | **10000** | |

A distribuição pode ser refinada antes de congelar o corpus, sem reduzir
o total nem contar a mesma execução duas vezes. Os 500 casos com Qwen
exigem runtime e modelo instalados; não substituí-los por mock para
declarar aprovação. As medições de hardware e portabilidade exigem
dispositivos reais. Simular a perda de escrita não equivale a comprovar
segurança física em pendrives.

## Protocolo

- Registrar versão/commit, ambiente, configuração do modelo, sementes,
  identificador de cada caso, categoria, duração, resultado e diagnóstico.
  Separar aprovados, falhas, erros, ignorados e não executados.
- Fixar oráculos independentes e controles negativos antes da execução.
  Separar casos inéditos para verificação de generalização. Não usar a
  resposta do próprio modelo como único oráculo nem chamar aprovação
  estrutural de precisão semântica universal.
- Testar com bancos descartáveis, dados sintéticos e rede simulada por
  padrão. Não enviar dados pessoais, consumir serviços pagos ou modificar
  avaliações existentes. Qualquer ensaio real de rede deve ser separado,
  autorizado e limitado à cota configurada.
- Medir latência fria e quente, mediana e p95; CPU, RAM/VRAM quando
  observáveis; uso de armazenamento, tokens, tentativas de geração,
  acertos de cache, falhas e latência de recuperação. Comparar versões
  com mesmas condições e registrar limitações de medição.
- Respeitar os limites flexíveis de recursos e a portabilidade. Verificar
  integridade SQLite, chaves estrangeiras e encerramento. Ensaios físicos
  de desconexão somente em mídia e bancos descartáveis.
- Exigir ausência de falhas críticas de privacidade, integridade,
  isolamento, execução não autorizada, orçamento e corrupção.
  Definir metas de desempenho após medir uma linha de base comparável;
  não inventar limiares absolutos sem dados.
- Investigar toda falha, corrigir a causa, repetir regressões e executar
  novamente a bateria na revisão candidata final. Relatar honestamente
  quaisquer casos bloqueados e a incerteza restante. Respostas abertas
  não podem receber garantia factual apenas por um teste automático;
  complementar com avaliação qualitativa final.

## Entregáveis

Relatório agregado e registro por caso (JSON/CSV), configuração de
reprodução, comparação com linha de base, distribuição de latência,
lista de falhas e causas, correções efetuadas, limitações e recomendação
de aprovação ou nova rodada. Os testes manuais permanecem ao final.
O executor, o corpus final e a execução de 10.000 casos serão desenvolvidos
e validados na etapa de aceitação; este documento não afirma execução.


## Infraestrutura incremental de registro

O módulo scripts/acceptance_ledger.py contém o registro SQLite exclusivo
de uma execução de testes. Não é importado pela aplicação e não acessa
o banco pessoal, serviços externos nem o modelo. Cada caso possui ID,
família, cenário, entradas e identificador de oráculo. A distribuição
final exige exatamente as nove quotas acima, totalizando 10.000 casos.
IDs repetidos e cenários com entradas idênticas na mesma família são
recusados, ainda que seus IDs ou oráculos sejam diferentes. A ordem dos
casos não altera o hash SHA-256 do manifesto.

A retomada exige o mesmo commit informado, manifesto, ambiente,
configuração e semente; a definição persistida de cada caso também é
conferida. Usar uma pasta exclusiva de teste. O registro não substitui
a verificação independente do commit real, árvore limpa, modelo e
ambiente pelos executores futuros. Não armazenar credenciais nem dados
pessoais no manifesto ou na configuração. A criação é exclusiva e
não inicializa por cima de um arquivo existente.

Estados separados: not_run, running, passed, failed, error, skipped,
blocked e interrupted. A reivindicação de um caso é condicional e
atômica; o resultado só é aceito para a tentativa em execução.
A recuperação de casos interrompidos é explícita e só pode ocorrer
depois de confirmar que os executores pararam. Resultados de tentativas
antigas são recusados. A nova tentativa não aumenta a quantidade de
casos distintos; preserva a contagem de tentativas, não um histórico
detalhado de todas as tentativas. Falhas, erros e casos bloqueados não
podem ser reclassificados por repetição no mesmo registro.

O relatório fornece contagens por estado e família, registro por caso,
duração, número de tentativas e código de diagnóstico curto, mediana e
p95 das durações informadas. O agregado não deve ser usado isoladamente
para comparar tarefas heterogêneas. O indicador all_cases_passed
significa somente que todos os casos do manifesto foram registrados
como aprovados; em um manifesto pequeno não implica aceitação final.
O módulo é um registro, não um oráculo: não prova que os casos foram
executados, que a configuração declarada é verdadeira nem que a resposta
está correta. A execução real e a evidência dos oráculos, incluindo
a distinção entre Qwen real e simulação, precisam ser implementadas nos
adaptadores. Não há ainda CLI, exportação CSV, coleta CPU/RAM/VRAM,
verificação integral de integridade do registro ou recuperação de uma
inicialização interrompida. O custo de gravações deve ser medido antes
de executar no dispositivo portátil.

Dez testes unitários executados em Python 3.13.5, Linux, com SQLite
real e diretórios descartáveis: 10/10 aprovados. Um deles valida um
manifesto sintético de 10.000 identificadores, sem executar 10.000
tarefas da AlexIA. A quantidade de casos finais executados permanece
zero. A próxima etapa é implementar corpus e executores com oráculos
independentes, exportação dos resultados e verificação dos pré-requisitos.


## Separação da aceitação automática e manual

Por esclarecimento do responsável pelo projeto: executar os 10.000 casos
automaticamente, sob coordenação do assistente, sem transferir ao usuário
a avaliação individual dos resultados. Após a implementação e a bateria
automática, o usuário realizará 100 testes manuais adicionais. Esses 100
casos não integram as quotas automáticas. Total planejado: 10.100.
A execução automática depende do acesso efetivo ao repositório, runtime,
modelo e ambientes de teste. Casos indisponíveis permanecem bloqueados
ou não executados; não substituí-los por resultados simulados ou pedir
que o usuário julgue os casos automáticos manualmente.

## Corpus incremental SINAPSE

scripts/acceptance_sinapse.py gera 2.500 perguntas distintas com
semente 20261217 e expectativas congeladas. Distribuição: 500 range,
400 média, 350 mediana, 300 raiz inteira, 300 hipotenusa, 350 conversões,
40 COUNT SQLite, 260 controles de abstenção. São casos paramétricos
de um conjunto limitado de capacidades, não 2.500 competências distintas.
Inclui argumentos de range com passos positivos, negativos, nulos e
resultados longos/vazios; listas com valores negativos e fracionários
nos resultados, medianas pares/ímpares, triângulos exatos/aproximados,
unidades SI/IEC com distinção entre bit e byte, identificadores SQL
reservados e controles de sintaxe, versão e pesquisa explícita.

Expectativas calculadas independentemente dos módulos da aplicação:
sequências por incremento inteiro, médias por construção simétrica,
medianas por elementos centrais conhecidos, raiz por construção de
intervalos, hipotenusa por triplas e Decimal, unidades por fatores
inteiros em bits. Oito testes unitários executados em Python 3.13.5
e aprovados; 1.850 expectativas numéricas e de range conferidas com
operações independentes (500 range e 1.350 matemática). A conferência
de unicidade detectou uma sobreposição inicial entre famílias de
triângulos, corrigida antes de congelar este corpus candidato.
SHA-256 do manifesto de 2.500 casos:
61a8146b4d4b33f259940c141ac55b15c84c8e99c2dbcf6fbbf2aaf44e373563.

O oráculo compara o resultado principal, exige marcador de procedência
em respostas determinísticas e distingue ausência de resposta direta
de uma mensagem de erro/conflito. Não valida toda a explicação nem
autentica links; depende do formato de saída atual. Os controles
negativos devem abster-se de resposta determinística, não impedir
que o coordenador use outra estratégia autorizada. A data da fixture
de conhecimentos é 2026-12-17; o executor deverá registrar essa data
fixada separadamente dos testes de validade temporal real. O adaptador
que chama analyze_question e sinapse.consult com a coleção e índices
descartáveis ainda não foi criado. A bateria final permanece em
0/10.000; validar expectativas não equivale a testar respostas reais.
O corpus é candidato até completar as nove famílias e validar os
executores. As áreas de Física e Windows e a recuperação de referências,
conflitos e validade não são abrangidas suficientemente por este
primeiro conjunto de cálculos; devem receber cobertura adicional
na integração e governança, ou em redistribuição prévia das quotas.
