// The languages of techwright's diagram fences, from the rules scripts/web_editor_modes.py writes into
// diagram-modes.js, as CodeMirror stream parsers.

import { StreamLanguage } from "@codemirror/language";
import { DATA } from "./diagram-modes.js";

// Patterns run with the sticky flag against the whole line, so look-behinds see what came before
function compile(rules) {
  return rules.map((rule) => rule.match
    ? { match: new RegExp(rule.match, rule.flags + (rule.captures ? "yd" : "y")), style: rule.style, captures: rule.captures }
    : { begin: new RegExp(rule.begin, rule.flags + "y"), end: new RegExp(rule.end, rule.flags + "g"), style: rule.style });
}

// A match cut into parts at its styled groups, each [end, style]; what is between them has the rule's style
function split(found, rule) {
  const parts = [];
  let at = found.index;
  const end = found.index + found[0].length;
  for (let group = 1; group < found.indices.length; group++) {
    const span = found.indices[group];
    const style = rule.captures[group];
    if (!span || !style || span[0] < at || span[1] <= span[0]) continue;
    if (span[0] > at) parts.push([span[0], rule.style]);
    parts.push([span[1], style]);
    at = span[1];
  }
  if (at < end) parts.push([end, rule.style]);
  return parts;
}

// Single-line matches, and begin ... end spans that may cross lines
export function ruleParser(name, rules) {
  const compiled = compile(rules);
  const parser = {
    name,
    startState: () => ({ open: null, parts: [] }),
    copyState: (state) => ({ open: state.open, parts: state.parts.slice() }),
    token(stream, state) {
      if (state.parts.length) {  // the rest of a match whose groups have styles of their own
        const [end, style] = state.parts.shift();
        stream.pos = end;
        return style;
      }
      if (state.open) {
        const end = state.open.end;
        end.lastIndex = stream.pos;
        const found = end.exec(stream.string);
        const style = state.open.style;
        if (found) { stream.pos = Math.max(found.index + found[0].length, Math.min(stream.pos + 1, stream.string.length)); state.open = null; }
        else stream.skipToEnd();
        return style;
      }
      for (const rule of compiled) {
        const pattern = rule.match || rule.begin;
        pattern.lastIndex = stream.pos;
        const found = pattern.exec(stream.string);
        if (!found || found[0].length === 0) continue;
        if (rule.captures && found.indices) {
          state.parts = split(found, rule);
          return parser.token(stream, state);
        }
        stream.pos += found[0].length;
        if (rule.begin) { state.open = rule; return parser.token(stream, state) || rule.style; }
        return rule.style;
      }
      stream.next();
      return null;
    },
    languageData: { commentTokens: { line: "#" } },
  };
  return parser;
}

const languages = new Map();

/** The language of one of techwright's own modes, such as techwright-mermaid, made once. */
export function diagramLanguage(mode) {
  if (!DATA.modes[mode]) return null;
  if (!languages.has(mode)) languages.set(mode, StreamLanguage.define(ruleParser(mode, DATA.modes[mode])));
  return languages.get(mode);
}

/** Each fence name techwright draws, and the mode it is written in. */
export const FENCES = DATA.fences;
