const assert = require("node:assert/strict");
const { test } = require("node:test");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const app = fs.readFileSync(path.join(__dirname, "../frontend/assets/app.js"), "utf8");
const css = fs.readFileSync(path.join(__dirname, "../frontend/assets/style.css"), "utf8");
const start = app.indexOf("const MESSAGE_COLORS =");
const end = app.indexOf("function attachMessageFeedback(", start);
assert.ok(start >= 0 && end > start);

// Minimal DOM double: tests the actual renderer's element/text-node calls.
class Node {
  constructor(tagName, text = "") {
    this.tagName = tagName;
    this.nodeType = tagName ? 1 : 3;
    this.children = [];
    this.className = "";
    this.text = text;
  }
  get childNodes() { return this.children; }
  appendChild(node) { this.children.push(node); node.parentElement = this; return node; }
  // The Markdown renderer also checks standalone source-link paragraphs.
  // Support its tag selector without replacing or skipping that code path.
  querySelectorAll(tag) {
    return this.children.flatMap(child => [
      ...(child.tagName === tag.toUpperCase() ? [child] : []),
      ...child.querySelectorAll(tag),
    ]);
  }
  get textContent() { return this.text + this.children.map(n => n.textContent).join(""); }
  set textContent(value) { this.text = value; this.children = []; }
  addEventListener() {}
}
const ctx = vm.createContext({
  document: { createElement: name => new Node(name.toUpperCase()), createTextNode: text => new Node(null, text) },
  window: { location: { origin: "https://alexia.test", pathname: "/" } },
  URL
});
vm.runInContext(app.slice(start, end), ctx);
const render = content => {
  const root = new Node("DIV");
  ctx.renderMarkdown(root, content);
  return root;
};
const walk = node => [node, ...node.children.flatMap(walk)];
const spans = root => walk(root).filter(node => node.tagName === "SPAN");

const colors = ["red", "blue", "green", "yellow", "orange", "purple", "pink",
  "cyan", "teal", "lime", "white", "gray", "success", "warning", "error", "info", "muted"];
for (const color of colors) {
  test("allowlisted color: " + color, () => {
    const root = render("Antes [color=" + color + "]coração[/color] depois");
    assert.equal(root.textContent, "Antes coração depois");
    assert.equal(spans(root).length, 1);
    assert.equal(spans(root)[0].className, "message-color-" + color);
    assert.ok(css.includes(".message.assistant .message-body .message-color-" + color));
  });
}

test("four distinct colors, headings, tables, quotes, lists and emphasis", () => {
  const root = render("# [color=red]Sol[/color]\n\n| Nome | Valor |\n| --- | --- |\n| [color=blue]céu[/color] | **[color=green]folha[/color]** |\n\n> [color=yellow]**luz**[/color]\n\n- [color=orange]*fogo*[/color]");
  assert.deepEqual(spans(root).map(n => n.textContent), ["Sol", "céu", "folha", "luz", "fogo"]);
  assert.equal(walk(root).filter(n => n.tagName === "STRONG").length, 2);
  assert.equal(walk(root).filter(n => n.tagName === "EM").length, 1);
});

for (const value of [
  "[color=unknown]texto[/color]",
  "[color=#f00]texto[/color]",
  '[color=red" onclick="alert(1)]texto[/color]',
  "[color=red]sem fechamento",
  "[/color]",
  "[color=red][/color]",
  "[color=red]a[color=blue]b[/color]c[/color]"
]) {
  test("invalid markup stays literal: " + value, () => {
    const root = render(value);
    assert.equal(root.textContent, value);
    assert.equal(spans(root).length, 0);
  });
}

test("inline and fenced code preserve literal markup", () => {
  const literal = "[color=red]x[/color]";
  const root = render("`" + literal + "`\n\n```text\n" + literal + "\n```");
  assert.equal(spans(root).length, 0);
  assert.deepEqual(walk(root).filter(n => n.tagName === "CODE").map(n => n.textContent), [literal, literal]);
});

test("HTML is text and dangerous URL cannot become a link", () => {
  const value = '<img src=x onerror=alert(1)> [x](javascript:alert(1))';
  const root = render("[color=red]" + value + "[/color]");
  assert.equal(root.textContent, value);
  assert.equal(walk(root).filter(n => ["IMG", "A", "SCRIPT"].includes(n.tagName)).length, 0);
});

test("ordinary Markdown links and emphasis still work", () => {
  const root = render("**forte** *ênfase* ~~riscado~~ [Python](https://python.org)");
  assert.deepEqual(walk(root).filter(n => ["STRONG", "EM", "DEL", "A"].includes(n.tagName)).map(n => n.tagName),
    ["STRONG", "EM", "DEL", "A"]);
});

test("adjacent spans render independently; large malformed input terminates", () => {
  const root = render("[color=red]um[/color][color=blue]dois[/color]");
  assert.deepEqual(spans(root).map(n => n.textContent), ["um", "dois"]);
  const invalid = "[color=red]".repeat(10000);
  assert.equal(render(invalid).textContent, invalid);
});

test("WCAG contrast against message, table and temporary highlight backgrounds", () => {
  const luminance = hex => {
    const channels = hex.match(/../g).map(x => parseInt(x, 16) / 255)
      .map(v => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
    return channels[0] * 0.2126 + channels[1] * 0.7152 + channels[2] * 0.0722;
  };
  const contrast = (a, b) => {
    const values = [luminance(a), luminance(b)].sort((x, y) => y - x);
    return (values[0] + 0.05) / (values[1] + 0.05);
  };
  for (const name of colors) {
    const normal = css.match(new RegExp("\\.message\\.assistant \\.message-body \\.message-color-" + name + "(?=[,{])[^{}]*\\{color:#([0-9a-f]{6})\\}"))?.[1];
    const highlighted = css.match(new RegExp("\\.message\\.assistant\\.message-highlight \\.message-body \\.message-color-" + name + "(?=[,{])[^{}]*\\{color:#([0-9a-f]{6})\\}"))?.[1] || normal;
    assert.ok(normal, name);
    for (const bg of ["0d1118", "202c3b", "303030"]) assert.ok(contrast(normal, bg) >= 4.5, name + " / " + bg);
    assert.ok(contrast(highlighted, "34465d") >= 4.5, name + " / highlight");
  }
});

test("Markdown link labels resembling color markers remain links", () => {
  const root = render("[color=red](https://python.org)");
  assert.equal(spans(root).length, 0);
  assert.equal(walk(root).filter(n => n.tagName === "A").length, 1);
});

test("unfinished color never disables Markdown or literal code later in the same paragraph", () => {
  const root = render("[color=red]sem fechamento **negrito** e `código`");
  assert.equal(root.textContent, "[color=red]sem fechamento negrito e código");
  assert.equal(spans(root).length, 0);
  assert.deepEqual(walk(root).filter(n => ["STRONG", "CODE"].includes(n.tagName)).map(n => n.textContent),
    ["negrito", "código"]);
});

test("nested colors hidden inside emphasis cannot be partially applied", () => {
  const root = render("[color=red]A **[color=blue]B[/color]** C[/color]");
  assert.equal(spans(root).length, 0);
  assert.equal(root.textContent, "[color=red]A [color=blue]B[/color] C[/color]");
  assert.equal(walk(root).filter(n => n.tagName === "STRONG").length, 1);
});

test("a completed color can be immediately followed by parenthetical text", () => {
  const root = render("[color=blue]Céu[/color](exemplo)");
  assert.equal(root.textContent, "Céu(exemplo)");
  assert.equal(spans(root).length, 1);
  assert.equal(walk(root).filter(n => n.tagName === "A").length, 0);
});

test("a standalone malformed color pair does not remove formatting in its body", () => {
  const root = render("[color=missing]**texto** e `código`[/color]");
  assert.equal(root.textContent, "[color=missing]texto e código[/color]");
  assert.equal(spans(root).length, 0);
  assert.deepEqual(walk(root).filter(n => ["STRONG", "CODE"].includes(n.tagName)).map(n => n.textContent),
    ["texto", "código"]);
});

test("multi-backtick inline code cannot activate color markup, including shorter ticks", () => {
  const root = render("``a ` [color=red]literal[/color] b`` e [color=green]válido[/color]");
  assert.deepEqual(spans(root).map(n => n.textContent), ["válido"]);
  assert.equal(walk(root).filter(n => n.tagName === "CODE")[0].textContent, "a ` [color=red]literal[/color] b");
});

test("a closing color cannot swallow a following colored span inside parentheses", () => {
  const root = render("[color=red]um[/color]([color=blue]dois[/color])");
  assert.equal(root.textContent, "um(dois)");
  assert.deepEqual(spans(root).map(n => n.textContent), ["um", "dois"]);
});

test("long fences and info strings preserve literal code without enabling execution", () => {
  const literal = "[color=red]x[/color]";
  const root = render("````text\n" + literal + "\n```\n" + literal + "\n````\n\n~~~text extra\n" + literal + "\n~~~");
  assert.equal(spans(root).length, 0);
  assert.deepEqual(walk(root).filter(n => n.tagName === "CODE").map(n => n.textContent),
    [literal + "\n```\n" + literal, literal]);
});

test("incomplete block markers advance the renderer", () => {
  const root = render("# \n- \n1. \n\n[color=red]texto[/color]");
  assert.equal(spans(root).length, 1);
});

test("monospaced text art preserves leading spaces, Unicode and line breaks", () => {
  const drawing = "  ♥   ♥\n ♥♥♥ ♥♥♥\n  ♥♥♥♥♥\n    ♥";
  const root = render("```text\n" + drawing + "\n```");
  const code = walk(root).filter(n => n.tagName === "CODE")[0];
  assert.equal(code.textContent, drawing);
  assert.equal(spans(root).length, 0);
});

test("colored text-art fence preserves every character and applies only a palette class", () => {
  const art = "  ***   ***\n **  ***  **\n  **     **\n      *";
  const root = render("```text-art-coracao-7-outline-red-01\n" + art + "\n```");
  const code = walk(root).find(n => n.tagName === "CODE");
  assert.equal(code.textContent, art);
  assert.ok(code.className.split(" ").includes("message-color-red"));
  assert.equal(spans(root).length, 0);
});

test("text-art palette and invalid metadata do not enable code execution or HTML", () => {
  const body = "  *  *\n ** **\n   *";
  let calls = 0;
  ctx.window.pythonConsole = { decorate: () => calls++ };
  try {
    for (const color of [...colors, "none", "unknown"]) {
      const root = render("```text-art-coracao-7-outline-" + color + "-01\n" + body + "\n```");
      const code = walk(root).find(n => n.tagName === "CODE");
      assert.equal(code.textContent, body);
      assert.equal(code.className.includes("message-color-"), colors.includes(color));
    }
    for (const header of ["text-art-coracao-99-outline-red-01", "text-art-coracao-7-outline-red-01 onclick=alert(1)",
                          "text-art-unknown-7-outline-red-01", "text-art-coracao-7-outline-red-02"]) {
      const root = render("```" + header + "\n<img src=x onerror=alert(1)>\n```");
      const code = walk(root).find(n => n.tagName === "CODE");
      assert.equal(code.textContent, "<img src=x onerror=alert(1)>");
      assert.ok(!code.className.includes("message-color-"));
      assert.equal(walk(root).filter(n => n.tagName === "IMG").length, 0);
    }
    assert.equal(calls, 0);
  } finally {
    delete ctx.window.pythonConsole;
  }
});

test("custom drawings preserve exact line geometry and apply only the allowed color", () => {
  const body = "  *****     *****\n *******   *******\n*******************\n         *";
  for (const color of [...colors, "none", "invalid"]) {
    const root = render("```text-art-custom-" + color + "\n" + body + "\n```");
    const code = walk(root).find(n => n.tagName === "CODE");
    assert.equal(code.textContent, body);
    assert.equal(code.className.includes("message-color-"), colors.includes(color));
  }
});

test("bold edit of a colored word preserves both formatting layers", () => {
  const root = render("[color=yellow]**Jesus**[/color]");
  const span = spans(root)[0];
  assert.equal(span.className, "message-color-yellow");
  assert.equal(span.textContent, "Jesus");
  assert.equal(walk(span).filter(n => n.tagName === "STRONG").length, 1);
});

test("partial emphasis on one colored word preserves spelling and selected edge", () => {
  for (const [body, expected] of [["**D**inossauro", "D"], ["Dinossaur**o**", "o"]]) {
    const root = render("[color=red]" + body + "[/color]");
    const span = spans(root)[0];
    assert.equal(span.className, "message-color-red");
    assert.equal(span.textContent, "Dinossauro");
    assert.deepEqual(walk(span).filter(n => n.tagName === "STRONG").map(n => n.textContent), [expected]);
  }
});


// Snapshots of the T107/T108 API replies (13-row geometry). The JavaScript
// renderer must not reinterpret their asterisks or strip indentation.
test("T107/T108 heart raster stays literal in preformatted monospace markup", () => {
  const specimens = [
  "```text-art-coracao-13-fill-none-00\n     *****     *****\n  ********** **********\n ***********************\n ***********************\n ***********************\n ***********************\n  *********************\n   *******************\n    *****************\n     ***************\n        *********\n          *****\n            *\n```",
  "```text-art-coracao-13-outline-none-00\n     *****     *****\n  ***     ** **     ***\n *          *          *\n *                     *\n *                     *\n *                     *\n  *                   *\n   *                 *\n    *               *\n     ***         ***\n        **     **\n          ** **\n            *\n```"
];
  let decorations = 0;
  ctx.window.pythonConsole = { decorate: () => decorations++ };
  try {
    for (const reply of specimens) {
      const expected = reply.split("\n").slice(1, -1).join("\n");
      const root = render(reply);
      const pre = walk(root).find(node => node.tagName === "PRE");
      assert.ok(pre);
      assert.equal(pre.children.length, 1);
      assert.equal(pre.children[0].tagName, "CODE");
      assert.equal(pre.children[0].className, "language-text");
      assert.equal(pre.children[0].textContent, expected);
      assert.equal(pre.children[0].textContent.split("\n").length, 13);
      assert.equal(spans(root).length, 0);
      assert.equal(walk(root).filter(node => node.tagName === "EM").length, 0);
    }
    assert.equal(decorations, 0);
    // Validate the shipped CSS declarations, not a real browser's computed
    // styles or operating-system clipboard.
    assert.match(css, /\.message-body code\s*\{[^}]*font-family:[^}]*monospace/);
    assert.match(css, /\.message-body pre code\s*\{[^}]*white-space:\s*pre(?:;|\})/);
    assert.match(css, /\.message-body pre\s*\{[^}]*overflow-x:\s*auto(?:;|\})/);
  } finally {
    delete ctx.window.pythonConsole;
  }
});


test("music lookup candidates render clickable service-specific destinations", () => {
  const video = "https://www.youtube.com/watch?v=Exemplo_001";
  const track = "https://open.spotify.com/track/AAAAAAAAAAAAAAAAAAAAAA";
  const root = render("**YouTube**\n\n- Gravação de teste — [Abrir no YouTube](" + video
    + ")\n\n**Spotify**\n\n- Canção fictícia — artista indicado no resultado: Artista Fictício — [Abrir no Spotify]("
    + track + ")");
  const links = walk(root).filter(node => node.tagName === "A");
  assert.deepEqual(links.map(link => link.href), [video, track]);
  assert.deepEqual(links.map(link => link.textContent), ["Abrir no YouTube", "Abrir no Spotify"]);
  assert.ok(links.every(link => link.target === "_blank" && link.rel === "noopener noreferrer"));
});

test("full table cell text is colored, not a separate marker", () => {
  const root = render("| Perspectiva | Explicação |\n| --- | --- |\n| [color=blue]Ciência[/color] | [color=green]Evidência observável[/color] |\n| [color=purple]Crença[/color] | [color=yellow]Tradição cultural[/color] |");
  const cells = walk(root).filter(n => n.tagName === "TD");
  assert.equal(cells.length, 4);
  for (const cell of cells) {
    const colored = spans(cell);
    assert.equal(colored.length, 1);
    assert.ok(colored[0].className.startsWith("message-color-"));
    assert.equal(cell.textContent, colored[0].textContent);
    assert.ok(!cell.textContent.includes("[color="));
  }
});
