# Execução Python por pedido explícito

Correção de 17/12/2026. Pedidos como "consegue executar esse codigo python pramim? print(\"Ola mundo\")" deixam de ser perguntas para o Qwen e passam pelo encaminhamento direto, antes de pesquisa, SINAPSE e geração neural. O texto fornecido pelo usuário é o único código elegível. A gramática de reconhecimento é conservadora; para código multilinha ou ambíguo, use um bloco explicitamente rotulado Python. Não há reexecução automática ao repetir uma mensagem com falha, nem execução de código recuperado de histórico ou produzido pelo modelo.

A rota exige provedor local, token de aba ativa e executor habilitado. O pedido explícito contendo o código vale como autorização apenas para esse trecho. O botão manual anterior permanece. A resposta e seu estado são persistidos no histórico; a saída não é tratada como fato de memória estruturada na gravação corrente. Nenhum envio externo.

O executor continua desativado por padrão. O ambiente WASI deve estar preparado e os testes reais de isolamento, limites e compatibilidade devem ser aprovados em instalação descartável antes de ativar a variável ALEXIA_ENABLE_EXPERIMENTAL_PYTHON=1. Os oito testes unitários isolados de reconhecimento e resposta usam resultados simulados do worker; os dois testes de rota publicados também simulam o worker. Não comprovam isolamento nem execução real no Windows. A falha do worker nunca é apresentada como sucesso. Não executar código pelo Python nativo como alternativa.

Teste rápido do reconhecimento: .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_python_requests.py -v
Teste da integração: .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_routes.py -k explicit_python -v

O laboratório existente scripts/test_wasi_execution_lab.py requer a instalação opcional das versões fixadas. Preserve os recursos e dados pessoais do ambiente real; não habilite execução arbitrária até concluir a validação. Não foi alterada a configuração padrão.

## Preparação portátil opcional

Na primeira preparação, com a AlexIA fechada, abra Preparar_Executor_Python.bat e autorize a habilitação experimental. O script salva wheels em Aplicativo/Runtime/PythonWASI/wheels, verifica o conteúdo pelo manifesto SHA-256 local, reutiliza a venv compatível e confirma um cálculo pelo worker real antes de registrar a opção em Configuracoes/python_executor.json. Essa opção acompanha a instalação e não vai para Git.

Ao abrir normalmente, o iniciador tenta reutilizar o ambiente. Se o Python base ou o caminho estiver incompatível, recria .venv-wasi a partir dos pacotes locais, sem baixar nada. A falha desabilita apenas o executor. O ambiente anterior é preservado; backups de venv podem aumentar temporariamente o espaço ocupado. Nenhum código de usuário é executado durante a preparação. O cache de código nativo do worker permanece desativado.

O bundle local tem limite de 1 GiB de wheels; não é assinatura digital. Copie também Aplicativo/Runtime/PythonWASI e Configuracoes/python_executor.json para o pendrive. Não confie em pacotes de origem desconhecida. Um novo computador ainda precisa de Python base compatível com o bootstrap principal e as tags dos wheels (Windows x64 no ambiente testado). Esta alteração não distribui o Python base, não garante outras arquiteturas e não certifica isolamento. A portabilidade completa sem Python instalado segue pendente.

Teste Windows: executar Preparar_Executor_Python.bat uma vez, iniciar normalmente sem variável de ambiente, testar cálculo e erro, depois repetir numa cópia descartável em outro caminho com rede desconectada. Validar a reconstrução e o espaço em disco. O teste local dos contratos: python -m unittest discover -s tests -p test_portable_wasi.py -v. Não confundir testes simulados de reconstrução com migração real.

Referências: https://docs.python.org/3/library/venv.html ; https://pip.pypa.io/en/stable/cli/pip_download/ .
