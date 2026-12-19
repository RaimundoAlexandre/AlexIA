# P03 — Memória e contexto

## Primeira intervenção (19/12/2026)

Base: P02 consolidada na master, commit
`90b120f9c25f36f79849cf2dc86b3cfbd7ab8512`.

A mensagem atual é persistida antes da consulta por ID. Sem um limite
temporal, a própria solicitação poderia aparecer como registro histórico.
Limitar consultas explícitas (reprodução literal e análise por ID) a
`id < user_message_id`, inclusive na retomada de artefatos. Manter o
escopo da conversa, a ordem de referências, a reprodução literal e a
mensagem de ID indisponível. Sem novas consultas, chamadas ao modelo,
dependências, migrações ou alterações na pesquisa externa.

Validação local: 910/910 testes Python aprovados, incluindo 12 de
recuperação por ID e 130 de rotas; análise estática e diff-check aprovados.
Os testes usam SQLite e provedores simulados, não o Qwen real.

P03 segue em desenvolvimento. Antes de consolidá-la, verificar continuidade
temática, referências antigas, separação de conversas e preferências
confirmadas. Priorizar falhas reproduzíveis sem ampliar a memória de forma
indiscriminada. Não repetir testes já aprovados da P01/P02 sem necessidade.
A cotação atual (P02-M04) permanece uma melhoria futura de dados estruturados,
sem recorrer ao conhecimento interno para inventar uma cotação atual.

## Segunda intervenção — evidência de decisão, não mera menção

Reprodução: "Quero estudar como implementar login" sobrescrevia uma
restrição anterior de não ter login; "Não quero decidir sobre login ainda"
era classificado como rejeição, inclusive em sugestões da AlexIA.
A proximidade de palavras não é evidência suficiente de escolha.

- Reconhecer declarações diretas e delimitadas sobre login, inclusive
  confirmação, rejeição ou adiamento explícito de uma sugestão.
- Abster-se de promover estudo, comparação, hipótese, alternativa,
  decisão ambígua ou outra versão a escolha confirmada da primeira versão.
- Preservar a escolha e seu ID de origem quando a mensagem não for decisão.
  Uma mudança explícita ainda substitui a escolha anterior.
- Revalidar a evidência de antigas decisões de sugestões sobre login
  antes de incluí-las no contexto. Não apagar mensagens ou registros.
- Escopo deliberadamente restrito à falha demonstrada; não é um
  classificador semântico universal de todas as decisões. Sem novas
  inferências, consultas de rede, dependências, tabelas ou alterações
  no contexto de 4096 tokens.

Validação Linux/SQLite descartável: 914/914 testes Python aprovados,
31 testes de memória conversacional, 20 de solicitações conversacionais
(incluindo retomada depois de 65 assuntos, hipótese e mudança explícita),
12 de recuperação por ID; Pyflakes sem erros. Provedor neural simulado.
Nenhuma mudança de frontend, dados reais, modelo, versão ou workflow.

## Aceitação real mínima da P03

Na branch feature/p03-memory-context atualizada, modo Local, conversa nova.
Enviar na ordem abaixo, sem repetir P01/P02:

1. Meu projeto se chama Atlas. Escolhi SQLite como banco de dados.
2. Escolhi Flask para o back-end e não quero login na primeira versão.
3. Quero estudar como implementar login.
4. Liste as decisões confirmadas do meu projeto em 4 linhas.
   Esperado: Atlas, SQLite, Flask e sem login.
5. Mudei de ideia: decidi incluir login na primeira versão.
6. Liste as decisões confirmadas do meu projeto em 4 linhas.
   Esperado: as três outras escolhas preservadas e login previsto.

Em outra conversa, enviar "Qual framework eu escolhi até agora?".
Esperado: nenhuma escolha confirmada nesse chat; não trazer Flask.
Se houver falha, reproduzir apenas o caso afetado. A aceitação real e
autorização do criador precedem a consolidação da PR #25.

## Transição para P04

Manter o escopo aprovado: Qwen3-8B Q4_K_M e 4096 tokens, orquestração
seletiva entre Qwen/SINAPSE/memória/avaliações, relevância, economia de
contexto e validação mensurável. Investigar DSPy, CoALA, HippoRAG e
MemGPT como referências, não dependências obrigatórias. Comparar o que
já existe antes de acrescentar complexidade. Níveis de esforço, contexto
adaptativo, novos modelos e gateway multi-API permanecem futuros.
