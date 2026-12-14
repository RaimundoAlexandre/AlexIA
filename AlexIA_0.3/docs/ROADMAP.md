# Roteiro de desenvolvimento da AlexIA

## 0.2 — concluída e testada pelo usuário
- Interface web responsiva.
- API FastAPI.
- Histórico SQLite.
- Preferências de modo e provedor.
- Resposta demonstrativa identificada.

## 0.3 — integração inicial com IA local
- llama.cpp como servidor local.
- Qwen3 8B GGUF Q4_K_M.
- Instalador separado para runtime, DLLs CUDA e modelo.
- Download retomável e verificação SHA-256.
- Inicialização sob demanda e encerramento controlado.
- Perfil ajustável de GPU, contexto e CPU.
- Modo de demonstração mantido como alternativa.

## Próximas etapas
- Testar a execução real no computador do usuário.
- Ajustar camadas GPU, contexto e threads.
- Ampliar compatibilidade para CPU, Vulkan, AMD e outros sistemas.
- Melhorar streaming, cancelamento e telemetria.
- Implementar seleção e gerenciamento de múltiplos modelos.
- Implementar provedores online com consentimento específico.
- Criar memória configurável, pesquisa web e ferramentas autorizadas.
- Desenvolver atualizações incrementais com aprovação, backup e rollback.
- Preparar publicação pública e gratuita com revisão de licenças.
