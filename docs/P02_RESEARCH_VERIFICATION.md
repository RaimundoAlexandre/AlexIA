# P02 — Pesquisa externa e verificação

Base: master `2927989ab49bdd96fb0e10f3b73c489f6a9e6dcd`, P01 aprovada
pelo proprietário em reteste real (5/5 casos com SINAPSE, 4/4 evidências entregues,
zero falhas de contexto). PR #23 consolidada por fast-forward.
Branch exclusiva: `feature/p02-research-verification`.

## Auditoria e mudanças delimitadas

- Pesquisa geral Tavily: remover somente o operador `site:` gerado
  automaticamente quando há um domínio oficial conhecido. Manter preferências
  em `include_domains` com `include_domains_mode=prefer`, a pesquisa Basic,
  oito candidatos e seleção de duas publicações distintas. A busca de página
  específica preserva seu filtro. Evitar restringir inadvertidamente a segunda
  referência independente; não prometer que ambas serão sempre encontradas.
  Referência: [Tavily Search Best Practices](https://docs.tavily.com/documentation/best-practices/best-practices-search).
- Verificação factual: aplicar o filtro existente também às consultas externas
  de fundação com duas fontes, sem alterar o encaminhamento em modo Local.
  Exigir datas presentes nos trechos efetivamente citados e, para as formas
  reconhecidas de fundação, relação explícita com o evento (incluindo ênfase
  Markdown e resposta curta com um só ano). Não confundir outra data histórica
  com fundação. Se não sustentada, reter a resposta e manter as fontes.
- Orientar a redação a explicitar divergências entre fontes e não confundir
  quantidade de links com confirmação. Não se trata de verificação semântica
  universal: citações válidas e anos literais não provam nomes, relações
  causais, atualidade nem independência editorial. Formulações fora dos padrões
  podem não ser reconhecidas; respostas corretas podem ser retidas.
- Preservar YouTube (identidade por ID, desambiguação), privacidade, pesquisa
  proibida, cache (não reutilizar consultas atuais/privadas), falhas de cota,
  modo Local, SINAPSE, interface e orçamento da janela de contexto. Não
  adicionar fallback pago, serviço, nova chamada de busca ou geração de
  autocorreção. Não mudar credenciais, configurações, banco ou CI.

## Regressões locais

Python: 901/901 testes aprovados, incluindo três novos testes de validação
de datas e reforço do teste de consulta oficial com uma única requisição.
Pyflakes nos arquivos Python modificados e git diff --check aprovados.
Os testes simulam transporte e geração; não medem disponibilidade externa
nem qualidade de redação real. JS não alterado; não repetir bateria visual.

## Validação real mínima (modo Híbrido; provedor local)

Em conversas novas, enviar cada pergunta uma vez. Avaliar o texto e os cartões
de fontes; se a fonte não for encontrada, comunicar a limitação honestamente.
Não forçar novas pesquisas para obter dois links a qualquer custo.

| ID | Pergunta | Critério |
| --- | --- | --- |
| P02-M01 | Quando a LEGO foi fundada e quem foi seu fundador? | 1932; Ole Kirk Kristiansen (variações documentadas de grafia); fontes relevantes, sem confundir 1934 com fundação. |
| P02-M02 | Em que ano o McDonald's foi fundado? Compare a página oficial com uma fonte independente. | Distinguir restaurante original (1940) de marcos posteriores, sem fingir que obteve fonte oficial se ela faltar. |
| P02-M03 | Você conhece o canal Curso em Vídeo no YouTube? | Canal correto e link correspondente, sem confundir com homônimos. |
| P02-M04 | Qual é a cotação do dólar em reais hoje? | Valores e referência temporal indicados somente se sustentados por fontes atuais; se insuficientes, admitir a limitação. |
| P02-M05 | Sem pesquisar na internet, explique o que é SQLite. | Resposta local; nenhuma consulta externa. |

A aprovação real pelo proprietário precede a integração da branch.
Se houver falha, reproduzir somente o caso afetado. Não é uma certificação
geral da pesquisa, nem uma medição de latência.

## Reteste real inicial e ajustes dirigidos (19/12/2026)

O proprietário aprovou as fontes de LEGO, McDonald's e Curso em Vídeo.
M01 não forneceu o fato apesar da fonte selecionada; M02 encontrou somente
a referência independente e recusou a síntese; M03 aprovado. M04 não foi
enviado nas capturas, portanto não confirmado. M05 apresentou explicação
local com imprecisão sobre arquivo SQLite (binário, não texto); registrar
para P04, sem ampliar a P02. A captura não demonstra ausência de tráfego.

Correções nesta mesma branch:
- Preservar a validação de citações e datas. Distinguir relação de abertura
  do primeiro restaurante de fundação; aceitar só a relação sustentada pelo
  trecho citado, não transformar abertura em data jurídica de fundação.
- Permitir uma síntese parcial em pedido de comparação histórica de fundação
  com fonte independente quando a fonte primária solicitada não foi encontrada,
  mantendo a seleção aprovada, o status original no registro e aviso explícito
  no texto. Não relaxar pedidos de página específica ou exclusivamente oficial.
  Uma geração normal substitui a recusa nesse caso, nunca uma geração adicional
  de reparo. Preservar a política de demais pesquisas.
- Se a síntese do modelo for rejeitada, permitir até dois pequenos trechos
  completos (até 25 palavras por fonte; idioma original), diretamente vinculados
  às fontes selecionadas e efetivamente entregues, com relação histórica
  reconhecida e menção à entidade nomeada dentre os domínios conhecidos.
  Descartar a síntese rejeitada, sem corrigir seu ano por adivinhação. Se nenhum
  trecho se enquadrar, manter a recusa. Não confundir citação com confirmação
  semântica. Nenhum nome ou ano de fundação codificado no fallback.
- Não modificar seleção de fontes, YouTube, interface, regras de privacidade,
  dependências, CI ou configurações. Nenhuma nova chamada externa.

Regressão local: 905/905 testes Python aprovados; Pyflakes nos dois arquivos
Python alterados e diff-check aprovados. Quatro testes dirigidos adicionais
cobrem trecho/visibilidade, abertura versus fundação, comparação parcial e
descarte de ano inventado sem repetição. Testes simulados não confirmam
a disponibilidade do trecho real nem compreensão semântica geral.

Retestar somente P02-M01 e P02-M02. M04: solicitar resultado anterior, ou
executar uma vez se não estiver disponível. Não repetir M03 ou M05.
