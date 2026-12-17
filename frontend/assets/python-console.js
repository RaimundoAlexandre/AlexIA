// Python blocks are inert until the user clicks. No code is fetched from history.
window.pythonConsole = (() => {
  let active = null;

  function element(tag, name, text = "") {
    const el = document.createElement(tag);
    el.className = name;
    el.textContent = text;
    if (tag === "button") el.type = "button";
    return el;
  }

  function highlight(code, source) {
    // Cosmetic only. Preserve the original source for copying and execution.
    const tokens = /#[^\n]*|(?:[frbu]{0,2})(?:"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|\b(?:def|class|return|import|from|as|if|elif|else|for|in|while|with|and|or|not|try|except|finally|raise|yield|lambda|pass|break|continue|True|False|None)\b|\b\d+(?:\.\d+)?\b|\b[a-zA-Z_]\w*(?=\()/g;
    let pos = 0;
    code.replaceChildren();
    for (const match of source.matchAll(tokens)) {
      const value = match[0];
      const kind = value.startsWith("#") ? "comment" : /['"]/.test(value) ? "string" :
        /^\d/.test(value) ? "number" : source[match.index + value.length] === "(" ? "call" : "keyword";
      code.append(source.slice(pos, match.index), element("span", "py-" + kind, value));
      pos = match.index + value.length;
    }
    code.append(source.slice(pos));
  }

  function decorate(pre, code) {
    const source = code.textContent;
    const block = element("section", "py-block");
    const bar = element("div", "py-bar");
    const codeButton = element("button", "py-tab", "Código");
    const consoleButton = element("button", "py-tab", "Console");
    const copy = element("button", "py-copy", "Copiar");
    const run = element("button", "py-run", "Executar");
    const terminal = element("div", "py-terminal");
    const output = element("span", "py-output");
    const input = element("input", "py-input");
    const title = element("span", "py-title", "Python");
    block.setAttribute("aria-label", "Python");
    input.hidden = true;
    input.autocomplete = "off";
    input.maxLength = 512;
    input.spellcheck = false;
    input.setAttribute("aria-label", "Entrada do Python. Pressione Enter para enviar.");
    output.setAttribute("role", "log");
    bar.append(title, codeButton, consoleButton, copy, run);
    terminal.append(output, input);
    output.textContent = "Clique em Executar para ver a saída.";
    pre.replaceWith(block);
    block.append(bar, pre, terminal);
    highlight(code, source);
    function showConsole(show) {
      pre.hidden = show;
      terminal.hidden = !show;
      codeButton.setAttribute("aria-pressed", String(!show));
      consoleButton.setAttribute("aria-pressed", String(show));
      if (show && !input.hidden) input.focus();
    }
    showConsole(false);
    codeButton.onclick = () => showConsole(false);
    consoleButton.onclick = () => showConsole(true);
    copy.onclick = async () => {
      try {
        await navigator.clipboard.writeText(source);
        copy.textContent = "Copiado";
      } catch {
        copy.textContent = "Falhou";
      }
      setTimeout(() => { copy.textContent = "Copiar"; }, 1500);
    };
    run.onclick = async () => {
      if (active?.block === block) return active.stop();
      showConsole(true);
      if (active || busy) {
        output.textContent = "Aguarde a operação atual terminar.";
        return;
      }
      if (!window.crossOriginIsolated || !window.SharedArrayBuffer) {
        output.textContent = "Abra a AlexIA em uma aba local de um navegador atualizado.";
        return;
      }
      const memory = new SharedArrayBuffer(8 + 2048);
      const header = new Int32Array(memory, 0, 2);
      let worker, timer;
      const previousLabel = run.textContent;
      let started = false;
      const job = { block, stop: () => finish("Execução interrompida.") };
      active = job;
      run.textContent = "Parar";
      run.classList.add("running");
      output.textContent = "Preparando Python…";
      const send = document.getElementById("send-button");
      send.disabled = true;
      function finish(message) {
        if (active !== job) return;
        active = null;
        send.disabled = busy;
        clearTimeout(timer);
        worker?.terminate();
        new Uint8Array(memory).fill(0);
        input.hidden = true;
        input.value = "";
        input.onkeydown = null;
        run.classList.remove("running");
        run.textContent = started ? "Reexecutar" : previousLabel;
        if (message) output.textContent = message;
        if (!output.textContent) output.textContent = "Sem saída.";
      }
      function limit(ms, reason) {
        clearTimeout(timer);
        timer = setTimeout(() => finish(reason), ms);
      }
      function computing() {
        limit(5000, "Tempo de execução excedido.");
      }
      input.onkeydown = event => {
        if (event.key !== "Enter" || event.isComposing || input.hidden || active !== job) return;
        event.preventDefault();
        const data = new TextEncoder().encode(input.value);
        new Uint8Array(memory, 8).set(data);
        header[1] = data.length;
        output.append(input.value + "\n");
        input.hidden = true;
        input.value = "";
        Atomics.store(header, 0, 1);
        Atomics.notify(header, 0);
        computing();
      };
      limit(15000, "Tempo esgotado ao preparar Python.");
      try {
        const status = await api("/tools/python/console");
        if (active !== job) return;
        if (!block.isConnected || !sessionIsActive || selectedProvider !== "local") return job.stop();
        worker = new Worker(status.worker, { type: "module" });
        worker.onerror = () => finish("Erro ao abrir o console. Confira os arquivos do interpretador.");
        worker.onmessage = ({ data }) => {
          if (active !== job) return;
          if (data.ready) {
            output.textContent = "";
            worker.postMessage({ source, buffer: memory });
            started = true;
            computing();
          }
          if (typeof data.output === "string") output.append(data.output);
          if (data.read) {
            input.hidden = false;
            showConsole(true);
            limit(120000, "Tempo de espera pela entrada excedido.");
          }
          terminal.scrollTop = terminal.scrollHeight;
          if (data.done) finish();
        };
      } catch (error) {
        finish(error.message);
      }
    };
  }
  const stop = () => active?.stop();
  window.addEventListener("pagehide", stop);
  return { decorate, stop, get running() { return active !== null; } };
})();
