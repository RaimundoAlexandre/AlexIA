# Diagnóstico da CI — 17/12/2026

Base da aplicação: 2ec4a90a77b0010a8894dd27b07c846c191f4c6d. Repositório privado, ativo, permissões administrativas informadas pela API. Árvore completa: 158 arquivos versionados, 95 Python, 34 arquivos Python sob tests; nenhum .gguf, .sqlite3, .env, .exe ou venv encontrado nessa árvore. Isso não equivale a auditoria de segredos ou de todo o código.

## Bloqueio de execução hospedada

- Último sucesso retornado pela consulta de runs com status=success: 50066243481 (17/12/2026 13:40:08 UTC).
- 50105950920: Windows e Linux falharam em 2 s, runner_id=0, steps=[].
- 50103014386: oito jobs falharam antes de atribuição de runner.
- 50103818609, tentativa 3: job 154530944553, iniciado 17:45:30 UTC, concluído 17:45:32 UTC, runner_id=0, steps=[], failure. Workflow diagnóstico não usa checkout, dependências, ações externas nem código da AlexIA.
- Consulta de logs de duas execuções retornou 404 BlobNotFound.
- A API de consulta disponível não permite acessar permissões detalhadas de Actions, runners, faturamento ou anotações do check. Não é possível determinar a causa específica sem esses dados. Não alterar orçamento, visibilidade ou pagamento sem autorização. Não repetir indiscriminadamente as execuções.

A documentação oficial https://docs.github.com/en/actions/how-tos/troubleshoot-workflows descreve bloqueios de cobrança e configuração de disparo. Ver https://github.com/settings/billing e https://github.com/RaimundoAlexandre/AlexIA/settings/actions. Se o saldo e as políticas estiverem corretos, encaminhar os IDs ao suporte GitHub.

## Problemas adicionais da configuração

A lista fixa de branches não incluía o executor nem as implementações mais recentes. A configuração revisada aceita mudanças de código em feature/**, fix/** e refactor/**, evita disparos exclusivamente documentais e cancela execuções superadas na mesma branch. Linux executa a suíte completa; Windows, benchmarks e Chromium são preservados para master, PR ou execução manual completa. WASI continua opcional. Nenhuma chave, modelo ou dependência opcional nova é exigida no teste comum. A alteração de triggers não resolve a falha de provisionamento. A opção manual depende de reconhecimento do workflow pela branch padrão.

## Validação local e pontos a tratar antes de release

Com a AlexIA fechada, execute na raiz: .\.venv\Scripts\python.exe -m unittest discover -s tests -v. A suíte integral atual não foi executada nesta auditoria. O modelo real não é necessário à suíte de regressão; testes manuais de qualidade são separados. O laboratório WASI foi aprovado pelo usuário (10/10) mas não constitui certificação de isolamento para código arbitrário. O executor ainda depende de venv e opt-in; a portabilidade não está concluída. O atualizador e iniciador permanecem experimentais: validar recuperação de falha e build Windows, inclusive impedimento de abertura por BAT durante manutenção. A declaração de dependências de pyproject.toml não inclui pyflakes, presente em requirements.txt; a CI instala requirements.txt, portanto isso não explica o bloqueio atual. Não substituir a master nem considerar os checks aprovados sem execução real.

## Evidências e links

https://github.com/RaimundoAlexandre/AlexIA/actions/runs/50103818609
https://github.com/RaimundoAlexandre/AlexIA/actions/runs/50105950920
https://github.com/RaimundoAlexandre/AlexIA/actions/runs/50103014386
https://docs.github.com/en/actions/concepts/billing-and-usage
https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency
