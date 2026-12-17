# Iniciador Windows experimental

A aplicação continua usando Python e o servidor local existentes. O iniciador .NET 10 é uma camada pequena de orquestração: encontra a raiz pela localização do executável, preserva a migração, preparação offline e o encerramento do BAT existente. Não exige elevação. O SDK é necessário somente para compilar; o publish self-contained incorpora o runtime .NET no binário e pode acrescentar dezenas de MB e extração em pasta temporária. Medir o tamanho e o tempo real antes de distribuir.

Em Windows x64, com SDK .NET 10 instalado, execute na raiz:

    powershell -NoProfile -File scripts/build_windows_launcher.ps1

O arquivo AlexIA.exe é criado na raiz e recebe hash SHA-256. Execute AlexIA.exe ou AlexIA.exe --offline. O BAT original permanece fallback; nenhum script de uso atual foi removido. Testar em cópia movida para outro volume e caminho com espaços, modo offline, erro de Python ausente, reutilização da instância e encerramento. O executável não foi compilado nesta etapa e não está versionado. A identidade visual final (ícone) e eventual assinatura do executável ficam pendentes.

Referência: https://learn.microsoft.com/en-us/dotnet/core/deploying/single-file/
