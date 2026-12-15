# YouTube Research Provider — AlexIA 0.4

## Objetivo

Consultar o vídeo mais recente encontrado na aba de vídeos de um canal do YouTube a partir de uma pergunta em linguagem natural, sem exigir que o usuário forneça o link e sem baixar o arquivo de mídia.

## Fluxo

1. O backend detecta uma pergunta sobre o último/mais recente vídeo.
2. Extrai o nome do canal da pergunta ou recupera um link já fornecido na conversa.
3. Consulta a pesquisa de canais do próprio YouTube.
4. Resolve o canal somente com correspondência exata ou muito próxima e única.
5. Consulta a aba pública /videos do canal.
6. Abre a página do vídeo candidato e confirma externalChannelId ou videoDetails.channelId.
7. Extrai publishDate ou uploadDate quando presente.
8. O backend monta a resposta diretamente. O modelo local não seleciona o resultado.

## Custos e recursos

- Não exige chave da YouTube Data API.
- Não consome a cota da API oficial.
- Não exige pacote Python adicional.
- Não exige browser, Selenium, Playwright, Deno ou yt-dlp.
- Faz somente requisições HTTP para páginas públicas e lê metadados; não baixa vídeo nem miniatura.
- O acesso à rede depende da disponibilidade e das regras do YouTube.

## Limitações

- A primeira versão cobre a aba /videos; Shorts e transmissões em abas separadas ainda não são incluídos na afirmação de último conteúdo publicado do canal.
- A ordem de /videos é fornecida pelo próprio YouTube. A página do vídeo é consultada para conferir o ID do canal e recuperar a data absoluta quando disponível.
- Se o YouTube não disponibilizar a data, a AlexIA informa essa ausência em vez de estimar a data a partir de um rótulo relativo.
- Se a identidade do canal for ambígua ou o ID do canal do vídeo divergir, a consulta é recusada.
- Os objetos ytInitialData e ytInitialPlayerResponse são estruturas internas, não contratos públicos. Alterações futuras podem exigir manutenção.

## Reutilização em API pública

backend/research/youtube_provider.py não depende de FastAPI nem da base SQLite. A função fetch_latest_video(reference) retorna um objeto de dados e pode ser reutilizada por outra aplicação.

Uma API pública futura deverá adicionar autenticação, rate limiting por usuário/chave, cache e deduplicação, limites de concorrência e timeout, monitoramento de bloqueios e mudanças de HTML, isolamento de dados e política de retenção.

Não disponibilizar o módulo diretamente na internet sem esses controles.
