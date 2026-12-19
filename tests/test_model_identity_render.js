const assert = require("node:assert/strict");
const { test } = require("node:test");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

// Exercise the shipped Markdown renderer, without loading the runtime or
// starting browser/session polling. The fixture models only the DOM operations
// needed by ordinary paragraphs and inline/fenced code.
const app = fs.readFileSync(path.join(__dirname, "../frontend/assets/app.js"), "utf8");
const start = app.indexOf("const MESSAGE_COLORS =");
const end = app.indexOf("function attachMessageFeedback(", start);
assert.ok(start >= 0 && end > start);

class Node {
  constructor(tagName, text = "") {
    this.tagName = tagName;
    this.nodeType = tagName ? 1 : 3;
    this.children = [];
    this.text = text;
    this.className = "";
  }
  get childNodes() { return this.children; }
  appendChild(node) { this.children.push(node); node.parentElement = this; return node; }
  get textContent() { return this.text + this.children.map(child => child.textContent).join(""); }
  set textContent(text) { this.text = text; this.children = []; }
  querySelectorAll(tag) {
    return this.children.flatMap(child => [
      ...(child.tagName === tag.toUpperCase() ? [child] : []),
      ...child.querySelectorAll(tag),
    ]);
  }
}
const ctx = vm.createContext({
  document: {
    createElement: name => new Node(name.toUpperCase()),
    createTextNode: text => new Node(null, text),
  },
  window: { location: { origin: "http://127.0.0.1:8765", pathname: "/" } },
  URL,
});
vm.runInContext(app.slice(start, end), ctx);

test("model filename and absolute path retain underscores and spaces in rendered code", () => {
  const model = "Qwen3-8B-Q4_K_M.gguf";
  const location = "C:\\Pasta de teste\\Modelos\\" + model;
  for (const content of [
    "O modelo carregado atualmente é `" + model + "`.",
    "Caminho do arquivo de modelo configurado:\n\n```text\n" + location + "\n```\n\nO arquivo foi encontrado nesse caminho.",
  ]) {
    const root = new Node("DIV");
    ctx.renderMarkdown(root, content);
    const codes = root.querySelectorAll("code");
    assert.equal(codes.length, 1);
    assert.equal(codes[0].textContent, content.includes("Caminho") ? location : model);
    assert.equal(root.querySelectorAll("em").length, 0);
  }
});
