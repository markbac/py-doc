// techwright's own Markdown, as the web editor marks it (src/marks.js).

import { test } from "node:test";
import assert from "node:assert";
import { directiveAt, scan, tooltip } from "../src/marks.js";

// Each mark as "class:text", in order
const marked = (text) => scan(text).marks.map((m) => `${m.cls}:${text.slice(m.from, m.to)}`);

test("a directive is marked part by part, and one techwright does not know stands out", () => {
  assert.deepStrictEqual(marked("[[INCLUDE: a.md]]"), ["bracket:[[", "directive:INCLUDE", "bracket:: ", "path:a.md", "bracket:]]"]);
  assert.deepStrictEqual(marked("[[IF: draft]]"), ["bracket:[[", "condition:IF", "bracket:: ", "argument:draft", "bracket:]]"]);
  assert.deepStrictEqual(marked("[[LANDSCAPEE]]"), ["bracket:[[", "unknown:LANDSCAPEE", "bracket:]]"]);
});

test("a directive is a line of its own: [[...]] in a sentence is a link", () => {
  assert.deepStrictEqual(marked("See [[LANDSCAPE]] here."), []);
  assert.deepStrictEqual(marked("[[LANDSCAPE]] and more"), []);
});

test("variables, callouts, divs and attributes", () => {
  assert.deepStrictEqual(marked("Version {{version}}."), ["variable:{{version}}"]);
  assert.deepStrictEqual(marked("> [!WARNING]"), ["callout:[!WARNING]"]);
  assert.deepStrictEqual(marked("> **Note:** text"), ["callout:**Note:**"]);
  assert.deepStrictEqual(marked("::: notes"), ["div::::", "div-name: notes"]);
  assert.deepStrictEqual(marked("## Heading {#id .class}"), ["attributes:{#id .class}"]);
  assert.deepStrictEqual(marked("[text](a.md){width=50%}"), ["attributes:{width=50%}"]);
});

test("nothing is marked in fenced or inline code, and fenced lines get a background", () => {
  const text = "```\n[[LANDSCAPE]]\n{{x}}\n```\n`{{y}}` {{z}}";
  assert.deepStrictEqual(marked(text), ["variable:{{z}}"]);
  assert.deepStrictEqual(scan(text).code, [0, 4, 18, 24]);
});

test("the cells of a [[LISTTABLE]] table, up to a line that is not a row", () => {
  const text = "[[LISTTABLE]]\n| a | {bg=EEE} b |\n|^| [[BLOCK: pic]] |\n\n| c |";
  const cells = marked(text).filter((m) => /^(cell|merge|attributes):/.test(m));
  assert.deepStrictEqual(cells, ["cell:|", "cell:|", "attributes: {bg=EEE}", "cell:|", "cell:|", "merge:^", "cell:|", "cell:|"]);
  assert.ok(marked(text).includes("argument:pic"));
});

test("a directive's hover says what it does", () => {
  assert.deepStrictEqual(directiveAt("[[PAGEBREAK]]"), { name: "PAGEBREAK", from: 2, to: 11 });
  assert.strictEqual(directiveAt("text"), null);
  assert.strictEqual(tooltip("PAGEBREAK"), "A page break, or a new slide in a deck");
  assert.strictEqual(tooltip("NOPE"), "[[NOPE]] is not a techwright directive");
});

test("anything else in [[...]] is a wiki link, outside code", () => {
  assert.deepStrictEqual(marked("See [[Install guide]] and [[Install#Windows|Windows]]."), ["wikilink:[[Install guide]]", "wikilink:[[Install#Windows|Windows]]"]);
  assert.deepStrictEqual(marked("Not `[[in code]]` here."), []);
  assert.deepStrictEqual(marked("[[LANDSCAPEE]]"), ["bracket:[[", "unknown:LANDSCAPEE", "bracket:]]"]);  // likely a typo
});

test("the wiki link under the cursor", async () => {
  const { wikiLinkAt } = await import("../src/marks.js");
  assert.deepStrictEqual(wikiLinkAt("See [[Install]] now", 8), { link: "Install", from: 4, to: 15 });
  assert.strictEqual(wikiLinkAt("[[PAGEBREAK]]", 3), null);
  assert.strictEqual(wikiLinkAt("plain", 2), null);
});
