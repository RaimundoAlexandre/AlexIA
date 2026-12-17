# Integração contínua da AlexIA

## Reconfiguração experimental — 17/12/2026

Branch fix/ci-diagnostics, baseada na expansão Windows. Nenhum código de produção, requisito, modelo, histórico local ou configuração pessoal é alterado.

A CI anterior apresentou falhas sem etapas retornadas pela API e logs 404 BlobNotFound. Isso não comprova falha da infraestrutura nem do código. A nova configuração separa a verificação mínima do runner, suíte Linux, suíte Windows (Python 3.11 e 3.15), benchmarks, navegador e instalação offline. Os testes unitários direcionados do Windows são cobertos pela suíte completa. O laboratório WASI continua opcional.

Cada job de validação gera um resumo com o resultado de suas etapas e guarda relatórios de teste em artefatos por sete dias, quando o runner e o serviço de artefatos estiverem disponíveis. Não se publica o banco de dados, modelos, arquivos de configuração ou credenciais. A falha de upload de um relatório não mascara o código de saída do teste. O smoke test exige que o upload funcione. A execução mais recente de cada ref cancela execuções antigas ainda em andamento.

Diagnóstico: se nem o smoke executar, verificar permissões, uso/cotas, disponibilidade de runner e GitHub Actions. Se o smoke passar, verificar checkout, Python, dependências e depois a etapa específica. Se um job falhar antes da primeira etapa, não haverá resumo nem artefato desse job. A configuração não consegue corrigir falhas no serviço de logs do GitHub.

Aprovação: todos os jobs obrigatórios devem passar; o laboratório opcional pode ser ignorado quando não solicitado. Não se usa continue-on-error para testes. A matriz mantém Python 3.11 e acrescenta 3.15 para aproximar a instalação real. A instalação de dependências usa os requisitos existentes; versões efetivas podem variar e não foi introduzido lockfile. O custo de minutos de CI pode aumentar. Antes de mesclar, conferir regras de proteção de branch se houver nomes de checks obrigatórios.

Referências:
- https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax
- https://docs.github.com/en/actions/concepts/workflows-and-actions/workflow-artifacts
- https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency
- https://github.com/actions/checkout
- https://github.com/actions/setup-python
- https://github.com/actions/upload-artifact
