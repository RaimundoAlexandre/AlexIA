# YouTube Research Provider — AlexIA 0.4

## Objetivo

Consultar metadados públicos de canais e vídeos do YouTube a partir de perguntas em linguagem natural, sem exigir link quando o usuário informa o nome do canal e sem baixar arquivos de mídia.

O módulo fica independente do FastAPI e do modelo local para permitir reutilização futura em uma API pública.

## Intenções diferentes

A AlexIA distingue perguntas conversacionais de pedidos de pesquisa:

| Exemplo de pergunta | Comportamento esperado |
| --- | --- |
| "Você conhece o canal Ei Nerd?" | Conversa normal. Não inicia pesquisa externa apenas por essa pergunta. |
| "Consegue pesquisar o canal Alexandre Galdino no YT?" | Pesquisa e identifica o canal no YouTube. |
| "Qual foi o último vídeo do canal Alexandre Galdino?" | Identifica o canal e verifica o vídeo mais recente encontrado na aba /videos. |
| "Encontre vídeos sobre Python" | Pesquisa vídeos por assunto, sem tratar o assunto como nome de canal. |

Perguntas conversacionais devem receber respostas breves e naturais quando o modelo já possuir conhecimento confiável. O modelo não deve inventar descrição, apresentador, contagem de inscritos, URL oficial ou fatos atuais. Um link só deve ser incluído quando houver segurança sobre o endereço. Quando a identidade não for conhecida, deve reconhecer a incerteza em vez de fingir familiaridade.

Para perguntas como "Você conhece o canal Alexandre Galdino?", o provedor local acrescenta uma orientação curta e condicional ao prompt: só confirmar familiaridade ou descrever o canal quando houver evidência confiável. Um link fornecido pelo usuário pode confirmar a identidade do canal, mas não comprova o nicho, o apresentador ou os temas publicados. Sem base suficiente, a resposta deve admitir a incerteza e oferecer pesquisa. Essa orientação não é adicionada às perguntas comuns, nem às solicitações explícitas de pesquisa.

## Fluxo de pesquisa de canal

1. O backend detecta um pedido explícito de pesquisa de canal.
2. Extrai o nome do canal ou recupera uma referência fornecida pelo usuário no histórico da conversa.
3. Consulta a pesquisa de canais do próprio YouTube.
4. Resolve a identidade somente quando há correspondência exata ou suficientemente próxima e única.
5. Se houver mais de um candidato, apresenta os nomes e links disponíveis e pede ao usuário que escolha.
6. Consulta a página pública /about do canal para obter uma descrição, quando disponível.
7. Confirma que a página consultada corresponde ao ID do canal identificado.
8. O backend apresenta apenas os metadados obtidos. Não preenche dados ausentes por suposição.

O link escolhido pelo usuário pode ser reutilizado em mensagens posteriores da mesma conversa quando a pergunta se referir a "esse canal", "meu canal" ou expressões equivalentes reconhecidas pelo extrator de referência.

## Fluxo do vídeo mais recente

1. O backend detecta um pedido sobre o último/mais recente vídeo.
2. Extrai o nome do canal ou recupera um link fornecido anteriormente na conversa.
3. Resolve o canal pela pesquisa do próprio YouTube.
4. Consulta a aba pública /videos do canal.
5. Abre a página do vídeo candidato e confirma externalChannelId ou videoDetails.channelId.
6. Extrai publishDate ou uploadDate quando disponível.
7. O backend monta a resposta diretamente. O modelo local não escolhe o resultado.

## Custos e recursos

- Não exige chave da YouTube Data API.
- Não consome a cota da API oficial.
- Não exige pacote Python adicional.
- Não exige browser, Selenium, Playwright, Deno ou yt-dlp.
- Faz requisições HTTP para páginas públicas e lê metadados; não baixa vídeo nem miniatura.
- O acesso à rede depende da disponibilidade e das regras do YouTube.

## Limitações e critérios de confiabilidade

- A primeira versão de vídeo cobre a aba /videos; Shorts e transmissões em abas separadas ainda não são incluídos na afirmação de último conteúdo publicado do canal.
- A ordem de /videos é fornecida pelo próprio YouTube. A página do vídeo é consultada para conferir o ID do canal e recuperar a data absoluta quando disponível.
- A página /about nem sempre apresenta descrição legível. Nesse caso, a AlexIA informa que a descrição não foi disponibilizada.
- A consulta de canal não fornece contagens atuais de inscritos, visualizações ou métricas privadas.
- Se o YouTube não disponibilizar a data do vídeo, a AlexIA informa essa ausência em vez de estimar uma data a partir de um rótulo relativo.
- Se a identidade do canal for ambígua, a consulta pede confirmação. Se o ID do canal do vídeo divergir, o vídeo é recusado.
- Os objetos ytInitialData e ytInitialPlayerResponse são estruturas internas, não contratos públicos. Alterações futuras podem exigir manutenção.
- Falhas no provedor do YouTube não devem ser preenchidas com resultados genéricos do DDGS apresentados como se pertencessem ao canal solicitado.

## Reutilização em API pública

backend/research/youtube_provider.py expõe fetch_channel_info(reference) e fetch_latest_video(reference), que retornam objetos de dados independentes da camada HTTP da aplicação.

Uma API pública futura deverá adicionar autenticação, rate limiting por usuário/chave, cache e deduplicação, limites de concorrência e timeout, monitoramento de bloqueios e mudanças de HTML, isolamento de dados e política de retenção.

Não disponibilizar o módulo diretamente na internet sem esses controles.
