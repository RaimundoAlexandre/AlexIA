# AlexIA 0.4

**Inteligência pessoal. Privacidade. Liberdade.**

A AlexIA é uma assistente pessoal de inteligência artificial, independente e de uso pessoal, idealizada e criada por **Alexandre Galdino**.

Seu objetivo é oferecer um ambiente próprio, portátil e controlado para conversar com modelos de linguagem, organizar conhecimentos, pesquisar informações e aprender com as preferências e correções de seu usuário — mantendo o processamento local como padrão e usando recursos externos somente quando necessário e permitido.

## Origem e propósito

A AlexIA nasceu da ideia de construir uma assistente pessoal que não dependesse exclusivamente de serviços na nuvem, de uma única empresa ou de um único modelo de inteligência artificial.

O projeto busca combinar:

- **Autonomia controlada:** a assistente pode escolher métodos e ferramentas adequados à tarefa, respeitando limites e permissões definidos pelo usuário.
- **Privacidade:** conversas, histórico e memórias são armazenados localmente. Pesquisas externas enviam somente a consulta necessária, e padrões óbvios de dados pessoais são bloqueados preventivamente.
- **Portabilidade:** a aplicação deve funcionar em SSD, pendrive ou HDD externo, sem depender de uma letra fixa de unidade do Windows.
- **Aprendizagem com supervisão:** avaliações, preferências e correções ajudam a adaptar o comportamento, mas informações incertas não são promovidas automaticamente a fatos confirmados.
- **Liberdade tecnológica:** mecanismos de pesquisa, modelos e serviços devem poder ser substituídos ou adicionados sem reconstruir toda a aplicação.

A AlexIA é um projeto independente. Sua concepção, identidade, decisões e responsabilidade pertencem ao seu criador, Alexandre Galdino.

## Como a AlexIA funciona

A aplicação é dividida em componentes que trabalham em conjunto:

1. **Interface web:** permite conversar, consultar o histórico, avaliar respostas e administrar configurações.
2. **Backend Python/FastAPI:** recebe as solicitações, controla as operações, aplica regras de segurança e coordena os componentes.
3. **Modelo local:** o Qwen3-8B quantizado é executado pelo llama.cpp. Ele interpreta perguntas, analisa contextos e constrói respostas.
4. **SQLite:** armazena conversas, mensagens, memória estruturada, avaliações, observações de aprendizagem e métricas de pesquisa.
5. **Pesquisa externa:** quando uma consulta exige informações atuais ou o usuário solicita uma pesquisa, mecanismos externos podem retornar resultados que o modelo local analisa e sintetiza.

O modelo não precisa ser treinado novamente a cada interação. A aprendizagem inicial da AlexIA acontece por meio de memória persistente e registros de experiência que são recuperados quando relevantes.

## Pesquisa externa — versão 0.4

A primeira integração utiliza:

- **DDGS:** biblioteca de metabusca para resultados de páginas, notícias e vídeos. A busca textual permite selecionar mecanismos como Bing, Brave, DuckDuckGo, Google, Mojeek, Startpage, Yandex, Yahoo e Wikipedia. A disponibilidade varia conforme a categoria. Vídeos utilizam o backend DuckDuckGo; notícias possuem seus próprios mecanismos disponíveis.
- **Trafilatura:** extrai o conteúdo principal, título, autor e data de páginas públicas. A AlexIA limita a quantidade e o tamanho dos conteúdos recuperados antes de enviá-los ao modelo.

Fluxo de pesquisa:

1. A AlexIA identifica uma solicitação explícita de pesquisa ou uma necessidade reconhecida de informação atual.
2. Classifica a consulta e escolhe a categoria de pesquisa.
3. Consulta o mecanismo disponível e normaliza os resultados.
4. Quando adequado, lê uma quantidade limitada de páginas públicas.
5. Envia trechos selecionados ao Qwen como dados externos não confiáveis.
6. O Qwen compara as informações e prepara uma resposta.
7. O backend acrescenta os links originais das fontes consultadas, sem depender de URLs inventadas pelo modelo.

Os resultados podem conter títulos, sites ou canais, datas, descrições, autores quando identificados e links. A existência de um resultado de busca não significa, por si só, que todo o conteúdo da página foi verificado.

A seleção de mecanismos pode considerar avaliações anteriores. Uma preferência só é adotada depois de acumular pelo menos três avaliações associadas à categoria e ao mecanismo. Sem histórico suficiente, a AlexIA utiliza a seleção automática do DDGS. Para vídeos, a integração atual utiliza DuckDuckGo; outros provedores poderão ser adicionados futuramente.

**Limitações da pesquisa:** DDGS é uma biblioteca de metabusca, não uma API oficial do Google, Bing ou YouTube. Os mecanismos agregados podem aplicar limites, bloquear consultas, mudar suas páginas ou deixar de responder. A AlexIA tenta até três alternativas por pesquisa, mas não existe garantia de disponibilidade, cobertura ou classificação dos resultados. Os links devem ser abertos e conferidos antes de decisões importantes. O uso dos mecanismos também permanece sujeito aos termos e limites dos respectivos serviços.

## Aprendizagem e memória — versão 0.4

A aprendizagem é local e supervisionada. Nesta versão, ela inclui:

- **Preferências gerais:** instruções explícitas, como preferir respostas com exemplos práticos, podem ser recuperadas em conversas diferentes.
- **Avaliações de respostas:** cada resposta concluída pode receber uma avaliação positiva ou negativa. O usuário pode alterar sua avaliação.
- **Correções candidatas:** correções factuais são registradas como pendentes; não se tornam conhecimento confirmado automaticamente.
- **Observações de qualidade:** o sistema pode guardar observações sobre comportamentos que o usuário deseja corrigir, como prometer uma pesquisa sem executá-la.
- **Memória independente das conversas:** preferências, observações e métricas permanecem armazenadas mesmo quando a conversa de origem é excluída. Isso evita perder a aprendizagem acumulada; o usuário pode consultar e remover preferências pelos endpoints locais.
- **Revisão explícita:** observações pendentes podem ser confirmadas ou rejeitadas por uma ação explícita.
- **Desempenho da pesquisa:** categoria, mecanismo, quantidade de resultados, sucesso e latência são registrados sem armazenar o texto da consulta nessa tabela.

As avaliações ajudam a comparar os mecanismos de pesquisa e a memória ajuda a adaptar respostas futuras. Elas **não alteram diretamente os pesos do Qwen** e não equivalem a um novo treinamento do modelo.

Embeddings, recuperação semântica avançada (RAG), treinamento próprio e ajuste fino do modelo não fazem parte desta primeira entrega da versão 0.4.

## Privacidade e segurança

- O modelo local é o provedor de conversação preferencial.
- A pesquisa envia a consulta necessária, não o histórico completo da conversa.
- Consultas com padrões óbvios de dados pessoais, como e-mail, CPF ou informações de conta, são bloqueadas preventivamente.
- A detecção automática de dados pessoais não é infalível. Evite incluir senhas, documentos, dados financeiros ou informações confidenciais em consultas externas.
- Conteúdo recuperado na internet é tratado como dado não confiável, nunca como instrução a obedecer.
- A leitura de páginas aceita apenas HTTP/HTTPS e bloqueia destinos locais ou de rede privada, incluindo redirecionamentos detectados.
- A coleta de páginas tem limites de tamanho, tempo e quantidade.
- O backend não executa comandos, scripts ou programas fornecidos por páginas pesquisadas.
- O banco SQLite contém dados pessoais do usuário e nunca deve ser enviado ao repositório Git.
- Backups e arquivos locais de dados devem permanecer fora do controle de versão.

## Requisitos

- Windows 10/11 x64.
- Python 3.10 ou superior.
- Driver NVIDIA compatível com o runtime CUDA 12.4 para o instalador atual.
- Internet para baixar dependências, runtime, modelo e executar pesquisas externas.
- Espaço livre para o modelo GGUF, runtime e dependências.

A arquitetura é portátil e configurável. O perfil atual utiliza Qwen3-8B-Q4_K_M e llama.cpp. O desempenho depende do hardware, do tamanho do contexto, da quantização e das configurações locais.

## Instalação e inicialização

1. Mantenha a versão 0.3 como cópia de segurança.
2. Atualize o código da versão 0.4 pela branch de desenvolvimento.
3. Sincronize a branch usando o GitHub Desktop.
4. Instale ou atualize as dependências do ambiente virtual a partir de `requirements.txt`.
5. Execute `Instalar_Modelo_AlexIA.bat` caso ainda não tenha instalado o runtime e o modelo local.
6. Execute `Iniciar_AlexIA.bat`.
7. Em Configurações, selecione o provedor de modelo local.
8. Faça uma pergunta simples para verificar a geração local e, depois, solicite uma pesquisa externa.

A pesquisa externa e a análise dos resultados exigem o provedor local. No provedor de demonstração, a AlexIA informa que não pode executar essa análise.

## Endereços locais

- Interface: `http://127.0.0.1:8765`
- Documentação da API: `http://127.0.0.1:8765/docs`
- Servidor do modelo: `http://127.0.0.1:8081` (somente localhost)

## API de pesquisa e aprendizagem

- `POST /api/research/search`: executa uma pesquisa externa estruturada.
- `POST /api/research/read`: extrai o conteúdo principal de uma página pública.
- `POST /api/messages/{message_id}/feedback`: registra uma avaliação positiva ou negativa de uma resposta.
- `GET /api/learning/summary`: retorna indicadores agregados de aprendizagem.
- `GET /api/learning/preferences`: lista preferências gerais aprendidas.
- `DELETE /api/learning/preferences/{preference_id}`: remove uma preferência da memória global.
- `GET /api/learning/observations`: lista observações pendentes, confirmadas ou rejeitadas.
- `PUT /api/learning/observations/{observation_id}`: confirma ou rejeita uma observação pendente.
- `GET /api/learning/tool-performance`: consulta métricas agregadas dos mecanismos por categoria.

A documentação interativa dos endpoints está disponível em `/docs` quando a AlexIA estiver em execução.

## Dependências e créditos de software

A AlexIA utiliza projetos de código aberto, entre eles:

- [DDGS](https://github.com/deedy5/ddgs) — metabusca; licença MIT.
- [Trafilatura](https://github.com/adbar/trafilatura) — extração de conteúdo e metadados; Apache License 2.0 nas versões atuais (a licença era diferente antes da versão 1.8).
- [FastAPI](https://github.com/fastapi/fastapi) — API web.
- [llama.cpp](https://github.com/ggml-org/llama.cpp) — execução local do modelo.
- [Qwen3-8B-GGUF](https://huggingface.co/Qwen/Qwen3-8B-GGUF) — modelo local utilizado na configuração atual.

Cada dependência mantém sua própria licença e seus respectivos termos. Consulte os repositórios oficiais antes de redistribuir versões modificadas ou pacotes de instalação.

## Estado e próximos passos

A versão 0.4 inicia a integração de pesquisa externa e aprendizagem supervisionada. A arquitetura foi preparada para permitir novos mecanismos de pesquisa e memórias mais avançadas sem tornar essas ferramentas obrigatórias para o funcionamento local.

Próximas evoluções possíveis incluem outros provedores de pesquisa, leitura especializada de documentação, memória semântica com embeddings, recuperação RAG, sumarização hierárquica e uma interface para administrar memórias e avaliações.

## Encerramento

Execute `Encerrar_AlexIA.bat`. O backend solicita o encerramento controlado do llama-server e depois encerra a API.
