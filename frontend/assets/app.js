const $ = (id) => document.getElementById(id);
let activeId = null;
let busy = false;
let pendingHistoryWatch = null;
let conversationNavigationRequest = 0;
let searchRequest = 0;
let resourceTimer = null;
let resourcesLoading = false;
let selectedProvider = "demo";
let sourceIconsEnabled = false;
let sourceIconMode = "local";
const sourceIconRequests = new Map();
let sourceIconQueue = Promise.resolve();

function createSourceIcon(url) {
  const icon = document.createElement("span");
  icon.className = "message-source-icon";
  icon.dataset.hostname = url.protocol === "https:" && !url.port ? url.hostname : "";
  icon.setAttribute("aria-hidden", "true");
  const globe = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  globe.setAttribute("viewBox", "0 0 24 24");
  globe.setAttribute("fill", "none");
  globe.setAttribute("stroke", "currentColor");
  globe.setAttribute("stroke-width", "1.6");
  const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
  circle.setAttribute("cx", "12"); circle.setAttribute("cy", "12"); circle.setAttribute("r", "9");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", "M3 12h18M12 3a15 15 0 0 1 0 18M12 3a15 15 0 0 0 0 18");
  const isVideo = ["youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"].includes(url.hostname);
  if (isVideo) {
    const screen = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    screen.setAttribute("x", "3"); screen.setAttribute("y", "5");
    screen.setAttribute("width", "18"); screen.setAttribute("height", "14");
    screen.setAttribute("rx", "4");
    path.setAttribute("d", "M10 9l5 3-5 3z");
    globe.append(screen, path);
  } else {
    globe.append(circle, path);
  }
  icon.appendChild(globe);
  loadSourceIcon(icon);
  return icon;
}

function loadSourceIcon(icon) {
  const host = icon.dataset.hostname;
  if (!sourceIconsEnabled || !host || icon.querySelector("img")) return;
  if (!sourceIconRequests.has(host)) {
    if (sourceIconRequests.size >= 64) return;
    const request = sourceIconQueue.then(async () => {
      if (!sourceIconsEnabled || !sessionIsActive) return null;
      const result = await api("/research/favicon", {
        method: "POST", body: JSON.stringify({hostname: host})
      });
      return result.icon || null;
    }).catch(() => null);
    sourceIconQueue = request;
    sourceIconRequests.set(host, request);
    request.then(data => {
      // Do not keep failures for the lifetime of the browser session.
      if (!data && sourceIconRequests.get(host) === request) sourceIconRequests.delete(host);
    });
  }
  sourceIconRequests.get(host).then(data => {
    if (!data || !sourceIconsEnabled ||
        !icon.isConnected || icon.querySelector("img") ||
        !/^data:image\/(?:x-icon|png|gif|jpeg|webp);base64,[A-Za-z0-9+/=]+$/.test(data)) return;
    const img = document.createElement("img");
    img.alt = "";
    img.width = 20; img.height = 20;
    img.addEventListener("load", () => {
      if (img.isConnected && sourceIconsEnabled) icon.classList.add("has-favicon");
    }, {once: true});
    img.addEventListener("error", () => img.remove(), {once: true});
    icon.appendChild(img);
    img.src = data;
  });
}

function updateSourceIconSettings(config) {
  const nextMode = config.mode || "local";
  if (sourceIconMode !== nextMode) sourceIconRequests.clear();
  sourceIconMode = nextMode;
  sourceIconsEnabled = config.source_icons_enabled !== "false";
  $("source-icons-enabled").checked = sourceIconsEnabled;
  for (const icon of document.querySelectorAll(".message-source-icon")) {
    if (sourceIconsEnabled) {
      loadSourceIcon(icon);
    } else {
      icon.querySelector("img")?.remove();
      icon.classList.remove("has-favicon");
    }
  }
  if (!sourceIconsEnabled) sourceIconRequests.clear();
}
let activityStatusTimer = null;
let activityStatusLoading = false;
let activityRevealTimer = null;
let activeSessionToken = null;
let sessionSocket = null;
let sessionReconnectTimer = null;
let sessionReconnectAttempts = 0;
let sessionIsActive = false;
let sessionInitialized = false;
let sessionShutdownRequested = false;
let browserTabId = null;
try {
  browserTabId = window.sessionStorage.getItem("alexia.tab-session-id");
} catch {
  browserTabId = null;
}

function updateSessionOverlay(title, message, detail = "") {
  window.pythonConsole?.stop();
  $("session-title").textContent = title;
  $("session-message").textContent = message;
  $("session-detail").textContent = detail;
  $("session-overlay").classList.remove("hidden");
}

function persistBrowserTabId(tabId) {
  if (typeof tabId !== "string" || !tabId) return;
  browserTabId = tabId;
  try {
    window.sessionStorage.setItem("alexia.tab-session-id", tabId);
  } catch {
    // O identificador continua válido enquanto esta página permanecer aberta.
  }
}

function scheduleSessionReconnect() {
  if (sessionShutdownRequested || sessionReconnectTimer !== null) return;
  const delay = Math.min(10000, 1000 * (2 ** Math.min(sessionReconnectAttempts, 4)));
  sessionReconnectAttempts += 1;
  sessionReconnectTimer = window.setTimeout(() => {
    sessionReconnectTimer = null;
    connectApplicationSession();
  }, delay);
}

async function activateApplicationSession(token) {
  activeSessionToken = token;
  sessionIsActive = true;
  sessionReconnectAttempts = 0;
  $("session-overlay").classList.add("hidden");

  if (!sessionInitialized) {
    sessionInitialized = true;
    await initializeApplication();
    return;
  }

  try {
    const conversations = await loadConversations();
    const pending = conversations.find(item => item.pending_message_id);
    if (pending && !busy) {
      await openConversation(pending.id);
    } else if (activeId !== null) {
      await openConversation(activeId);
    } else {
      showWelcome(true);
    }
    await loadSettings();
    startResourceMonitoring();
  } catch (error) {
    $("server-status").textContent = "Reconectando";
    updateSessionOverlay(
      "Reconectando à AlexIA",
      "A conexão foi recuperada, mas não foi possível atualizar os dados da interface.",
      error.message
    );
    sessionIsActive = false;
    activeSessionToken = null;
    if (sessionSocket && sessionSocket.readyState === WebSocket.OPEN) {
      sessionSocket.close(1011, "Falha ao restaurar a interface");
    } else {
      scheduleSessionReconnect();
    }
  }
}

function connectApplicationSession() {
  if (sessionShutdownRequested) return;
  if (sessionSocket && (
    sessionSocket.readyState === WebSocket.CONNECTING ||
    sessionSocket.readyState === WebSocket.OPEN
  )) return;

  updateSessionOverlay(
    "Conectando à AlexIA",
    "Verificando se esta aba pode utilizar a aplicação."
  );

  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  const socket = new WebSocket(protocol + "//" + window.location.host + "/api/session");
  sessionSocket = socket;

  socket.addEventListener("open", () => {
    try {
      socket.send(JSON.stringify({
        type: "register",
        tab_id: browserTabId
      }));
    } catch {
      socket.close();
    }
  });

  socket.addEventListener("message", async (event) => {
    let message;
    try {
      message = JSON.parse(event.data);
    } catch {
      return;
    }

    if (message.tab_id) persistBrowserTabId(message.tab_id);

    if (message.type === "active" && message.session_token) {
      await activateApplicationSession(message.session_token);
    } else if (message.type === "standby") {
      activeSessionToken = null;
      sessionIsActive = false;
      stopResourceMonitoring();
      updateSessionOverlay(
        "AlexIA já está aberta em outra aba",
        "Esta aba ficará aguardando. Quando a aba ativa for fechada, esta assumirá o controle automaticamente.",
        message.position ? "Posição na espera: " + message.position : ""
      );
    } else if (message.type === "closing") {
      sessionShutdownRequested = true;
      activeSessionToken = null;
      sessionIsActive = false;
      stopResourceMonitoring();
      updateSessionOverlay(
        "Encerrando a AlexIA",
        message.message || "O servidor local e a aplicação estão sendo encerrados."
      );
    }
  });

  socket.addEventListener("close", () => {
    if (sessionSocket !== socket) return;
    sessionSocket = null;
    if (sessionShutdownRequested) return;

    activeSessionToken = null;
    sessionIsActive = false;
    stopResourceMonitoring();
    updateSessionOverlay(
      "Conexão interrompida",
      "A AlexIA está tentando restabelecer a conexão com o servidor local."
    );
    scheduleSessionReconnect();
  });

  socket.addEventListener("error", () => {
    try { socket.close(); } catch {}
  });
}

// Renderizador Markdown seguro: cria elementos DOM e nunca interpreta HTML recebido.
const MESSAGE_COLORS = new Set([
  "red", "blue", "green", "yellow", "orange", "purple",
  "pink", "cyan", "teal", "lime", "white", "gray",
  "success", "warning", "error", "info", "muted"
]);

// Pair equal-length backtick runs in one reverse pass. This preserves
// Markdown code containing shorter backtick runs without repeated searches.
function inlineCodeEnds(source) {
  const ends = new Map();
  if (!source.includes("`")) return ends;
  const runs = [...source.matchAll(/`+/g)];
  const next = new Map();
  for (let i = runs.length - 1; i >= 0; i--) {
    const { index, 0: run } = runs[i];
    if (next.has(run.length)) ends.set(index, next.get(run.length));
    next.set(run.length, index + run.length);
  }
  return ends;
}

// Detect nested markers even when Markdown emphasis hides them from the
// outer tokenizer. Code and complete Markdown links remain literal regions.
function hasUnprotectedColorMarker(source) {
  const pattern = /(`+|\[[^\[\]\n]+\]\([^)]+\)|\[color=[^\[\]\n]*\]|\[\/color\])/g;
  const codeEnds = inlineCodeEnds(source);
  let match;
  while ((match = pattern.exec(source))) {
    const token = match[0];
    if (token.startsWith("`") && codeEnds.has(match.index)) {
      pattern.lastIndex = codeEnds.get(match.index);
      continue;
    }
    if (token === "[/color]" ||
        (token.startsWith("[color=") && token.endsWith("]"))) return true;
  }
  return false;
}

function appendInline(parent, source, allowColor = true) {
  // Complete Markdown links win over opening-marker labels. A closing
  // marker inside a pending span wins over immediately following parentheses.
  const pattern = allowColor
    ? /(`+|\[color=[^\[\]\n]*\](?!\()|\[\/color\]|\*\*[^*\n]+\*\*|__[^_\n]+__|~~[^~\n]+~~|\*[^*\n]+\*|_[^_\n]+_|\[[^\[\]\n]+\]\([^)]+\))/g
    : /(`+|\*\*[^*\n]+\*\*|__[^_\n]+__|~~[^~\n]+~~|\*[^*\n]+\*|_[^_\n]+_|\[[^\[\]\n]+\]\([^)]+\))/g;
  let cursor = 0;
  let pendingColor = null;
  const codeEnds = inlineCodeEnds(source);
  let match;
  while ((match = pattern.exec(source))) {
    const index = match.index;
    let token = match[0];
    let codeText = null;
    if (token.startsWith("`") && codeEnds.has(index)) {
      const end = codeEnds.get(index);
      codeText = source.slice(index + token.length, end - token.length);
      token = source.slice(index, end);
      pattern.lastIndex = end;
    }
    // Outside a colored span, a complete closing-marker link remains a link.
    if (!pendingColor && token === "[/color]") {
      const link = source.slice(index).match(/^\[\/color\]\([^)]+\)/);
      if (link) {
        token = link[0];
        pattern.lastIndex = index + token.length;
      }
    }
    if (pendingColor) {
      if (token.startsWith("[color=") && token.endsWith("]")) {
        pendingColor.depth++;
        pendingColor.nested = true;
      } else if (token === "[/color]" && --pendingColor.depth === 0) {
        const end = index + "[/color]".length;
        const body = source.slice(pendingColor.bodyStart, index);
        if (!pendingColor.nested && body.trim() && MESSAGE_COLORS.has(pendingColor.name)
            && !hasUnprotectedColorMarker(body)) {
          const span = document.createElement("span");
          span.className = "message-color-" + pendingColor.name;
          // Reuse Markdown formatting, but do not allow nested colors.
          appendInline(span, body, false);
          parent.appendChild(span);
        } else {
          appendInline(parent, source.slice(pendingColor.start, end), false);
        }
        cursor = end;
        pendingColor = null;
      }
      continue;
    }
    if (allowColor && token.startsWith("[color=") && token.endsWith("]")) {
      if (index > cursor) parent.appendChild(document.createTextNode(source.slice(cursor, index)));
      pendingColor = {
        start: index, bodyStart: index + token.length,
        name: token.slice(7, -1), depth: 1, nested: false
      };
      cursor = index;
      continue;
    }
    if (index > cursor) parent.appendChild(document.createTextNode(source.slice(cursor, index)));
    let node = null;
    if (codeText !== null) {
      node = document.createElement("code");
      node.textContent = codeText;
    } else if (token.startsWith("**") || token.startsWith("__")) {
      node = document.createElement("strong");
      appendInline(node, token.slice(2, -2), allowColor);
    } else if (token.startsWith("~~")) {
      node = document.createElement("del");
      appendInline(node, token.slice(2, -2), allowColor);
    } else if (token.startsWith("*") || token.startsWith("_")) {
      node = document.createElement("em");
      appendInline(node, token.slice(1, -1), allowColor);
    } else {
      const link = token.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
      if (link) {
        let url;
        try { url = new URL(link[2].trim(), window.location.origin); } catch { url = null; }
        if (url && ["http:", "https:", "mailto:"].includes(url.protocol)) {
          node = document.createElement("a");
          node.textContent = link[1];
          node.href = url.href;
          const internalMessageLink =
            url.origin === window.location.origin &&
            url.pathname === window.location.pathname &&
            /^#\d+$/.test(url.hash);
          if (internalMessageLink) {
            node.addEventListener("click", (event) => {
              event.preventDefault();
              navigateToMessage(Number(url.hash.slice(1)));
            });
          } else {
            node.target = "_blank";
            node.rel = "noopener noreferrer";
          }
        }
      }
    }
    parent.appendChild(node || document.createTextNode(token));
    cursor = index + token.length;
  }
  if (cursor < source.length) {
    if (pendingColor) appendInline(parent, source.slice(cursor), false);
    else parent.appendChild(document.createTextNode(source.slice(cursor)));
  }
}

// Transform only standalone lists of external HTTPS links. Ordinary links,
// mixed instructions, code blocks and internal conversation navigation stay intact.
// These links originate in the answer, not necessarily in a verified web search.
function formatSuggestedLinks(list) {
  const items = Array.from(list.children);
  if (!items.length) return list;
  const links = items.map(item => {
    const nodes = Array.from(item.childNodes).filter(node =>
      node.nodeType !== 3 || node.textContent.trim()
    );
    if (nodes.length !== 1 || nodes[0].tagName !== "A") return null;
    const link = nodes[0];
    let url;
    try { url = new URL(link.href); } catch { return null; }
    if (url.protocol !== "https:" || url.origin === window.location.origin ||
        link.target !== "_blank" || !link.textContent.trim()) return null;
    return { link, url };
  });
  if (links.some(item => !item)) return list;

  const section = document.createElement("section");
  section.className = "message-suggested-links";
  const header = document.createElement("div");
  header.className = "message-research-header";
  const heading = document.createElement("strong");
  heading.className = "message-research-heading";
  heading.textContent = "Links sugeridos";
  const note = document.createElement("span");
  note.className = "message-research-count";
  note.textContent = "Verificação não confirmada";
  header.append(heading, note);
  list.className = "message-research-sources message-suggested-links-list";
  links.forEach(({ link, url }) => {
    const label = link.textContent;
    link.className = "message-research-card";
    link.textContent = "";
    const icon = createSourceIcon(url);
    const details = document.createElement("span");
    details.className = "message-research-details";
    const title = document.createElement("span");
    title.className = "message-research-title";
    title.textContent = label;
    const domain = document.createElement("span");
    domain.className = "message-research-domain";
    domain.textContent = url.hostname;
    details.append(title, domain);
    const arrow = document.createElement("span");
    arrow.className = "message-research-external";
    arrow.textContent = "↗";
    arrow.setAttribute("aria-hidden", "true");
    link.append(icon, details, arrow);
    link.setAttribute("aria-label", label + " — " + url.hostname + " (abre em nova aba)");
  });
  section.append(header, list);
  return section;
}

// A standalone "Fonte: [title](url)" is a suggested link, not proof of
// consultation. Give it the same compact card shape without claiming verification.
function formatStandaloneSourceParagraph(paragraph) {
  const links = Array.from(paragraph.querySelectorAll("a"));
  if (links.length !== 1) return paragraph;
  const link = links[0];
  if (link.parentElement !== paragraph) return paragraph;
  const prefix = Array.from(paragraph.childNodes).slice(0, Array.from(paragraph.childNodes).indexOf(link))
    .map(node => node.textContent).join("").trim();
  const after = Array.from(paragraph.childNodes).slice(Array.from(paragraph.childNodes).indexOf(link) + 1)
    .map(node => node.textContent).join("").trim();
  if (!/^(?:🔗\s*)?fontes?(?:\s+(?:oficial|adicional))?\s*:\s*$/i.test(prefix) || after) return paragraph;
  let url;
  try { url = new URL(link.href); } catch { return paragraph; }
  if (url.protocol !== "https:" || url.origin === window.location.origin || link.target !== "_blank") return paragraph;
  const list = document.createElement("ul");
  const item = document.createElement("li");
  item.appendChild(link);
  list.appendChild(item);
  return formatSuggestedLinks(list);
}

function renderMarkdown(container, markdown) {
  const lines = String(markdown ?? "").replace(/\r\n?/g, "\n").split("\n");
  let i = 0;
  const isSpecial = (line) => /^\s*(#{1,6}\s|>\s?|[-*_]{3,}\s*$|(```|~~~)|[-+*]\s+|\d+[.)]\s+)/.test(line);
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }

    const fence = line.match(/^\s*(`{3,}|~{3,})([^\n]*)$/);
    if (fence) {
      const codeLines = [];
      const language = fence[2].trim();
      const simpleLanguage = /^[\w+-]+$/.test(language) ? language : "";
      const closingFence = new RegExp("^\\s*" + fence[1][0] + "{" + fence[1].length + ",}\\s*$");
      const margin = Math.min(3, line.indexOf(fence[1]));
      i++;
      while (i < lines.length && !closingFence.test(lines[i])) codeLines.push(lines[i++]);
      const closed = i < lines.length;
      const originalFence = closed && fence[1].length === 3 && lines[i].trim() === fence[1];
      if (closed) i++;
      const pre = document.createElement("pre");
      const code = document.createElement("code");
      if (simpleLanguage) code.className = "language-" + simpleLanguage;
      // Typed text-art metadata is not executable code or arbitrary CSS.
      const art = simpleLanguage.match(/^text-art-(?:coracao|circulo|losango|triangulo|quadrado|retangulo|estrela)-(?:[7-9]|[12]\d|3[01])-(?:fill|outline)-([a-z]+)-[01]{2}$/)
        || simpleLanguage.match(/^text-art-custom-([a-z]+)$/);
      if (originalFence && art && (art[1] === "none" || MESSAGE_COLORS.has(art[1]))) {
        code.className = "language-text";
        if (MESSAGE_COLORS.has(art[1])) code.className += " message-color-" + art[1];
      }
      // Match the static validator without stripping the body of a function.
      code.textContent = codeLines.map(value => {
        let offset = 0;
        while (offset < margin && value[offset] === " ") offset++;
        return value.slice(offset);
      }).join("\n");
      pre.appendChild(code);
      container.appendChild(pre);
      if (originalFence && /^(python|py)$/i.test(simpleLanguage) && code.textContent.length <= 16000) {
        if (code.textContent.trim()) window.pythonConsole?.decorate(pre, code);
      }
      continue;
    }

    const heading = line.match(/^\s*(#{1,6})\s+(.+?)\s*#*\s*$/);
    if (heading) {
      const h = document.createElement("h" + heading[1].length);
      appendInline(h, heading[2]);
      container.appendChild(h);
      i++;
      continue;
    }

    if (/^\s*([-*_])(?:\s*\1){2,}\s*$/.test(line)) {
      container.appendChild(document.createElement("hr"));
      i++;
      continue;
    }

    if (/^\s*>/.test(line)) {
      const quote = document.createElement("blockquote");
      while (i < lines.length && /^\s*>/.test(lines[i])) {
        const p = document.createElement("p");
        appendInline(p, lines[i++].replace(/^\s*>\s?/, ""));
        quote.appendChild(p);
      }
      container.appendChild(quote);
      continue;
    }

    if (i + 1 < lines.length && /^\s*\|?.+\|\s*$/.test(line) && /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(lines[i + 1])) {
      const table = document.createElement("table");
      const rows = [];
      const parseCells = (value) => value.trim().replace(/^\||\|$/g, "").split("|").map(cell => cell.trim());
      const headerCells = parseCells(lines[i]);
      i += 2;
      const thead = document.createElement("thead");
      const tr = document.createElement("tr");
      headerCells.forEach(value => { const th = document.createElement("th"); appendInline(th, value); tr.appendChild(th); });
      thead.appendChild(tr); table.appendChild(thead);
      const tbody = document.createElement("tbody");
      while (i < lines.length && /^\s*\|?.+\|\s*$/.test(lines[i])) {
        rows.push(parseCells(lines[i++]));
      }
      rows.forEach(values => {
        const row = document.createElement("tr");
        headerCells.forEach((_, index) => { const td = document.createElement("td"); appendInline(td, values[index] || ""); row.appendChild(td); });
        tbody.appendChild(row);
      });
      table.appendChild(tbody); container.appendChild(table);
      continue;
    }

    const listMatch = line.match(/^\s*([-+*]|\d+[.)])\s+(.+)$/);
    if (listMatch) {
      const ordered = /^\d/.test(listMatch[1]);
      const list = document.createElement(ordered ? "ol" : "ul");
      while (i < lines.length) {
        const item = lines[i].match(/^\s*([-+*]|\d+[.)])\s+(.+)$/);
        if (!item || /^\d/.test(item[1]) !== ordered) break;
        const li = document.createElement("li");
        appendInline(li, item[2]);
        list.appendChild(li);
        i++;
      }
      container.appendChild(formatSuggestedLinks(list));
      continue;
    }

    const paragraph = document.createElement("p");
    const paragraphLines = [];
    while (i < lines.length && lines[i].trim() && !isSpecial(lines[i])) paragraphLines.push(lines[i++]);
    // Invalid/incomplete block markers must never stall the render loop.
    if (!paragraphLines.length) paragraphLines.push(lines[i++]);
    appendInline(paragraph, paragraphLines.join(" "));
    container.appendChild(formatStandaloneSourceParagraph(paragraph));
  }
}

function attachMessageFeedback(
  wrapper,
  messageId,
  currentRating = null,
  currentComment = "",
  currentCategory = "other"
) {
  const actions = document.createElement("div");
  actions.className = "message-feedback-actions";

  const helpful = document.createElement("button");
  helpful.type = "button";
  helpful.className = "message-feedback-button";
  helpful.textContent = "Útil";
  helpful.setAttribute("aria-label", "Avaliar resposta como útil");

  const notHelpful = document.createElement("button");
  notHelpful.type = "button";
  notHelpful.className = "message-feedback-button";
  notHelpful.textContent = "Não útil";
  notHelpful.setAttribute("aria-label", "Avaliar resposta como não útil");

  const status = document.createElement("span");
  status.className = "message-feedback-status";
  status.setAttribute("aria-live", "polite");

  const details = document.createElement("div");
  details.className = "message-feedback-details";
  details.hidden = true;

  const category = document.createElement("select");
  category.className = "message-feedback-category";
  category.setAttribute("aria-label", "Categoria do problema");
  [
    ["other", "Outro motivo"],
    ["factual_accuracy", "Informação incorreta"],
    ["unverified_source", "Fonte ou link não verificado"],
    ["wrong_youtube_channel", "Canal ou vídeo errado"],
    ["off_topic", "Resposta fora do assunto"],
    ["too_long", "Resposta longa demais"],
    ["repetitive", "Resposta repetitiva"]
  ].forEach(([value, label]) => {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = label;
    category.appendChild(option);
  });

  const validCategories = new Set(Array.from(category.options, (option) => option.value));

  const explanation = document.createElement("textarea");
  explanation.rows = 2;
  explanation.maxLength = 1000;
  explanation.placeholder = "O que ficou incorreto ou precisa melhorar? (opcional)";
  explanation.setAttribute("aria-label", "Explique o motivo da avaliação negativa");
  explanation.value = String(currentComment || "");

  category.value = validCategories.has(currentCategory) ? currentCategory : "other";

  let hasSubmittedCorrection =
    currentRating === -1 &&
    (explanation.value.trim().length > 0 || category.value !== "other");

  const sendCorrection = document.createElement("button");
  sendCorrection.type = "button";
  sendCorrection.className = "message-feedback-submit";
  sendCorrection.textContent = hasSubmittedCorrection ? "Atualizar correção" : "Enviar correção";

  const buttons = new Map([[1, helpful], [-1, notHelpful]]);
  const renderRating = (rating) => {
    buttons.forEach((button, value) => {
      const selected = value === rating;
      button.classList.toggle("selected", selected);
      button.setAttribute("aria-pressed", selected ? "true" : "false");
    });
    status.textContent = rating === 1
      ? "Avaliação positiva registrada."
      : rating === -1
        ? (hasSubmittedCorrection ? "Correção enviada." : "Avaliação negativa registrada.")
        : "";
  };

  async function saveRating(rating, comment = "", selectedCategory = "other") {
    buttons.forEach((button) => { button.disabled = true; });
    sendCorrection.disabled = true;
    status.textContent = "Registrando avaliação...";
    try {
      const result = await api("/messages/" + messageId + "/feedback", {
        method: "POST",
        body: JSON.stringify({ rating, comment, category: selectedCategory })
      });
      renderRating(rating);
      if (rating === 1) {
        hasSubmittedCorrection = false;
        sendCorrection.textContent = "Enviar correção";
        status.textContent = "Avaliação positiva registrada.";
      } else if (comment.trim() || selectedCategory !== "other") {
        hasSubmittedCorrection = true;
        sendCorrection.textContent = "Atualizar correção";
        status.textContent = result.learning?.lesson_count
          ? "Correção registrada para orientar respostas futuras."
          : "Comentário salvo; ainda não foi identificada uma orientação específica.";
      } else {
        hasSubmittedCorrection = false;
        sendCorrection.textContent = "Enviar correção";
        status.textContent = "Avaliação negativa registrada. Explique o motivo (opcional).";
      }
      return true;
    } catch (error) {
      status.textContent = "Não foi possível registrar: " + error.message;
      return false;
    } finally {
      buttons.forEach((button) => { button.disabled = false; });
      sendCorrection.disabled = false;
    }
  }

  helpful.addEventListener("click", async () => {
    if (await saveRating(1)) {
      currentRating = 1;
      currentComment = "";
      currentCategory = "other";
      explanation.value = "";
      category.value = "other";
      details.hidden = true;
    }
  });
  notHelpful.addEventListener("click", async () => {
    if (currentRating !== -1 && !(await saveRating(-1))) return;
    currentRating = -1;
    details.hidden = false;
    status.textContent = hasSubmittedCorrection
      ? "Correção já enviada. Revise os detalhes e clique em “Atualizar correção” para alterá-la."
      : "Avaliação negativa registrada. Explique o motivo (opcional).";
    explanation.focus();
  });
  sendCorrection.addEventListener("click", async () => {
    const comment = explanation.value.trim();
    const selectedCategory = category.value;
    if (!comment && selectedCategory === "other") {
      status.textContent = "Escolha uma categoria ou escreva uma explicação.";
      category.focus();
      return;
    }
    if (await saveRating(-1, comment, selectedCategory)) {
      currentRating = -1;
      currentComment = comment;
      currentCategory = selectedCategory;
      details.hidden = true;
    }
  });

  details.append(category, explanation, sendCorrection);
  actions.append(helpful, notHelpful, status);
  wrapper.append(actions, details);
  renderRating(currentRating === 1 || currentRating === -1 ? currentRating : null);
  if (hasSubmittedCorrection) {
    status.textContent = "Correção enviada. Clique em “Não útil” para editar.";
  }
  details.hidden = currentRating !== -1 || hasSubmittedCorrection;
}

function parseResearchMetadata(value) {
  if (!value) return null;
  if (typeof value === "object") return value;
  if (typeof value !== "string") return null;
  try {
    const parsed = JSON.parse(value);
    return parsed && typeof parsed === "object" ? parsed : null;
  } catch {
    return null;
  }
}

function appendResearchMetadata(wrapper, rawMetadata) {
  const metadata = parseResearchMetadata(rawMetadata);
  if (!metadata) return;

  const statusMessages = {
    privacy_blocked: metadata.notice || "A pesquisa externa foi bloqueada por privacidade.",
    disabled: metadata.notice || "A pesquisa Google está desativada nas configurações.",
    not_configured: metadata.notice || "A pesquisa externa ainda não está configurada.",
    error: metadata.notice || "Não foi possível concluir a pesquisa externa.",
    no_results: metadata.notice || "A pesquisa não encontrou fontes suficientes.",
    quota_exhausted: metadata.notice || "O limite de uso da pesquisa foi atingido.",
    rate_limited: metadata.notice || "O serviço de pesquisa aplicou um limite temporário."
  };

  if (!metadata.notice_in_response && statusMessages[metadata.status]) {
    const notice = document.createElement("div");
    notice.className = "message-research-notice";
    notice.textContent = statusMessages[metadata.status];
    wrapper.appendChild(notice);
  }

  const sources = Array.isArray(metadata.sources) ? metadata.sources : [];
  if (!sources.length && !metadata.search_suggestions_html) return;

  const isYouTubeResearch =
    String(metadata.provider || "").toLowerCase().includes("youtube") ||
    sources.some(source =>
      source &&
      typeof source === "object" &&
      String(source.kind || "").toLowerCase() === "youtube_channel"
    );

  const isGoogleResearch =
    String(metadata.provider || "").toLowerCase().includes("google");
  const isTavilyResearch =
    String(metadata.provider || "").toLowerCase().includes("tavily");
  const isCompactWebResearch = isGoogleResearch || isTavilyResearch;
  const hasPlaceGroups = Array.isArray(metadata.place_groups) && metadata.place_groups.length > 0;
  const visibleSourceLimit = metadata.learning_decision === "semantic_v7" ? 4 : isYouTubeResearch || hasPlaceGroups ? 4 : 2;
  const visibleSources = sources
    .filter(source => source && typeof source === "object" && source.shown_to_model !== false)
    .slice(0, visibleSourceLimit)
    .map((source, index) => {
      let url;
      try { url = new URL(String(source.url || "")); } catch { return null; }
      if (url.protocol !== "https:") return null;
      const displayNumber = Number.isInteger(source.citation_number) && source.citation_number > 0
        ? source.citation_number : index + 1;
      return { source, url, displayNumber };
    })
    .filter(Boolean);
  const section = document.createElement("section");
  section.className = "message-research";
  const heading = document.createElement("strong");
  heading.className = "message-research-heading";
  // Uma página principal aparece como "Fonte"; pesquisas com várias páginas
  // mantêm o título plural e a origem do serviço.
  const isRecordedSources = metadata.status === "recorded_sources";
  heading.textContent = isRecordedSources ? "Fontes registradas · resposta anterior"
    : hasPlaceGroups ? "Fontes por cidade"
    : !isYouTubeResearch && visibleSources.length === 1
    ? "Fonte"
    : isYouTubeResearch
      ? "Fontes consultadas · YouTube"
      : isGoogleResearch
        ? "Fontes consultadas · Google"
        : isTavilyResearch
          ? "Fontes consultadas · Internet"
          : metadata.provider
            ? "Fontes consultadas · " + metadata.provider
            : "Fontes consultadas";
  const header = document.createElement("div");
  header.className = "message-research-header";
  header.appendChild(heading);
  if (visibleSources.length) {
    const count = document.createElement("span");
    count.className = "message-research-count";
    count.textContent = visibleSources.length + (visibleSources.length === 1 ? " referência" : " referências");
    header.appendChild(count);
  }
  section.appendChild(header);

  // A resposta principal já contém a síntese. O painel fica reservado aos links.
  if (metadata.summary && !isYouTubeResearch && !isCompactWebResearch) {
    const summary = document.createElement("p");
    summary.className = "message-research-summary";
    summary.textContent = String(metadata.summary);
    section.appendChild(summary);
  }

  if (metadata.citation_notice) {
    const citationNotice = document.createElement("div");
    citationNotice.className = "message-research-notice";
    citationNotice.textContent = String(metadata.citation_notice);
    section.appendChild(citationNotice);
  }

  const list = document.createElement("ul");
  list.className = "message-research-sources";
  const groupCounts = new Map();
  for (const { source, url, displayNumber } of visibleSources) {
    if (hasPlaceGroups && source.place_key) {
      const group = String(source.place_key);
      const count = groupCounts.get(group) || 0;
      if (count >= 2) continue;
      if (count === 0) {
        const groupLabel = document.createElement("li");
        groupLabel.className = "message-research-group";
        groupLabel.textContent = String(source.place_label || "Município");
        list.appendChild(groupLabel);
      }
      groupCounts.set(group, count + 1);
    }
    const item = document.createElement("li");
    const link = document.createElement("a");
    link.className = "message-research-card";
    link.href = url.href;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    const sourceRoleLabel = {
      official_entity_domain: "Fonte oficial",
      institutional_primary: "Fonte institucional",
      wikipedia_reference: "Wikipédia",
      trusted_independent: "Fonte independente"
    }[String(source.source_role || "")] || "";
    const sourceTitle = String(source.title || source.domain || url.hostname);

    const icon = createSourceIcon(url);
    const details = document.createElement("span");
    details.className = "message-research-details";
    const title = document.createElement("span");
    title.className = "message-research-title";
    title.textContent = visibleSources.length > 1 ? "[" + displayNumber + "] " + sourceTitle : sourceTitle;
    const domain = document.createElement("span");
    domain.className = "message-research-domain";
    domain.textContent = url.hostname + (sourceRoleLabel ? " · " + sourceRoleLabel : "");
    link.title = url.href;
    details.append(title, domain);
    const arrow = document.createElement("span");
    arrow.className = "message-research-external";
    arrow.textContent = "↗";
    arrow.setAttribute("aria-hidden", "true");
    link.append(icon, details, arrow);
    link.setAttribute("aria-label", "Fonte " + displayNumber + ": " + sourceTitle + " — " + domain.textContent + " (abre em nova aba)");
    item.appendChild(link);

    if (source.snippet && !isYouTubeResearch && !isCompactWebResearch) {
      const snippet = document.createElement("span");
      snippet.className = "message-research-snippet";
      snippet.textContent = String(source.snippet);
      item.appendChild(snippet);
    }
    list.appendChild(item);
  }
  if (list.children.length) section.appendChild(list);
  // Não exibir um painel vazio quando todas as URLs forem rejeitadas.
  if (list.children.length || metadata.citation_notice ||
      (!isYouTubeResearch && typeof metadata.search_suggestions_html === "string" &&
        metadata.search_suggestions_html.trim())) {
    wrapper.appendChild(section);
  }

  // O HTML é fornecido pelo Google Search Grounding. Ele fica isolado em
  // iframe sandbox, sem acesso à origem da AlexIA ou ao DOM da conversa.
  if (!isYouTubeResearch &&
      typeof metadata.search_suggestions_html === "string" &&
      metadata.search_suggestions_html.trim()) {
    const frame = document.createElement("iframe");
    frame.className = "google-search-suggestions";
    frame.title = "Sugestões de pesquisa Google";
    frame.setAttribute(
      "sandbox",
      "allow-scripts allow-popups allow-popups-to-escape-sandbox"
    );
    frame.loading = "lazy";
    frame.srcdoc = metadata.search_suggestions_html;
    section.appendChild(frame);
  }
}

function addMessage(
  role,
  content,
  messageId = null,
  generationStatus = "completed",
  generationError = null,
  canRetry = true,
  feedbackRating = null,
  feedbackComment = "",
  feedbackCategory = "other",
  researchMetadata = null
) {
  const row = document.createElement("article");
  row.className = "message " + role;
  if (messageId !== null && messageId !== undefined) {
    row.id = "message-" + messageId;
  }
  const avatar = document.createElement("div");
  avatar.className = "avatar";
  avatar.textContent = role === "user" ? "V" : "A";
  const wrapper = document.createElement("div");
  wrapper.className = "message-content";
  const label = document.createElement("div");
  label.className = "message-role";
  label.textContent = role === "user" ? "Você" : "AlexIA";
  const body = document.createElement("div");
  body.className = "message-body";
  if (role === "assistant") renderMarkdown(body, content);
  else body.textContent = content;
  wrapper.append(label, body);
  if (role === "assistant") appendResearchMetadata(wrapper, researchMetadata);

  if (role === "user" && generationStatus === "failed") {
    const status = document.createElement("div");
    status.className = "message-generation-status";
    status.textContent = "Falha na geração: " +
      (generationError || "Não foi possível concluir a resposta.");
    wrapper.appendChild(status);
    if (canRetry && messageId !== null && messageId !== undefined) {
      const retryButton = document.createElement("button");
      retryButton.type = "button";
      retryButton.className = "retry-message-button";
      retryButton.textContent = "Tentar novamente";
      retryButton.addEventListener("click", () => retryMessage(messageId));
      wrapper.appendChild(retryButton);
    }
  } else if (role === "user" && generationStatus === "pending") {
    const status = document.createElement("div");
    status.className = "message-generation-status";
    status.textContent = "A geração ainda está em andamento.";
    wrapper.appendChild(status);
  }

  if (
    role === "assistant" &&
    generationStatus === "completed" &&
    messageId !== null &&
    messageId !== undefined
  ) {
    attachMessageFeedback(
      wrapper,
      messageId,
      feedbackRating,
      feedbackComment,
      feedbackCategory
    );
  }

  row.append(avatar, wrapper);
  $("messages").appendChild(row);
  row.scrollIntoView({ behavior: "smooth", block: "end" });
  return row;
}

function showWelcome(show) {
  $("welcome").hidden = !show;
  $("messages").hidden = show;
  document.querySelector("main.main").classList.toggle("is-welcome", show);
}

function updateProviderNotice(status = null, failed = false) {
  const notice = $("provider-notice");
  let message = "";
  if (selectedProvider === "demo") {
    message = "Modo demonstração: selecione o modelo local nas Configurações para usar a IA.";
  } else if (failed) {
    message = "Não foi possível verificar o modelo local. Consulte as Configurações.";
  } else if (status && (!status.runtime_installed || !status.model_installed)) {
    message = "Modelo local incompleto. Use o instalador incluído e consulte as Configurações.";
  } else if (status && ["model_mismatch", "identity_unverified", "incompatible", "configuration_error", "error"].includes(status.server_state)) {
    message = "Verifique o estado do modelo local nas Configurações.";
  }
  notice.textContent = message;
  notice.hidden = !message;
}

function setSidebarOpen(open) {
  $("sidebar").classList.toggle("open", open);
  $("mobile-menu").setAttribute("aria-expanded", String(open));
}

async function loadConversations() {
  const items = await api("/conversations");
  const list = $("conversation-list");
  list.replaceChildren();
  for (const item of items) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "conversation" + (item.id === activeId ? " active" : "");
    button.textContent = item.title;
    button.title = item.title;
    button.addEventListener("click", () => openConversation(item.id));
    list.appendChild(button);
  }
  $("delete-chat").disabled = busy || !!pendingHistoryWatch || !activeId;
  return items;
}

async function openConversation(id) {
  const requestId = ++conversationNavigationRequest;
  const data = await api(`/conversations/${id}`);
  if (requestId !== conversationNavigationRequest) return;
  pendingHistoryWatch = null;
  activeId = id;
  $("send-button").disabled = busy;
  $("new-chat").disabled = busy;
  window.pythonConsole?.stop();
  $("messages").replaceChildren();
  showWelcome(data.messages.length === 0);
  data.messages.forEach((m, index) => {
    addMessage(
      m.role,
      m.content,
      m.id,
      m.generation_status,
      m.generation_error,
      index === data.messages.length - 1,
      m.feedback_rating,
      m.feedback_comment,
      m.feedback_category,
      m.research_metadata
    );
  });
  const latest = data.messages[data.messages.length - 1];
  if (!busy && latest?.role === "user" && latest.generation_status === "pending"
      && Number.isSafeInteger(latest.id)) {
    const watch = {id, messageId: latest.id, navigation: requestId, token: activeSessionToken};
    pendingHistoryWatch = watch;
    $("send-button").disabled = true;
    $("new-chat").disabled = true;
    void followPendingHistory(watch);
  }
  await loadConversations();
  setSidebarOpen(false);
}

async function newConversation() {
  if (busy || pendingHistoryWatch) return;
  const data = await api("/conversations", { method: "POST" });
  await openConversation(data.conversation.id);
  $("message-input").focus();
}

const ACTIVITY_LABELS = Object.freeze({
  preparing: "Preparando sua pergunta...",
  memory_lookup: "Consultando a memória da conversa...",
  knowledge_lookup: "Consultando a memória de conhecimento...",
  analysis: "Pensando...",
  finalizing: "Organizando a resposta...",
  web_search: "Pesquisando na internet...",
  source_compare: "Comparando informações entre fontes...",
  verification: "Verificando os resultados..."
});

function createActivityIndicator() {
  const indicator = document.createElement("div");
  indicator.className = "activity-indicator";
  indicator.setAttribute("role", "status");
  indicator.setAttribute("aria-live", "polite");

  const spinner = document.createElement("span");
  spinner.className = "activity-spinner";
  spinner.setAttribute("aria-hidden", "true");

  const label = document.createElement("span");
  label.className = "activity-label";
  updateActivityLabel(label, { state: "preparing" });

  indicator.append(spinner, label);
  return { indicator, label };
}

function stopActivityStatusPolling(keepReveal = false) {
  if (activityStatusTimer !== null) {
    window.clearInterval(activityStatusTimer);
    activityStatusTimer = null;
  }
  if (!keepReveal && activityRevealTimer !== null) {
    window.clearTimeout(activityRevealTimer);
    activityRevealTimer = null;
  }
}

function activityLabelFor(status) {
  const state = status?.state || "preparing";

  if (state === "memory_lookup" || state === "knowledge_lookup") {
    return ACTIVITY_LABELS[state];
  }
  return ACTIVITY_LABELS[state] || ACTIVITY_LABELS.analysis;
}

// The existing activity state alone determines the presentation (not model text).
function updateActivityLabel(label, status) {
  const nextLabel = activityLabelFor(status);
  if (label.textContent !== nextLabel) label.textContent = nextLabel;
  const state = status?.state;
  const tone = state === "memory_lookup" || state === "knowledge_lookup" ? "memory" : "processing";
  if (label.dataset.tone !== tone) label.dataset.tone = tone;
}

async function refreshActivityStatus(conversationId, labelElement) {
  if (activityStatusLoading || !labelElement?.isConnected) return;
  activityStatusLoading = true;
  try {
    const status = await api(`/conversations/${conversationId}/activity`);
    if (!labelElement.isConnected || labelElement.dataset.finished) return;
    updateActivityLabel(labelElement, status);
  } catch {
    // A falha temporária do indicador não deve interromper a geração.
  } finally {
    activityStatusLoading = false;
  }
}

function startActivityStatusPolling(conversationId, labelElement) {
  stopActivityStatusPolling();

  // Suaviza a transição entre o envio e o indicador de atividade.
  activityRevealTimer = window.setTimeout(() => {
    if (labelElement?.isConnected) {
      labelElement.closest(".activity-indicator")?.classList.add("is-visible");
    }
    activityRevealTimer = null;
  }, 400);

  refreshActivityStatus(conversationId, labelElement);
  activityStatusTimer = window.setInterval(
    () => refreshActivityStatus(conversationId, labelElement),
    750
  );
}

const MIN_REPLY_DISPLAY_MS = 1000;

async function waitForReplyDisplay(started, label) {
  if (!label.isConnected) return;
  const remaining = MIN_REPLY_DISPLAY_MS - (performance.now() - started);
  if (remaining <= 0) return;
  // A resposta já está salva. Não consultar mais o servidor durante a pausa visual.
  stopActivityStatusPolling(true);
  label.dataset.finished = "true";
  updateActivityLabel(label, { state: "finalizing" });
  await new Promise(resolve => window.setTimeout(resolve, Math.ceil(remaining)));
}

// A recuperação consulta somente o histórico; nunca repete um POST.
function classifyReplyRecovery(messages, lookup) {
  if (!Array.isArray(messages)) return "unknown";
  const users = messages.filter(message => message?.role === "user" &&
    Number.isSafeInteger(message.id) && (lookup.messageId !== undefined
      ? message.id === lookup.messageId
      : message.id > lookup.afterId && message.content === lookup.content));
  if (users.length !== 1) return "unknown";
  const user = users[0];
  if (user.generation_status === "failed") return "failed";
  if (user.generation_status === "pending") return "pending";
  if (user.generation_status !== "completed") return "unknown";
  // Uma resposta confirmada é inserida na mesma transação da pergunta.
  const next = messages.find(message => Number.isSafeInteger(message?.id) && message.id > user.id);
  return next?.role === "assistant" && next.generation_status === "completed"
    ? "completed" : "unknown";
}

async function readConversationForRecovery(conversationId, path = `/conversations/${conversationId}`) {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), 2000);
  try {
    return await api(path, {signal: controller.signal});
  } finally {
    window.clearTimeout(timer);
  }
}

async function recoverReplyFromHistory(conversationId, lookup, {
  read = () => readConversationForRecovery(conversationId),
  wait = ms => new Promise(resolve => window.setTimeout(resolve, ms)),
  available = () => sessionIsActive && activeId === conversationId,
} = {}) {
  let state = "unknown";
  for (const delay of [0, 250, 500, 1000]) {
    if (!available()) break;
    if (delay) await wait(delay);
    if (!available()) break;
    try {
      const data = await read();
      state = classifyReplyRecovery(data?.messages, lookup);
      if (state === "completed" || state === "failed") return state;
    } catch {
      // O histórico pode estar temporariamente indisponível. Não inferir falha.
    }
  }
  return state;
}

// Lightweight status reads follow the persisted user message across tabs.
async function pollPendingStatus(read, available, wait, attempts = 320) {
  for (let index = 0; index < attempts; index++) {
    if (!available()) return "cancelled";
    try {
      const result = await read();
      if (!available()) return "cancelled";
      if (result?.status === "completed" || result?.status === "failed") return result.status;
    } catch {
      // A temporary read failure never authorizes another generation.
    }
    if (index + 1 < attempts) await wait(2000);
  }
  return "pending";
}

async function followPendingHistory(watch) {
  const available = () => pendingHistoryWatch === watch && sessionIsActive
    && activeSessionToken === watch.token && activeId === watch.id
    && conversationNavigationRequest === watch.navigation;
  try {
    const result = await pollPendingStatus(
      () => readConversationForRecovery(watch.id, `/conversations/${watch.id}/messages/${watch.messageId}/status`),
      available, ms => new Promise(resolve => window.setTimeout(resolve, ms))
    );
    if (available() && (result === "completed" || result === "failed")) {
      await openConversation(watch.id);
    }
  } catch {
    // The persisted answer is still available by reopening the conversation.
  } finally {
    if (pendingHistoryWatch === watch) {
      pendingHistoryWatch = null;
      $("send-button").disabled = busy;
      $("new-chat").disabled = busy;
      $("delete-chat").disabled = busy || !activeId;
    }
  }
}

async function sendMessage(event) {
  event?.preventDefault();
  const input = $("message-input");
  const content = input.value.trim();
  if (!content || busy || pendingHistoryWatch || window.pythonConsole?.running) return;
  const started = performance.now();

  let requestConversationId = null;
  let previousMaxMessageId = 0;
  let postStarted = false;
  let persistedUserId;
  let pending = null;
  busy = true;
  $("new-chat").disabled = true;
  $("send-button").disabled = true;
  $("delete-chat").disabled = true;
  $("delete-chat").title = "Aguarde a resposta terminar antes de excluir uma conversa.";

  try {
    if (!activeId) {
      const created = await api("/conversations", { method: "POST" });
      requestConversationId = created.conversation.id;
      await openConversation(requestConversationId);
    } else {
      requestConversationId = activeId;
    }
    if (requestConversationId === null) {
      throw new Error("Não foi possível selecionar a conversa para esta mensagem.");
    }

    previousMaxMessageId = Array.from(
      $("messages").querySelectorAll('[id^="message-"]')
    ).reduce((maximum, element) => {
      const id = Number(element.id.slice("message-".length));
      return Number.isInteger(id) ? Math.max(maximum, id) : maximum;
    }, 0);

    showWelcome(false);
    const userRow = addMessage("user", content);
    input.value = "";
    input.style.height = "auto";

    pending = document.createElement("article");
    pending.className = "message assistant pending";
    const activityContent = document.createElement("div");
    activityContent.className = "message-content";
    const activity = createActivityIndicator();
    activityContent.appendChild(activity.indicator);
    pending.appendChild(activityContent);
    $("messages").appendChild(pending);
    startActivityStatusPolling(requestConversationId, activity.label);

    postStarted = true;
    const result = await api(`/conversations/${requestConversationId}/messages`, {
      method: "POST", headers: {"X-Alexia-Python": "console"}, body: JSON.stringify({ content })
    });
    persistedUserId = Number.isSafeInteger(result.user_message_id) ? result.user_message_id : undefined;
    await waitForReplyDisplay(started, activity.label);
    pending.remove();

    // A resposta fica vinculada à conversa original. Se ela deixou de estar
    // aberta, não inserimos a mensagem na conversa que estiver visível agora.
    if (activeId === requestConversationId) {
      if (userRow.isConnected) {
        userRow.id = `message-${result.user_message_id}`;
        addMessage(
          "assistant",
          result.assistant_message,
          result.assistant_message_id,
          "completed",
          null,
          true,
          null,
          "",
          "other",
          result.research_metadata
        );
      } else {
        // A conversa foi aberta novamente durante a geração; recarrega as
        // mensagens persistidas em vez de tentar reutilizar elementos removidos.
        await openConversation(requestConversationId);
      }
    }
    await loadConversations();
  } catch (error) {
    pending?.remove();
    stopActivityStatusPolling();
    if (postStarted && requestConversationId !== null) {
      const recovery = await recoverReplyFromHistory(requestConversationId, {
        messageId: persistedUserId, afterId: previousMaxMessageId, content
      });
      if (activeId === requestConversationId && sessionIsActive) {
        const known = recovery !== "unknown";
        let refreshed = false;
        if (known) {
          try {
            await openConversation(requestConversationId);
            refreshed = true;
          } catch {}
        }
        if (activeId === requestConversationId && (!refreshed || recovery === "pending")) {
          addMessage("assistant", recovery === "pending"
            ? "A pergunta foi registrada e ainda pode estar em processamento. Reabra a conversa para conferir a resposta."
            : "Não foi possível confirmar a exibição da resposta. Confira o histórico antes de reenviar a pergunta.");
        }
      }
    } else if (requestConversationId === null || activeId === requestConversationId) {
      // Nenhum envio de mensagem foi iniciado: é seguro restaurar o rascunho.
      addMessage("assistant", "Não foi possível enviar: " + error.message);
      if (!input.value.trim()) {
        input.value = content;
        input.style.height = "auto";
      }
    }
    await loadConversations().catch(() => {});
  } finally {
    stopActivityStatusPolling();
    busy = false;
    $("new-chat").disabled = !!pendingHistoryWatch;
    $("send-button").disabled = !!pendingHistoryWatch;
    $("delete-chat").disabled = !activeId;
    $("delete-chat").title = "Excluir esta conversa";
    input.focus();
  }
}

async function retryMessage(messageId) {
  if (busy || pendingHistoryWatch || !activeId || window.pythonConsole?.running) return;
  const started = performance.now();

  const conversationId = activeId;
  let pending = null;
  busy = true;
  $("new-chat").disabled = true;
  $("send-button").disabled = true;
  $("delete-chat").disabled = true;
  $("delete-chat").title = "Aguarde a nova tentativa terminar.";

  try {
    showWelcome(false);
    pending = document.createElement("article");
    pending.className = "message assistant pending";
    const activityContent = document.createElement("div");
    activityContent.className = "message-content";
    const activity = createActivityIndicator();
    activityContent.appendChild(activity.indicator);
    pending.appendChild(activityContent);
    $("messages").appendChild(pending);
    startActivityStatusPolling(conversationId, activity.label);

    await api(
      "/conversations/" + conversationId + "/messages/" + messageId + "/retry",
      { method: "POST" }
    );
    await waitForReplyDisplay(started, activity.label);
    pending.remove();
    if (activeId === conversationId) {
      await openConversation(conversationId);
    }
    await loadConversations();
  } catch (error) {
    pending?.remove();
    stopActivityStatusPolling();
    const recovery = await recoverReplyFromHistory(conversationId, {messageId});
    if (activeId === conversationId && sessionIsActive) {
      let refreshed = false;
      if (recovery !== "unknown") {
        try {
          await openConversation(conversationId);
          refreshed = true;
        } catch {}
      }
      if (activeId === conversationId && (!refreshed || recovery === "pending")) {
        addMessage("assistant", "Não foi possível confirmar a nova tentativa. Confira o histórico antes de tentar novamente.");
      }
    }
  } finally {
    stopActivityStatusPolling();
    busy = false;
    $("new-chat").disabled = !!pendingHistoryWatch;
    $("send-button").disabled = !!pendingHistoryWatch;
    $("delete-chat").disabled = !activeId;
    $("delete-chat").title = "Excluir esta conversa";
    $("message-input").focus();
  }
}

async function navigateToMessage(messageId) {
  try {
    const target = await api(`/messages/${messageId}`);
    if (activeId !== target.conversation_id) await openConversation(target.conversation_id);
    let row = document.getElementById(`message-${messageId}`);
    if (!row) {
      await openConversation(target.conversation_id);
      row = document.getElementById(`message-${messageId}`);
    }
    if (!row) throw new Error("A mensagem foi encontrada, mas não pôde ser exibida.");
    window.history.replaceState(null, "", `#${messageId}`);
    row.scrollIntoView({ behavior: "smooth", block: "center" });
    row.classList.remove("message-highlight");
    void row.offsetWidth;
    row.classList.add("message-highlight");
    window.setTimeout(() => row.classList.remove("message-highlight"), 2200);
  } catch (error) {
    alert(`Não foi possível localizar a mensagem: ${error.message}`);
  }
}

function openSearch() {
  $("search-panel").classList.remove("hidden");
  $("search-input").focus();
  $("search-input").select();
}

function closeSearch() {
  ++searchRequest;
  $("search-panel").classList.add("hidden");
}

async function runMessageSearch(event) {
  event?.preventDefault();
  const query = $("search-input").value.trim();
  const conversationId = $("search-current-only").checked ? activeId : null;
  const results = $("search-results");
  const requestId = ++searchRequest;
  results.replaceChildren();
  if (query.length < 2) {
    results.textContent = "Digite pelo menos 2 caracteres para pesquisar.";
    return;
  }
  if ($("search-current-only").checked && !conversationId) {
    results.textContent = "Abra uma conversa para pesquisar somente nela.";
    return;
  }
  results.textContent = "Pesquisando no histórico local...";
  async function page(beforeId = null) {
  try {
    const params = new URLSearchParams({q: query});
    if (conversationId !== null) params.set("conversation_id", conversationId);
    if (beforeId !== null) params.set("before_id", beforeId);
    const matches = await api("/search?" + params.toString());
    if (requestId !== searchRequest) return;
    if (beforeId === null) results.replaceChildren();
    if (!matches.length) {
      if (beforeId === null) results.textContent = "Nenhuma mensagem encontrada.";
      else results.append("Fim dos resultados.");
      return;
    }
    for (const match of matches) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "search-result";
      const heading = document.createElement("strong");
      heading.textContent = `${match.conversation_title} · #${match.id}`;
      const preview = document.createElement("span");
      preview.textContent = `${match.role === "user" ? "Você" : "AlexIA"}: ${match.snippet}`;
      button.append(heading, preview);
      button.addEventListener("click", async () => {
        closeSearch();
        await navigateToMessage(match.id);
      });
      results.appendChild(button);
    }
    if (matches.length === 50) {
      const more = document.createElement("button");
      more.type = "button";
      more.className = "search-result";
      more.textContent = "Mais resultados";
      more.addEventListener("click", () => {
        more.remove();
        page(matches[matches.length - 1].id);
      }, {once: true});
      results.appendChild(more);
    }
  } catch (error) {
    if (requestId === searchRequest) {
      if (beforeId === null) results.textContent = `Erro na pesquisa: ${error.message}`;
      else results.append(`Erro ao carregar mais: ${error.message}`);
    }
  }
  }
  await page();
}

function formatResourceMemory(value) {
  const amount = Number(value);
  if (!Number.isFinite(amount)) return "--";
  return amount >= 1024 ? (amount / 1024).toFixed(1) + " GB" : Math.round(amount) + " MB";
}

function setResourceMeter(id, value) {
  const amount = Number(value);
  const safeValue = Number.isFinite(amount) ? Math.max(0, Math.min(100, amount)) : 0;
  const bar = $(id);
  bar.style.width = safeValue + "%";
  bar.parentElement.setAttribute("aria-valuenow", String(Math.round(safeValue)));
}

async function refreshSystemResources() {
  if (resourcesLoading || document.visibilityState === "hidden") return;
  resourcesLoading = true;
  $("resources-status").textContent = "Atualizando leitura local...";
  try {
    const snapshot = await api("/system/resources");
    const cpu = snapshot.cpu || {};
    const memory = snapshot.memory || {};
    const gpu = snapshot.gpu;

    const cpuUsage = Number(cpu.usage_percent);
    $("telemetry-cpu").textContent = Number.isFinite(cpuUsage) ? Math.round(cpuUsage) + "%" : "—";
    $("cpu-usage-value").textContent = Number.isFinite(cpuUsage) ? cpuUsage.toFixed(1) + "%" : "Indisponível";
    $("cpu-detail").textContent = "Núcleos: " + (cpu.physical_cores ?? "--") + " físicos · " + (cpu.logical_cores ?? "--") + " lógicos";
    setResourceMeter("cpu-usage-bar", cpuUsage);

    const memoryUsage = Number(memory.used_percent);
    $("telemetry-memory").textContent = Number.isFinite(memoryUsage) ? Math.round(memoryUsage) + "%" : "—";
    $("memory-usage-value").textContent = Number.isFinite(memoryUsage) ? memoryUsage.toFixed(1) + "%" : "Indisponível";
    $("memory-detail").textContent = formatResourceMemory(memory.available_mb) + " disponíveis de " + formatResourceMemory(memory.total_mb);
    setResourceMeter("memory-usage-bar", memoryUsage);

    if (gpu && gpu.available) {
      const gpuUsage = Number(gpu.utilization_percent);
      const vramTotal = Number(gpu.memory_total_mb);
      const vramUsed = Number(gpu.memory_used_mb);
      const vramFree = Number(gpu.memory_free_mb);
      const vramUsage = vramTotal > 0 ? (vramUsed / vramTotal) * 100 : NaN;
      $("telemetry-gpu").textContent = Number.isFinite(gpuUsage) ? Math.round(gpuUsage) + "%" : "—";
      $("telemetry-vram").textContent = Number.isFinite(vramUsage) ? Math.round(vramUsage) + "%" : "—";
      $("gpu-name").textContent = gpu.name || "GPU detectada";
      $("gpu-usage-value").textContent = Number.isFinite(gpuUsage) ? gpuUsage.toFixed(1) + "%" : "Indisponível";
      $("gpu-memory-usage-value").textContent = Number.isFinite(vramUsage) ? vramUsage.toFixed(1) + "%" : "Indisponível";
      $("gpu-memory-detail").textContent = formatResourceMemory(vramUsed) + " usados · " + formatResourceMemory(vramFree) + " livres de " + formatResourceMemory(vramTotal);
      setResourceMeter("gpu-usage-bar", gpuUsage);
      setResourceMeter("gpu-memory-usage-bar", vramUsage);
    } else {
      $("telemetry-gpu").textContent = "—";
      $("telemetry-vram").textContent = "—";
      $("gpu-name").textContent = "GPU não detectada ou nvidia-smi indisponível";
      $("gpu-usage-value").textContent = "Indisponível";
      $("gpu-memory-usage-value").textContent = "Indisponível";
      $("gpu-memory-detail").textContent = "O monitoramento de CPU e RAM continua disponível.";
      setResourceMeter("gpu-usage-bar", 0);
      setResourceMeter("gpu-memory-usage-bar", 0);
    }

    const active = snapshot.monitoring || {};
    const enabled = ["CPU", "RAM", "GPU"].filter((name) =>
      name === "CPU" ? active.cpu : name === "RAM" ? active.memory : active.gpu
    );
    $("resources-status").textContent = "Atualizado às " +
      new Date().toLocaleTimeString("pt-BR") + " · Monitoramento ativo: " +
      (enabled.length ? enabled.join(", ") : "nenhum");
  } catch (error) {
    $("telemetry-cpu").textContent = "—";
    $("telemetry-memory").textContent = "—";
    $("telemetry-gpu").textContent = "—";
    $("telemetry-vram").textContent = "—";
    $("resources-status").textContent = "Não foi possível atualizar os recursos: " + error.message;
  } finally {
    resourcesLoading = false;
  }
}

function stopResourceMonitoring() {
  if (resourceTimer !== null) {
    window.clearInterval(resourceTimer);
    resourceTimer = null;
  }
}

function startResourceMonitoring() {
  if (!sessionIsActive || document.visibilityState === "hidden" || resourceTimer !== null) return;
  refreshSystemResources();
  resourceTimer = window.setInterval(refreshSystemResources, 5000);
}

function openResources() {
  $("resources-panel").classList.remove("hidden");
  refreshSystemResources();
}

function closeResources() {
  $("resources-panel").classList.add("hidden");
}

async function refreshResearchStatus() {
  try {
    const status = await api("/research/status");
    const tavily = status.tavily_search_configured
      ? "Tavily configurado"
      : "Tavily sem chave";
    const google = status.google_search_enabled
      ? (status.google_search_configured
          ? "Google Search habilitado (pode gerar custos)"
          : "Google Search habilitado, mas sem chave")
      : "Google Search desativado";
    const youtube = status.youtube_api_configured
      ? "YouTube Data API configurada"
      : "YouTube Data API sem chave";
    $("research-status").textContent =
      tavily + " · " + youtube + " · " + google;
  } catch (error) {
    $("research-status").textContent =
      "Não foi possível verificar a pesquisa externa: " + error.message;
  }
}

async function refreshLocalStatus() {
  try {
    const status = await api("/local/status");
    const parts = [];
    parts.push(status.runtime_installed ? "llama.cpp instalado" : "llama.cpp não encontrado");

    if (!status.model_file_exists) {
      parts.push("arquivo GGUF não encontrado");
    } else if (!status.model_installed) {
      parts.push("arquivo GGUF encontrado, mas parece incompleto");
    } else {
      parts.push("arquivo GGUF encontrado");
    }

    const loadedModelName = String(
      status.loaded_model_path || status.loaded_model_alias || ""
    ).split(/[\\/]/).filter(Boolean).pop();

    const stateMessages = {
      unreachable: "servidor sem resposta (não iniciado ou inacessível)",
      loading: "servidor em execução; modelo carregando",
      ready: "servidor pronto; modelo " + (loadedModelName || "configurado") + " carregado",
      sleeping: "servidor pronto; modelo " + (loadedModelName || "configurado") + " em suspensão",
      model_mismatch: "servidor pronto, mas usando outro modelo" + (loadedModelName ? " (" + loadedModelName + ")" : ""),
      identity_unverified: "servidor pronto, mas a identidade do modelo não foi confirmada",
      incompatible: "há um serviço na porta configurada, mas não é um llama.cpp reconhecido",
      error: "servidor respondeu com erro" + (status.server_error ? ": " + status.server_error : ""),
      configuration_error: "configuração local inválida: " + (status.server_error || "erro não identificado")
    };
    parts.push(stateMessages[status.server_state] || "estado do servidor não identificado");

    if (status.provider_ready) {
      parts.push("provedor local pronto para gerar respostas");
    } else if (["model_mismatch", "identity_unverified", "incompatible"].includes(status.server_state)) {
      parts.push("geração local bloqueada até confirmar o modelo correto");
    }

    $("local-status").textContent = parts.join(" · ");
    updateProviderNotice(status);
  } catch (error) {
    updateProviderNotice(null, true);
    $("local-status").textContent =
      "Não foi possível verificar o modelo local: " + error.message;
  }
}

async function refreshFeedbackLearningStatus() {
  const status = await api("/feedback/learning");
  $("learning-enabled").checked = status.enabled !== false;
  const feedback = status.feedback || {};
  const lessons = Array.isArray(status.lessons) ? status.lessons : [];
  const total = Number(feedback.total || 0);
  const positive = Number(feedback.positive || 0);
  const negative = Number(feedback.negative || 0);
  const applications = status.applications || {};
  const applicationTotal = Number(applications.total || 0);
  const applicationPositive = Number(applications.positive || 0);
  const applicationNegative = Number(applications.negative || 0);
  $("learning-status").textContent = status.enabled
    ? `${lessons.length} orientações · ${total} avaliações · ${applicationTotal} aplicações (${applicationPositive} úteis / ${applicationNegative} não úteis).`
    : `Desativado · ${total} avaliações preservadas.`;

  const labels = {
    "global.fact_verification": "Verificar fatos e fontes",
    "youtube.channel_identity": "Confirmar a identidade de canais e vídeos",
    "global.correction_reconciliation": "Substituir informações quando houver correção",
    "global.concise_answers": "Manter respostas proporcionais à pergunta",
    "global.avoid_repetition": "Evitar repetições sem perder detalhes úteis",
    "global.answer_relevance": "Responder ao assunto solicitado"
  };
  const list = $("learning-lessons");
  list.replaceChildren();
  for (const lesson of lessons) {
    const item = document.createElement("li");
    const title = document.createElement("span");
    title.textContent = labels[lesson.lesson_key] || lesson.lesson_key;
    const count = document.createElement("small");
    count.textContent = `${Number(lesson.evidence_count || 0)} evidência(s) · ${Number(lesson.conversation_count || 0)} conversa(s) · ${Number(lesson.application_count || 0)} aplicação(ões) · ${Number(lesson.positive_outcomes || 0)} úteis / ${Number(lesson.negative_outcomes || 0)} não úteis`;
    item.append(title, count);
    list.appendChild(item);
  }
  list.hidden = lessons.length === 0;
}

function updateProviderBadge(config) {
  const pill = $("provider-pill");
  const local = selectedProvider === "local";
  const enabled = local && config.sinapse_enabled === "true";
  pill.textContent = enabled ? "SINAPSE · LOCAL" : (local ? "MODELO LOCAL" : "DEMONSTRAÇÃO");
  pill.title = enabled
    ? "SINAPSE ativado. As respostas diretas identificam as referências locais."
    : (local ? "SINAPSE desativado" : "O SINAPSE requer o modelo local.");
}

async function loadSettings() {
  const config = await api("/config");
  $("mode-select").value = config.mode || "hybrid";
  selectedProvider = config.provider || "demo";
  $("provider-select").value = selectedProvider;
  updateSourceIconSettings(config);
  $("learning-enabled").checked = config.feedback_learning_enabled !== "false";
  $("sinapse-enabled").checked = config.sinapse_enabled === "true";
  updateProviderBadge(config);
  await refreshLocalStatus();
  await refreshResearchStatus();
  await refreshFeedbackLearningStatus();
}

async function api(path, options = {}) {
  if (!sessionIsActive || !activeSessionToken) {
    throw new Error("Esta aba não está autorizada a utilizar a AlexIA no momento.");
  }

  const headers = new Headers(options.headers || {});
  if (!headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  headers.set("X-Alexia-Session", activeSessionToken);

  const response = await fetch(`/api${path}`, { ...options, headers });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || `Erro HTTP ${response.status}`);
  return data;
}

$("resources-toggle").addEventListener("click", openResources);
$("close-resources").addEventListener("click", closeResources);
$("resources-panel").addEventListener("click", (event) => {
  if (event.target === $("resources-panel")) closeResources();
});
$("new-chat").addEventListener("click", newConversation);
$("search-toggle").addEventListener("click", openSearch);
$("close-search").addEventListener("click", closeSearch);
$("search-form").addEventListener("submit", runMessageSearch);
$("search-panel").addEventListener("click", (event) => {
  if (event.target === $("search-panel")) closeSearch();
});
window.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "f") {
    event.preventDefault();
    openSearch();
  } else if (event.key === "Escape") {
    if (!$("search-panel").classList.contains("hidden")) closeSearch();
    else if (!$("resources-panel").classList.contains("hidden")) closeResources();
  }
});
$("composer").addEventListener("submit", sendMessage);
$("message-input").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    sendMessage();
  }
});
$("message-input").addEventListener("input", (event) => {
  event.target.style.height = "auto";
  event.target.style.height = `${Math.min(event.target.scrollHeight, 180, window.innerHeight * .3)}px`;
});
$("delete-chat").addEventListener("click", async () => {
  if (busy || pendingHistoryWatch || !activeId || !confirm("Excluir esta conversa permanentemente?")) return;
  const conversationId = activeId;
  $("delete-chat").disabled = true;
  try {
    await api(`/conversations/${conversationId}`, { method: "DELETE" });
    if (activeId === conversationId) {
      activeId = null;
      window.pythonConsole?.stop();
      $("messages").replaceChildren();
      showWelcome(true);
    }
    await loadConversations();
  } catch (error) {
    alert(`Não foi possível excluir: ${error.message}`);
  } finally {
    $("delete-chat").disabled = busy || !activeId;
  }
});
$("settings-toggle").addEventListener("click", async () => {
  $("settings-panel").classList.remove("hidden");
  try {
    await refreshLocalStatus();
    await refreshResearchStatus();
    await refreshFeedbackLearningStatus();
  } catch (error) {
    $("learning-status").textContent = error.message;
  }
});
$("shutdown-app").addEventListener("click", async () => {
  const button = $("shutdown-app");
  const feedback = $("shutdown-feedback");

  if (!sessionIsActive || !activeSessionToken) {
    feedback.textContent = "Esta aba não está controlando a AlexIA.";
    return;
  }
  if (!confirm("Encerrar a AlexIA e parar o servidor local? Todas as abas abertas da AlexIA serão fechadas.")) {
    return;
  }

  button.disabled = true;
  feedback.textContent = "Verificando se há uma resposta em andamento...";
  try {
    await api("/shutdown", { method: "POST" });
    sessionShutdownRequested = true;
    sessionIsActive = false;
    activeSessionToken = null;
    stopResourceMonitoring();
    updateSessionOverlay(
      "Encerrando a AlexIA",
      "O modelo local e o servidor da aplicação estão sendo encerrados. Você já pode fechar esta aba."
    );
  } catch (error) {
    feedback.textContent = error.message;
    button.disabled = false;
  }
});
$("close-settings").addEventListener("click", () => $("settings-panel").classList.add("hidden"));
$("settings-panel").addEventListener("click", (event) => {
  if (event.target === $("settings-panel")) $("settings-panel").classList.add("hidden");
});
$("save-settings").addEventListener("click", async () => {
  try {
    const config = await api("/config", {
      method: "PUT",
      body: JSON.stringify({
        mode: $("mode-select").value,
        provider: $("provider-select").value,
        feedback_learning_enabled: $("learning-enabled").checked,
        sinapse_enabled: $("sinapse-enabled").checked,
        source_icons_enabled: $("source-icons-enabled").checked
      })
    });
    window.pythonConsole?.stop();
    selectedProvider = config.provider || "demo";
    updateSourceIconSettings(config);
    updateProviderBadge(config);
    $("settings-feedback").textContent = selectedProvider === "local"
      ? (config.sinapse_enabled === "true" ? "Preferências salvas. SINAPSE ativado." : "Preferências salvas. SINAPSE desativado.")
      : "Preferências salvas. A AlexIA usará o provider de demonstração.";
    await refreshLocalStatus();
    await refreshFeedbackLearningStatus();
  } catch (error) {
    $("settings-feedback").textContent = error.message;
  }
});
$("reset-learning").addEventListener("click", async () => {
  const confirmed = window.confirm(
    "Reiniciar as orientações aprendidas? O histórico de avaliações será preservado."
  );
  if (!confirmed) return;
  const button = $("reset-learning");
  button.disabled = true;
  try {
    await api("/feedback/learning", { method: "DELETE" });
    await refreshFeedbackLearningStatus();
    $("settings-feedback").textContent = "Orientações aprendidas reiniciadas. As avaliações originais foram preservadas.";
  } catch (error) {
    $("settings-feedback").textContent = "Não foi possível reiniciar o aprendizado: " + error.message;
  } finally {
    button.disabled = false;
  }
});
$("mobile-menu").addEventListener("click", () => {
  setSidebarOpen(!$("sidebar").classList.contains("open"));
  if ($("sidebar").classList.contains("open")) $("close-sidebar").focus();
});
$("close-sidebar").addEventListener("click", () => {
  setSidebarOpen(false);
  $("mobile-menu").focus();
});

async function initializeApplication() {
  try {
    const health = await api("/health");
    $("server-status").textContent = health.status === "ok" ? "Online" : "Indisponível";
    const conversations = await loadConversations();
    await loadSettings();
    showWelcome(true);
    const pending = conversations.find(item => item.pending_message_id);
    if (pending) await openConversation(pending.id);
    const initialMessageHash = window.location.hash.match(/^#(\d+)$/);
    if (initialMessageHash) await navigateToMessage(Number(initialMessageHash[1]));
    startResourceMonitoring();
  } catch (error) {
    sessionInitialized = false;
    sessionIsActive = false;
    activeSessionToken = null;
    $("server-status").textContent = "Offline";
    updateSessionOverlay(
      "Não foi possível carregar a AlexIA",
      "A sessão está conectada, mas a interface não conseguiu carregar os dados.",
      error.message
    );
    if (sessionSocket && sessionSocket.readyState === WebSocket.OPEN) {
      sessionSocket.close(1011, "Falha ao iniciar a interface");
    } else {
      scheduleSessionReconnect();
    }
  }
}

// A sessão é estabelecida antes de carregar qualquer conversa ou permitir uso da API.
connectApplicationSession();

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "hidden") stopResourceMonitoring();
  else if (sessionIsActive) startResourceMonitoring();
});
window.addEventListener("pagehide", () => {
  stopResourceMonitoring();
  if (sessionSocket && sessionSocket.readyState === WebSocket.OPEN) {
    try {
      sessionSocket.send(JSON.stringify({ type: "pagehide" }));
    } catch {}
    try {
      sessionSocket.close(1000, "pagehide");
    } catch {}
  }
}, { once: true });

window.addEventListener("pageshow", () => {
  if (
    !sessionShutdownRequested &&
    (!sessionSocket || sessionSocket.readyState === WebSocket.CLOSED)
  ) {
    connectApplicationSession();
  }
});
