# Atualização incremental offline (experimental)

Use somente pacotes preparados por uma fonte confiável, com SHA-256 recebido por um canal autenticado independente do ZIP. O hash não substitui assinatura, proteção contra congelamento de versões ou distribuição segura; TUF (https://theupdateframework.io/docs/security/) é referência para a evolução. Não há download automático, migração de dados, execução de scripts do pacote ou remoção de arquivos pelo pacote.

Formato: ZIP com manifest.json (format: 1, from/to: versão X.Y.Z, files: lista de path, before [SHA-256 original ou null para novo], sha256 [conteúdo novo]). Cada arquivo está em files/<path>. Inclua pyproject.toml com a nova versão. Apenas pastas de código já existentes, arquivos permitidos e requisitos; sem links, caminhos absolutos, dados, modelos, runtime ou preferências. Limite de 128 arquivos e 32 MiB.

Com a AlexIA fechada, mantenha-a fechada durante toda a operação:
- python scripts/update_package.py verify Update/Pending/pacote.zip --sha256 HASH
- python scripts/update_package.py apply Update/Pending/pacote.zip --sha256 HASH --approve
- python scripts/update_package.py rollback ID_DO_BACKUP --approve

Backup e diário ficam em Update/Backups. Cada substituição é individual; não existe atomicidade da instalação inteira. Em interrupção abrupta não abra a AlexIA. Confirme que nenhum atualizador está ativo e remova somente a pasta vazia .maintenance.lock antes de restaurar pelo ID. Não altere os backups manualmente. Não aplique pacotes reais antes de validar em instalação descartável no Windows; a ferramenta não certifica ausência de processos externos ou mudanças concorrentes, não protege contra adulteração local privilegiada e não substitui um atualizador assinado de distribuição pública.
