const $ = (id) => document.getElementById(id);
let activeId = null;
let busy = false;

async function api(path, options = {}) {
  const response = await fetch(`/api${path}`, {
    headers: { "Content-Type": "application/json" }, ...options
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || `Erro HTTP ${response.status}`);
  return data;
}

function addMessage(role, content) {
  const row = document.createElement("article");
  row.className = `message ${role}`;
  const avatar = document.createElement("div");
  avatar.className = "avatar";
  avatar.textContent = role === "user" ? "V" : "A";
  const wrapper = document.createElement("div");
  wrapper.className = "message-content";
  const label = document.createElement("div");
  label.className = "message-role";
  label.textContent = role === "user" ? "Você" : "AlexIA · Demonstração";
  const body = document.createElement("div");
  body.textContent = content;
  wrapper.append(label, body);
  row.append(avatar, wrapper);
  $("messages").appendChild(row);
  row.scrollIntoView({ behavior: "smooth", block: "end" });
}

function showWelcome(show) {
  $("welcome").style.display = show ? "block" : "none";
  $("messages").style.display = show ? "none" : "flex";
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
}

async function openConversation(id) {
  const data = await api(`/conversations/${id}`);
  activeId = id;
  $("messages").replaceChildren();
  showWelcome(data.messages.length === 0);
  data.messages.forEach((m) => addMessage(m.role, m.content));
  await loadConversations();
  $("sidebar").classList.remove("open");
}

async function newConversation() {
  const data = await api("/conversations", { method: "POST" });
  await openConversation(data.conversation.id);
  $("message-input").focus();
}

async function sendMessage(event) {
  event?.preventDefault();
  const input = $("message-input");
  const content = input.value.trim();
  if (!content || busy) return;
  try {
    if (!activeId) await newConversation();
    busy = true;
    $("send-button").disabled = true;
    showWelcome(false);
    addMessage("user", content);
    input.value = "";
    input.style.height = "auto";

    const pending = document.createElement("article");
    pending.className = "message";
    pending.id = "pending";
    const avatar = document.createElement("div");
    avatar.className = "avatar";
    avatar.textContent = "A";
    const text = document.createElement("div");
    text.className = "message-content";
    text.textContent = "AlexIA está preparando a resposta demonstrativa...";
    pending.append(avatar, text);
    $("messages").appendChild(pending);

    const result = await api(`/conversations/${activeId}/messages`, {
      method: "POST", body: JSON.stringify({ content })
    });
    $("pending")?.remove();
    addMessage("assistant", result.assistant_message);
    await loadConversations();
  } catch (error) {
    $("pending")?.remove();
    addMessage("assistant", `Não foi possível enviar a mensagem: ${error.message}`);
  } finally {
    busy = false;
    $("send-button").disabled = false;
    input.focus();
  }
}

async function loadSettings() {
  const config = await api("/config");
  $("mode-select").value = config.mode || "hybrid";
  $("provider-select").value = config.provider || "demo";
}

$("new-chat").addEventListener("click", newConversation);
$("composer").addEventListener("submit", sendMessage);
$("message-input").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    sendMessage();
  }
});
$("message-input").addEventListener("input", (event) => {
  event.target.style.height = "auto";
  event.target.style.height = `${Math.min(event.target.scrollHeight, 180)}px`;
});
$("delete-chat").addEventListener("click", async () => {
  if (!activeId || !confirm("Excluir esta conversa permanentemente?")) return;
  try {
    await api(`/conversations/${activeId}`, { method: "DELETE" });
    activeId = null;
    $("messages").replaceChildren();
    showWelcome(true);
    await loadConversations();
  } catch (error) {
    alert(`Não foi possível excluir: ${error.message}`);
  }
});
$("settings-toggle").addEventListener("click", () => $("settings-panel").classList.remove("hidden"));
$("close-settings").addEventListener("click", () => $("settings-panel").classList.add("hidden"));
$("settings-panel").addEventListener("click", (event) => {
  if (event.target === $("settings-panel")) $("settings-panel").classList.add("hidden");
});
$("save-settings").addEventListener("click", async () => {
  try {
    await api("/config", {
      method: "PUT",
      body: JSON.stringify({ mode: $("mode-select").value, provider: $("provider-select").value })
    });
    $("settings-feedback").textContent =
      "Preferências salvas. As respostas continuam em demonstração nesta versão.";
  } catch (error) {
    $("settings-feedback").textContent = error.message;
  }
});
$("mobile-menu").addEventListener("click", () => $("sidebar").classList.toggle("open"));

(async function initialize() {
  try {
    const health = await api("/health");
    $("server-status").textContent = health.status === "ok" ? "Online" : "Indisponível";
    await loadConversations();
    await loadSettings();
    showWelcome(true);
  } catch (error) {
    $("server-status").textContent = "Offline";
    $("welcome").querySelector("p").textContent =
      "Não foi possível conectar ao servidor local. Feche e inicie a AlexIA novamente.";
  }
})();
