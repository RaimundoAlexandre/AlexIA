# Execução Python por pedido explícito

Correção de 17/12/2026. Pedidos como "consegue executar esse codigo python pramim? print(\"Ola mundo\")" deixam de ser perguntas para o Qwen e passam pelo encaminhamento direto, antes de pesquisa, SINAPSE e geração neural. O texto fornecido pelo usuário é o único código elegível. A gramática de reconhecimento é conservadora; para código multilinha ou ambíguo, use um bloco explicitamente rotulado Python. Não há reexecução automática ao repetir uma mensagem com falha, nem execução de código recuperado de histórico ou produzido pelo modelo.

A rota exige provedor local, token de aba ativa e executor habilitado. O pedido explícito contendo o código vale como autorização apenas para esse trecho. O botão manual anterior permanece. A resposta e seu estado são persistidos no histórico; a saída não é tratada como fato de memória estruturada na gravação corrente. Nenhum envio externo.

O executor continua desativado por padrão. O ambiente WASI deve estar preparado e os testes reais de isolamento, limites e compatibilidade devem ser aprovados em instalação descartável antes de ativar a variável ALEXIA_ENABLE_EXPERIMENTAL_PYTHON=1. Os oito testes unitários isolados de reconhecimento e resposta usam resultados simulados do worker; os dois testes de rota publicados também simulam o worker. Não comprovam isolamento nem execução real no Windows. A falha do worker nunca é apresentada como sucesso. Não executar código pelo Python nativo como alternativa.

Teste rápido do reconhecimento: .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_python_requests.py -v
Teste da integração: .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_routes.py -k explicit_python -v

O laboratório existente scripts/test_wasi_execution_lab.py requer a instalação opcional das versões fixadas. Preserve os recursos e dados pessoais do ambiente real; não habilite execução arbitrária até concluir a validação. Não foi alterada a configuração padrão.
