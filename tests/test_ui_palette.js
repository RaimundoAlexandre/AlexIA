const assert = require("node:assert/strict");
const { test } = require("node:test");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const root = path.join(__dirname, "../frontend");
const css = fs.readFileSync(path.join(root, "assets/style.css"), "utf8");
const app = fs.readFileSync(path.join(root, "assets/app.js"), "utf8");
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");

const tokens = Object.fromEntries([...css.matchAll(/--([\w-]+):\s*(#[a-f\d]{3,6})(?=\s*[;}])/gi)]
  .map((m) => [m[1], m[2].toLowerCase()]));
const luminance = (hex) => {
  const h = hex.slice(1);
  const full = h.length === 3 ? [...h].map(c => c + c).join("") : h;
  const [r, g, b] = full.match(/../g).map(c => parseInt(c, 16) / 255)
    .map(v => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
  return .2126 * r + .7152 * g + .0722 * b;
};
const contrast = (a, b) => {
  const values = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (values[0] + .05) / (values[1] + .05);
};

test("official palette and browser theme use the approved colors", () => {
  for (const [name, value] of Object.entries({
    "graphite-base": "#101720",
    "graphite-secondary": "#19232f",
    "synapse-blue": "#2868bd",
    "cognitive-cyan": "#39bdf8",
    "neural-violet": "#a78bfa",
  })) {
    assert.equal(tokens[name], value);
    assert.equal([...css.matchAll(new RegExp("--" + name + "\\s*:", "g"))].length, 1);
  }
  assert.ok(html.includes('name="theme-color" content="#101720"'));
  assert.ok(html.includes("<title>AlexIA</title>"));
});

test("key text/background pairs meet WCAG AA 4.5:1", () => {
  for (const [fg, bg] of [
    ["action-text","synapse-blue"], ["action-text","action-hover"],
    ["text","graphite-base"], ["text","graphite-secondary"],
    ["muted","graphite-base"], ["muted","graphite-secondary"],
    ["subtle","graphite-base"], ["subtle","graphite-secondary"],
    ["cognitive-cyan","graphite-base"], ["cognitive-cyan","graphite-secondary"],
    ["neural-violet","graphite-base"], ["neural-violet","graphite-secondary"],
  ]) assert.ok(contrast(tokens[fg], tokens[bg]) >= 4.5, fg + " / " + bg);
  assert.ok(contrast(tokens["line-strong"], tokens["graphite-secondary"]) >= 3);
});

test("activity tones follow real state, reset on transition, and retain text", () => {
  const start = app.indexOf("const ACTIVITY_LABELS =");
  const end = app.indexOf("async function refreshActivityStatus(", start);
  assert.ok(start >= 0 && end > start);
  const ctx = vm.createContext({});
  vm.runInContext(app.slice(start, end), ctx);
  const label = { textContent: "", dataset: {} };
  for (const [state, tone, text] of [
    ["preparing","processing","Preparando sua pergunta..."],
    ["memory_lookup","memory","Consultando a memória da conversa..."],
    ["knowledge_lookup","memory","Consultando a memória de conhecimento..."],
    ["web_search","processing","Pesquisando na internet..."],
    ["source_compare","processing","Comparando informações entre fontes..."],
    ["verification","processing","Verificando os resultados..."],
    ["analysis","processing","Pensando..."],
    ["memory_lookup","memory","Consultando a memória da conversa..."],
    ["finalizing","processing","Organizando a resposta..."],
    ["<script>","processing","Pensando..."],
  ]) {
    ctx.updateActivityLabel(label, { state });
    assert.equal(label.dataset.tone, tone);
    assert.equal(label.textContent, text);
  }
  ctx.updateActivityLabel(label, null);
  assert.equal(label.dataset.tone, "processing");
  assert.equal(label.textContent, "Preparando sua pergunta...");
});
