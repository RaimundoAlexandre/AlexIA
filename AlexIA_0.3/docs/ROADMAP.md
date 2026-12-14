# Roteiro de desenvolvimento da AlexIA

## 0.2 — concluída e testada
- Interface web responsiva.
- API FastAPI.
- Histórico SQLite.
- Preferências de modo e provedor.
- Provedor de demonstração identificado.

## 0.3 — base local funcional
- llama.cpp como servidor local.
- Qwen3 8B GGUF Q4_K_M.
- Instalador separado para runtime, DLLs CUDA e modelo.
- Download retomável e verificação SHA-256 do modelo.
- Inicialização sob demanda e encerramento do servidor local.
- Configuração de GPU, contexto e CPU.
- Comportamento generalista e adaptativo.
- Memória estruturada por conversa, com origem, evidências e estados de aprovação.
- Busca no histórico e navegação até mensagens por ID.
- Renderização segura de Markdown.
- Monitoramento de CPU, RAM, GPU e VRAM com cache compartilhado.
- Meta flexível de reserva de 20% para recursos do sistema.

## Auditoria técnica — primeira etapa concluída
- Proteção contra exclusão de conversa durante geração e verificação no backend.
- Associação das respostas à conversa original mesmo durante navegação.
- Persistência protegida por transação SQLite e verificação da existência da conversa.
- Índice para consultas de mensagens por conversa.
- Validação de origem e Host em operações de alteração da API local.
- Encerramento do servidor com verificação da identidade do processo.
- 73 testes automatizados aprovados no Windows e três testes manuais aprovados.
- Alterações integradas à branch master pela PR #5.

## Otimização da memória — em validação
- Sincronização incremental por conversa com ponto de controle pelo ID da última mensagem processada.
- Reconstrução única da memória de conversas anteriores, sem exigir migração destrutiva.
- Processamento apenas das mensagens novas em cada interação.
- Preservação da origem, evidências e decisões sobre sugestões da AlexIA.
- Extração determinística de preferências, decisões, restrições e objetivos explícitos em diferentes assuntos.
- Declarações incertas e perguntas não são promovidas automaticamente a decisões.
- Priorização de declarações mais recentes quando registros explícitos entram em conflito.
- Testes para garantir que sugestões possam ser aprovadas em mensagens posteriores e que a extração geral respeite a evidência.
- Recuperação de mensagens antigas diretamente pelo ID, integrada ao contexto do modelo, permanece pendente para uma etapa posterior.

## Próximas etapas
- Generalizar a extração determinística para fatos e preferências sem ficar limitada a exemplos de um projeto específico.
- Medir o custo de processamento da memória antes e depois da otimização.
- Otimização de consultas SQLite e busca textual.
- Redução de chamadas repetidas de tokenização e melhor gestão do contexto.
- Benchmarks reproduzíveis de qualidade, latência e consumo.
- Streaming, cancelamento e continuação de respostas.
- Ajustes adaptativos de CPU, RAM, VRAM e armazenamento.
- Processamento de tarefas longas com checkpoints e recuperação.
- RAG, embeddings e indexação de documentos.
- Seleção e gerenciamento de múltiplos modelos.
- Pesquisa web e integrações externas somente quando gratuitas, com consentimento para dados privados.
- Ferramentas autorizadas e execução controlada.
- Atualizações incrementais com aprovação, backup e rollback.
- Recursos de voz, imagens e documentos.
- Ampliar compatibilidade para CPU, Vulkan, AMD e outros sistemas.
- Preparar publicação pública e gratuita com revisão de licenças.
