# AlexIA 0.2 — Interface e backend

**Inteligência pessoal. Privacidade. Liberdade.**

Esta versão contém uma interface web, API local FastAPI e banco SQLite para o histórico de conversas.

> **Importante:** as respostas ainda são demonstrativas. Nenhum modelo de IA está conectado nesta versão. A interface informa isso claramente e as mensagens não são enviadas a serviços externos.

## Requisitos
- Windows 10/11.
- Python 3.10 ou superior instalado e disponível no PATH.
- Internet na primeira execução para instalar as bibliotecas.

## Iniciar
1. Extraia a pasta `AlexIA_0.2` no SSD externo, HD ou pendrive.
2. Execute `Iniciar_AlexIA.bat`.
3. Na primeira execução, será criada a `.venv` e as dependências serão instaladas.
4. O navegador abrirá em `http://127.0.0.1:8765`.

## Encerrar
Execute `Encerrar_AlexIA.bat`.

## Portabilidade
Os caminhos são calculados a partir da pasta do projeto; não há letra de unidade fixa. Ao mover o projeto para outro computador/unidade, apague a pasta `.venv` antes de iniciar para que seja recriada no novo local. O histórico fica em `data/alexia.sqlite3`. Faça cópia da pasta `data` antes de alterações importantes.

Esta versão ainda requer Python instalado no computador. Um runtime próprio e portátil será uma etapa futura.

## Funcionalidades desta versão
- Interface web responsiva em tema escuro.
- Criar, listar, abrir e excluir conversas.
- Enviar mensagens e receber resposta demonstrativa.
- Histórico persistido em SQLite.
- Preferências de modo local/híbrido e provedor.
- API escutando somente em `127.0.0.1`.
- Documentação da API em `http://127.0.0.1:8765/docs`.

## Ainda não conectado
Modelo local llama.cpp/GGUF, OpenAI, Gemini, Claude, pesquisa web, memória semântica, ferramentas e autoaperfeiçoamento. As opções de provedor e modo são apenas preferências nesta versão. Não insira chaves de API.

## Rotas
`GET /api/health`, `GET /api/config`, `PUT /api/config`,
`GET /api/conversations`, `POST /api/conversations`,
`GET /api/conversations/{id}`, `DELETE /api/conversations/{id}`,
`POST /api/conversations/{id}/messages`.

## Segurança
O servidor aceita somente conexões locais (`127.0.0.1`). Não exponha a porta 8765 à internet.
