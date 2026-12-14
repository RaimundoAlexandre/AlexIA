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
- Recuperação explícita de mensagens por `#ID`, restrita à conversa atual; reprodução literal diretamente do SQLite e envio ao modelo somente para análise, resumo ou comparação.
- Proteção contra respostas interrompidas: uma nova tentativa após `finish_reason=length` e recusa de persistência se a geração continuar incompleta.
- Renderização segura de Markdown.
- Monitoramento de CPU, RAM, GPU e VRAM com cache compartilhado.
- Meta flexível de reserva de 20% para recursos do sistema.

## Próximas etapas
- Auditoria de segurança, concorrência e integridade de dados (base concluída; revisões contínuas conforme novos recursos).
- Processamento incremental e mais generalista da memória.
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
