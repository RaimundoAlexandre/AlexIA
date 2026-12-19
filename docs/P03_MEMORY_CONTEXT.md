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
