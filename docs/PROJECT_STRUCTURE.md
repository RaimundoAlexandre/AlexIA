# Estrutura e manutenção da AlexIA

## Distribuição e desenvolvimento

| Caminho | Situação | Finalidade |
| --- | --- | --- |
| `Iniciar_AlexIA.bat`, `Encerrar_AlexIA.bat`, `Instalar_Modelo_AlexIA.bat`, `Preparar_Modo_Offline.bat` | Operacional | Entrada, encerramento, instalação e preparação portátil |
| `backend/`, `frontend/` | Operacional | Serviço local, interface, memória, pesquisa e execução |
| `Configuracoes/`, `Modelos/`, `Aplicativo/` | Operacional/local | Configuração, modelo e componentes do runtime; o pacote Pyodide versionado é necessário ao console Python offline |
| `data/`, `Logs/`, `Update/` | Dados locais | Banco, índices, documentos, logs e atualizações; os marcadores vazios versionados mantêm a estrutura |
| `scripts/` | Operacional e manutenção | Início, migração, instalação, recuperação, validação e benchmarks |
| `scripts/acceptance/` | Desenvolvimento, opcional | Manifesto histórico, registro, corpus e ensaios de aceitação/robustez |
| `tests/` | Desenvolvimento | Regressões locais descobertas pela suíte padrão |
| `docs/`, `docs/archive/` | Documentação | Guias atuais e registros históricos |
| `experiments/archive/` | Arquivo histórico | Experimento AppContainer retirado do pipeline e preservado para rastreabilidade |

## Testes e prioridade atual

Execute da raiz, com a AlexIA fechada, em uma cópia descartável e com as dependências já instaladas:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
node --check frontend/assets/app.js
node --test tests/test_reply_recovery.js tests/test_model_identity_render.js
```

A meta fixa de 10.000 testes automáticos foi cancelada. O teste de carga de
10.000 mensagens com modelo simulado não pertence mais à descoberta padrão,
nem ao comando habitual da CI. Para uma investigação explícita que necessite
reproduzir esse ensaio, o código continua disponível no pacote de aceitação:

```powershell
.\.venv\Scripts\python.exe -m unittest scripts.acceptance.extended_robustness -v
```

O manifesto separado de 10.000 cenários também foi preservado; consulte o
[protocolo histórico](COGNITIVE_ACCEPTANCE.md). Nenhum desses ensaios
substitui os 100 testes manuais nem comprova por si só a qualidade do modelo real.

## Limpeza conservadora

- Não apague o banco SQLite, documentos, logs, backups, chaves no `.env`,
  modelos GGUF, arquivos de configuração, ambientes virtuais, caches de
  instalação ou runtime para "limpar" a distribuição.
- O conteúdo local das pastas Pending, Approved e Applied de atualizações
  deixa de ser candidato ao versionamento. As pastas e seus marcadores
  continuam existindo. A regra do Git não apaga nenhum arquivo.
- A migração da antiga pasta versionada ainda é chamada pelos iniciadores;
  scripts de encerramento, recuperação e compatibilidade WASI permanecem.
  O WASI anterior ainda tem caminhos ativos de API e inicialização; as
  ferramentas Monty/WASI/Job Object continuam referenciadas por workflows.
- O experimento AppContainer foi movido, sem modificar seu código, para
  `experiments/archive/appcontainer_lab.cpp`; não foi integrado ao produto.
- Os auxiliares de aceitação (ledger, casos SINAPSE e robustez) foram agrupados
  no pacote existente. Os imports internos e os testes específicos foram
  atualizados. O comando oficial opcional `python -m scripts.acceptance`
  permanece no mesmo lugar.
- O placeholder vazio `.claude/.gitkeep` não continha configuração nem tinha
  referências. Apenas ele foi removido em definitivo nesta revisão; arquivos
  locais de configuração do desenvolvedor não são apagados.
- O histórico minucioso das pesquisas de aviação e das citações foi separado
  do README de instalação, no [arquivo histórico](archive/RESEARCH_AVIATION_HISTORY.md).
- A dependência Pyflakes, usada na validação estática e no bootstrap, já
  constava de `requirements.txt`; foi sincronizada com `pyproject.toml`.
  Não há alteração de versão, dependência nova para o runtime habitual nem
  troca do arquivo de requisitos usado para a preparação offline.

Uma limpeza física de ambientes, caches ou backups locais requer inventário
no computador do proprietário e validação de que não contêm dados exclusivos.
Esta reorganização não introduz exclusões automáticas, migrações ou mudanças
nos workflows.

## Registro da auditoria inicial — 18/12/2026

Base remota: `18b472d7f35c116a18c7af94db2cd5bc25d348df`
(PR #19). Os 219 arquivos versionados da base foram reconstruídos em
uma cópia isolada, com hashes de blob conferidos individualmente.
O backend, frontend, requisitos de instalação, arquivos de inicialização,
workflows, configurações e componentes do runtime não tiveram seu
conteúdo alterado.

Validação comparativa no mesmo ambiente Python 3.12 com Pyflakes 4.1.0:
861 testes selecionados na base (excluído apenas o ensaio histórico de
10.000 mensagens), 860 aprovados e uma falha de expectativa antiga no
caso 72 de `test_quality_corpus.py`. Esse caso ainda exigia geração neural
para a identificação do modelo, embora a revisão já tivesse implementado
uma consulta direta ao status local. O teste atualizado exige resposta
direta, confirma o identificador com sublinhados e verifica que a resposta
não expõe o caminho não solicitado. O estado do modelo é simulado, sem
GGUF real. Na candidata, os 861 testes da descoberta habitual passaram;
9 testes Node de recuperação e renderização literal também passaram.
O ensaio histórico continua descobrível pelo comando explícito, mas não
foi executado. Nenhum teste manual no Windows, execução Qwen real ou
navegador completo foi realizado nesta auditoria.
