# Aceitação da arquitetura cognitiva: 10.000 casos automatizados

**Atualização de direção (18/12/2026):** o criador substituiu a exigência
de volume fixo de testes nesta etapa por regressões automatizadas relevantes
e testes práticos manuais sob sua responsabilidade. A distribuição e os
resultados abaixo são o protocolo histórico, preservado para reprodução
opcional. Não são critério obrigatório de quantidade para a rodada atual.
As pendências de Qwen real, privacidade e execução não se tornam aprovadas
por essa mudança; veja a rodada de continuidade em
[CONVERSATIONAL_CONTINUITY.md](CONVERSATIONAL_CONTINUITY.md).


Requisito de 17/12/2026. Em 18/12, o primeiro ensaio do executor registrou
9.500 aprovações nas oito famílias locais e 500 bloqueios por ausência do
arquivo GGUF. Os testes do modelo real e a aprovação final seguem pendentes.
Aplicar após a implementação da arquitetura cognitiva e antes da aprovação.
O objetivo é identificar falhas, regressões, gargalos e ajustes necessários.
A suíte anterior continua obrigatória; não basta repetir um teste simples
dez mil vezes.

## Distribuição do manifesto congelado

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

Alterar a distribuição requer outra versão do manifesto. Nunca some
repetições do mesmo caso. Os 500 casos com Qwen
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
## Executar localmente

Em um processo separado, com o Git e as dependências da aplicação, na
raiz de uma cópia limpa, escolha um diretório novo fora do repositório.

```powershell
python -m scripts.acceptance ..\ensaio-local
python -m scripts.acceptance ..\ensaio-completo --qwen
```

O modo padrão bloqueia conexões durante os ensaios locais e não chama
o modelo. O segundo comando inclui os mesmos 9.500 casos e permite até
500 chamadas sequenciais ao servidor local já iniciado em 127.0.0.1
na porta 8081. Use uma instância dedicada e sem conversas em execução.
O executor não instala, inicia nem encerra o servidor. A opção confere o
SHA-256 do GGUF do instalador e verifica o caminho do modelo e a prontidão
do servidor. O teste direto do Qwen pede uma resposta inteira com temperatura
zero, semente fixa e limite de 96 tokens. Rejeita respostas interrompidas,
texto adicional e números incidentais. Não envia conversas nem avaliações.

O código de saída 0 exige aprovação dos 10.000 casos. O código 1 indica
falha ou erro. O código 2 indica execução incompleta, inclusive quando
o modelo está bloqueado. Uma saída incompleta nunca autoriza a integração.

Cada execução gera `acceptance.sqlite3` com entradas e oráculos,
`report.json` e `cases.csv`. A CLI exige nova pasta e não sobrescreve
registros. Uma interrupção preserva o registro SQLite. Para repetir a
validação completa, use outra pasta e considere a execução separadamente.
A API do registro admite recuperação explícita de tentativas interrompidas.

A medição por caso inclui preparação e verificações, exclui as transações
do registro. A duração total do laço inclui essas transações. A seção
`operation_ms` mede apenas a operação de interesse nas cinco cargas.
O p95 usa o posto inteiro superior. A memória residente do processo é
amostrada a cada 50 casos. O maior valor amostrado pode perder picos.
Não mede GPU, VRAM, processo do servidor nem o computador do usuário.

### Cobertura e limites

- A SINAPSE usa cópias descartáveis dos seis pacotes e data de referência
  17/12/2026. A governança verifica datas antes, dentro e depois do intervalo.
  Os casos de integração passam pelo manipulador de mensagens e SQLite real,
  com geração simulada. Não medem a rede HTTP nem executam código do usuário.
- A coordenação cobre 256 combinações de pesquisa, 512 de acesso à SINAPSE,
  512 ajustes de contexto por contagem de caracteres e 220 situações de
  orçamento. Caracteres simulam contagem, sem testar o tokenizador do Qwen.
- Memória, pesquisa e validação exercitam isolamento, preferências, histórico,
  cache, privacidade, canais, resultados simulados, citações e análise estática.
- A carga mede a mediana com índice recriado ou preparado, busca literal em
  100 a 10.000 mensagens, recuperação de 10 a 1.000 mensagens e cache limitado
  a 1 a 100 entradas. O cenário frio recria o índice sem limpar o cache do SO.
- Os 500 testes do Qwen cobrem aritmética, leitura de Python, ordenação,
  conversão de tempo e extração de números. A avaliação de respostas abertas,
  o uso real de APIs e o teste físico em mídia removível ficam separados.
- Os casos de regressão vindos de perguntas manuais ficam fora da contagem.
  Nenhuma nota é atribuída automaticamente às respostas históricas.

SHA-256 das 10.000 definições em ordem de ID

`086fea6c77ad1bb0fd135a53c55cfc469e3176252f8dc0a39aa701890db2fb57`

## Infraestrutura incremental de registro

O módulo scripts/acceptance/ledger.py contém o registro SQLite exclusivo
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
ambiente pelo executor. Não armazenar credenciais nem dados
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
A CLI verifica a revisão, a árvore de trabalho e o manifesto antes e depois
do ensaio. O registro permite bloquear uma família antes da primeira tentativa
sem atribuir duração artificial. Fazemos verificações de integridade e chaves
estrangeiras em SQLite. Erros recebem o nome da exceção, sem texto bruto
das perguntas ou dados do computador nos diagnósticos.

## Separação da aceitação automática e manual

A meta anterior de 10.000 casos automáticos mais 100 manuais foi
substituída pela orientação vigente do responsável em 18/12/2026:
priorizar os 100 testes manuais reais e regressões automatizadas pontuais,
sem quantidade mínima artificial. O manifesto e seus resultados históricos
permanecem para reprodução opcional. O ensaio de 10.000 mensagens com
provedor simulado foi separado da descoberta padrão da suíte; quando
explicitamente solicitado, execute
`python -m unittest scripts.acceptance.extended_robustness -v`.
Casos indisponíveis permanecem bloqueados ou não executados; não
substituí-los por resultados simulados se exigirem o modelo real.

## Corpus incremental SINAPSE

scripts/acceptance/sinapse_cases.py gera 2.500 perguntas distintas com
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
de conhecimentos é 2026-12-17. O adaptador chama `analyze_question` e
`sinapse.consult` no processo de teste. Recuperação de referências de Física
e Windows, conflitos, publicação, retorno a versões anteriores e validade
são exercitados nas famílias de integração e governança.
