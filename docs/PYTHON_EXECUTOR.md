# Console Python portátil

A AlexIA usa CPython via [Pyodide](https://github.com/pyodide/pyodide) 314.0.8 no navegador para pequenos exemplos. A execução é opcional e exige o provedor local e a aba ativa.

## Como levar o console

Copie a pasta da AlexIA com o [pacote original do interpretador](../Aplicativo/Pacotes/README.md) em `Aplicativo/Pacotes`. O console já vem pronto. Abra a AlexIA pelo iniciador normal em um navegador atualizado em localhost. A preparação das dependências do backend e a instalação do modelo continuam separadas.

O servidor lê os recursos sob demanda, sem gravar uma segunda cópia. Antes de servir cada recurso, confere o SHA-512 do pacote e o SHA-256 do arquivo solicitado. São permitidos apenas cinco arquivos. Para validar todos sem internet, use `python -I backend/tools/browser_python.py --offline`. Se o pacote estiver danificado, restaure o arquivo original da mesma versão.

Quando o pacote está ausente, instalações anteriores podem usar os cinco arquivos verificados em `Aplicativo/Runtime/Pyodide/314.0.8`. Se ambos estiverem ausentes, restaure a pasta `Aplicativo/Pacotes` ou use `.\Preparar_Modo_Offline.bat --python` com conexão para obter a versão fixada. Uma pasta existente com arquivos incorretos é preservada.

## Uso

Cole o programa completo com as quebras de linha e envie. Exemplos com funções, classes, `print()` ou `input()` podem ser enviados diretamente. Para identificar outros trechos, use um único bloco Markdown marcado como Python. Para obter uma explicação, escreva a pergunta junto com o código. Clique em **Executar** no bloco Python. O console aceita uma linha por vez com Enter. Alterne entre **Código** e **Console**, interrompa com **Parar** ou use **Reexecutar** para uma sessão nova.

O chat continua gravando as mensagens, incluindo o código exibido nelas. Os valores de entrada e a saída desse console ficam só na página. Trocar de conversa ou recarregar encerra a execução e descarta o console. Nenhum programa roda ao abrir o histórico ou simplesmente exibir um bloco. O modelo não recebe os resultados do console.

## Limites

Cada execução cria um Web Worker descartável. A página e o Worker usam isolamento entre origens. A política do Worker limita scripts e conexões à pasta local da versão, sem serviços de rede externos, ferramentas do computador ou diretórios montados. O módulo js recebe um objeto vazio. Os dados de entrada passam por um buffer compartilhado. O código não é executado pelo Python nativo do computador.

O console admite 16 mil caracteres de código, até 32 entradas de 512 caracteres, 16 KiB de saída do programa e um diagnóstico de erro limitado. A preparação do Worker tem 15 segundos, cada intervalo de cálculo tem 5 segundos e cada entrada tem até 2 minutos. O navegador controla a memória. Não há cota rígida de RAM por Worker nem garantia de contenção de programas hostis. Use exemplos de procedência conhecida. Bibliotecas que dependem de pacotes externos e interfaces de desktop não fazem parte deste conjunto mínimo.

## Compatibilidade e validação

Clientes anteriores sem o cabeçalho de console continuam usando o contrato experimental de WASI, se ativado anteriormente. A interface nova não o usa como alternativa. Para testar esse caminho legado, há o laboratório opcional em `scripts/portable_wasi.py`. A preparação padrão da interface não cria nem repara uma venv WASI.

Para repetir os testes, em uma cópia de desenvolvimento com a porta 8765 livre, use `python scripts/test_python_console.py` com Playwright e Chromium. O ensaio usa um banco temporário e não chama o Qwen. No Windows, confirme o funcionamento com a rede desligada após a cópia, inclusive entrada de números, troca de abas do bloco, parada e reexecução.

Referências técnicas em [Web Worker](https://pyodide.org/en/stable/usage/webworker.html), [entrada e saída](https://pyodide.org/en/stable/usage/streams.html) e [isolamento entre origens](https://developer.mozilla.org/en-US/docs/Web/API/Window/crossOriginIsolated).
