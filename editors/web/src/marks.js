// techwright's own Markdown, marked as the VS Code extension's grammar marks it
// (editors/vscode/syntaxes/techwright.markdown.tmLanguage.json): directives such as [[LANDSCAPE]] and
// [[INCLUDE: a.md]], conditions, {{variables}}, callouts, ::: divs, {#id .class key=value} attributes, and the
// cells of a [[LISTTABLE]] table. Nothing is marked inside a fenced code block or an inline code span, where
// techwright leaves the text alone too. tests/test_web.py checks the patterns below against the grammar's.

// The patterns, as in the grammar. DIRECTIVE is anchored at the start of a line, as techwright reads it.
const DIRECTIVE = /^(\[\[)([A-Z][A-Z-]*)(?:(:)\s*([^\]]*))?(\]\])/;
const VARIABLE = /\{\{\s*[A-Za-z_][A-Za-z0-9_]*\s*\}\}/;
const CALLOUT = /(\[!)(note|tip|important|warning|caution)(\])/i;
const CALLOUT_BOLD = /\*\*(Note|Tip|Important|Warning|Caution):\*\*/;
const SLOT = /(\[\[)(BLOCK)(:)\s*([\w-]+)\s*(\]\])/;
const CELL_STYLE = /\s*\{(?:\s*(?:bg|valign)=[^\s}]+)+\s*\}/;
const MERGE = /\s*[<^]\s*(?=\|)/;
const WIKI = /^\[\[([^\[\]\n]+?)\]\]/;  // [[Page]], [[Page|text]], [[Page#Heading]], [[space:Page]]: anything not a directive
const FENCE = /^\s{0,3}(`{3,}|~{3,})/;
const DIV = /^(:{3,})(\s*(?:\{[^}]*\}|[\w-]+)?\s*)$/;

// techwright's directives. Others are marked too, but differently, so a typo such as [[LANDSCAPEE]] stands out.
const KNOWN = new Set(["INCLUDE", "INCLUDE-CODE", "INSERTCONTENT", "IF", "NOT", "ENDIF", "PAGEBREAK", "LANDSCAPE",
  "PORTRAIT", "LISTTABLE", "BLOCK", "ENDBLOCK", "CAPTION", "STYLE"]);
const CONDITIONS = new Set(["IF", "NOT", "ENDIF"]);
const PATHS = new Set(["INCLUDE", "INCLUDE-CODE", "INSERTCONTENT"]);
export const TOOLTIPS = {
  INCLUDE: "Put another Markdown file here", "INCLUDE-CODE": "Put a file here as a code block",
  INSERTCONTENT: "Put another file's content here", IF: "Keep what follows when the condition holds",
  NOT: "Keep what follows when the condition does not hold", ENDIF: "End of an [[IF:]] or [[NOT:]]",
  PAGEBREAK: "A page break, or a new slide in a deck", LANDSCAPE: "Landscape pages from here",
  PORTRAIT: "Portrait pages from here", LISTTABLE: "A table whose cells hold paragraphs, lists and blocks",
  BLOCK: "A block placed in a [[LISTTABLE]] cell", ENDBLOCK: "End of a [[BLOCK:]]",
  CAPTION: "The caption of the next table or figure", STYLE: "A Word style for what follows",
};

/** What a directive's name does, for its hover; one techwright does not know says so. */
export function tooltip(name) {
  return TOOLTIPS[name] || `[[${name}]] is not a techwright directive`;
}

// The parts of a directive, from `at`: [[  NAME  :  argument  ]]
function directive(marks, at, match) {
  const name = match[2];
  const kind = !KNOWN.has(name) ? "unknown" : CONDITIONS.has(name) ? "condition" : "directive";
  let pos = at;
  const add = (text, cls) => { if (text) marks.push({ from: pos, to: pos + text.length, cls }); pos += text.length; };
  add(match[1], "bracket");
  add(name, kind);
  if (match[3]) {
    const argument = match[4] || "";
    add(match[0].slice(2 + name.length, match[0].length - 2 - argument.length), "bracket");
    add(argument, PATHS.has(name) ? "path" : "argument");
  }
  add(match[5], "bracket");
}

/**
 * The marks of a Markdown text: {from, to, cls} for each marked span, and the starts of the lines of fenced
 * code, which get a background. Offsets are in the text, as CodeMirror counts them.
 */
export function scan(text) {
  const marks = [], code = [];
  let fence = null, listtable = false, offset = 0;
  for (const line of text.split("\n")) {
    const start = offset;
    offset += line.length + 1;
    const opened = FENCE.exec(line);
    if (fence) {
      if (opened && opened[1][0] === fence[0] && opened[1].length >= fence.length && /^\s*(`+|~+)\s*$/.test(line)) fence = null;
      code.push(start);
      continue;
    }
    if (opened) { fence = opened[1]; code.push(start); continue; }
    if (!line.startsWith("|")) listtable = false;
    const found = DIRECTIVE.exec(line);
    if (found && /^\s*$/.test(line.slice(found[0].length))) {
      if (found[2] === "LISTTABLE") listtable = true;
      directive(marks, start, found);
      continue;
    }
    const div = DIV.exec(line);
    if (div) {
      marks.push({ from: start, to: start + div[1].length, cls: "div" });
      if (div[2].trim()) marks.push({ from: start + div[1].length, to: start + line.length, cls: "div-name" });
      continue;
    }
    inline(marks, line, start, listtable);
  }
  return { marks, code };
}

function inline(marks, line, start, listtable) {
  let pos = 0, m;
  const mark = (length, cls) => { marks.push({ from: start + pos, to: start + pos + length, cls }); pos += length; };
  while (pos < line.length) {
    const rest = line.slice(pos);
    const ch = line[pos], before = line[pos - 1];
    if (ch === "`") {  // inline code: techwright leaves it alone
      const ticks = /^`+/.exec(rest)[0];
      const close = line.indexOf(ticks, pos + ticks.length);
      pos = close >= 0 ? close + ticks.length : line.length;
      continue;
    }
    if ((m = rest.match(VARIABLE)) && m.index === 0) { mark(m[0].length, "variable"); continue; }
    if ((m = WIKI.exec(rest)) && !(listtable && SLOT.test(m[0]))) {
      const name = /^([A-Z][A-Z-]*)(?::.*)?$/.exec(m[1].trim());
      if (!name || !KNOWN.has(name[1])) { mark(m[0].length, "wikilink"); continue; }
    }
    if ((m = rest.match(CALLOUT)) && m.index === 0) { mark(m[0].length, "callout"); continue; }
    if (/^>\s?$/.test(line.slice(0, pos)) && (m = rest.match(CALLOUT_BOLD)) && m.index === 0) { mark(m[0].length, "callout"); continue; }
    if (listtable) {
      if ((m = rest.match(SLOT)) && m.index === 0) { directive(marks, start + pos, m); pos += m[0].length; continue; }
      if (before === "|" && (m = rest.match(CELL_STYLE)) && m.index === 0) { mark(m[0].length, "attributes"); continue; }
      if (before === "|" && (m = rest.match(MERGE)) && m.index === 0) { mark(m[0].length, "merge"); continue; }
      if (ch === "|") { mark(1, "cell"); continue; }
    }
    // {#id .class key=value}: after ], ) or `, or at the end of a heading
    if (ch === "{" && line[pos + 1] !== "{") {
      const attrs = /^\{[^{}\n]*\}(?!\})/.exec(rest);
      const heading = /^#{1,6}\s/.test(line) && /^\{[#.][^{}]*\}\s*$/.test(rest);
      if (attrs && ("])`".includes(before || "") || heading)) { mark(attrs[0].length, "attributes"); continue; }
    }
    pos++;
    // Skip ahead to the next character that could start something, so long lines stay fast
    while (pos < line.length && !"[{`!*|<^".includes(line[pos])) pos++;
  }
}

/** The wiki link at a place in a line of text: what it names, and where it is in the line. */
export function wikiLinkAt(line, at) {
  for (const found of line.matchAll(/\[\[([^\[\]\n]+?)\]\]/g)) {
    if (at < found.index || at > found.index + found[0].length) continue;
    const name = /^([A-Z][A-Z-]*)(?::.*)?$/.exec(found[1].trim());
    if (name && KNOWN.has(name[1])) return null;
    return { link: found[1], from: found.index, to: found.index + found[0].length };
  }
  return null;
}

/** The directive on a line of text, if the line is one: its name and where the name is in the line. */
export function directiveAt(line) {
  const found = DIRECTIVE.exec(line);
  return found ? { name: found[2], from: 2, to: 2 + found[2].length } : null;
}
