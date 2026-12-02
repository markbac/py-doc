// The editor of techwright web: CodeMirror 6 with techwright's Markdown. The page (app.js) uses it through
// window.TechwrightEditor.create(), which keeps one editing state per open file and shows one at a time.

import { Annotation, EditorState, StateEffect, StateField } from "@codemirror/state";
import {
  Decoration, EditorView, ViewPlugin, crosshairCursor, drawSelection, dropCursor, highlightActiveLine,
  highlightActiveLineGutter, highlightSpecialChars, hoverTooltip, keymap, lineNumbers, rectangularSelection,
} from "@codemirror/view";
import { defaultKeymap, history, historyKeymap, indentLess, indentMore } from "@codemirror/commands";
import { bracketMatching, foldGutter, foldKeymap, foldService, indentOnInput, indentUnit, syntaxHighlighting } from "@codemirror/language";
import { autocompletion, completionKeymap } from "@codemirror/autocomplete";
import { highlightSelectionMatches, openSearchPanel, searchKeymap } from "@codemirror/search";
import { classHighlighter, tagHighlighter, tags } from "@lezer/highlight";
import { foldingRanges } from "../../vscode/src/folding.js";
import { languageFor } from "./languages.js";
import { directiveAt, scan, tooltip } from "./marks.js";
import { snippetSource } from "./snippets.js";

// Classes for what classHighlighter leaves out, styled in app.css with the page's colours
const moreClasses = tagHighlighter([
  { tag: tags.attributeName, class: "tok-attributeName" }, { tag: tags.tagName, class: "tok-tagName" },
  { tag: tags.quote, class: "tok-quote" }, { tag: tags.heading1, class: "tok-heading1" },
  { tag: tags.heading2, class: "tok-heading2" }, { tag: tags.processingInstruction, class: "tok-markup" },
]);

// A change the page made (a file read again), not the user's typing
const reload = Annotation.define();

// --- techwright's own Markdown ------------------------------------------------------------------------

function decorations(doc) {
  const { marks, code } = scan(doc.toString());
  const ranges = code.map((at) => Decoration.line({ class: "cm-techwright-code" }).range(at));
  for (const mark of marks) {
    if (mark.to > mark.from) ranges.push(Decoration.mark({ class: "cm-techwright-" + mark.cls }).range(mark.from, mark.to));
  }
  return Decoration.set(ranges, true);
}

const techwrightMarks = ViewPlugin.fromClass(class {
  constructor(view) { this.decorations = decorations(view.state.doc); }
  update(update) { if (update.docChanged) this.decorations = decorations(update.state.doc); }
}, { decorations: (plugin) => plugin.decorations });

// Hover a directive to see what it does; one techwright does not know says so
const directiveHover = hoverTooltip((view, pos) => {
  const line = view.state.doc.lineAt(pos);
  const found = directiveAt(line.text);
  if (!found || pos < line.from + found.from || pos > line.from + found.to) return null;
  return {
    pos: line.from + found.from, end: line.from + found.to, above: true,
    create: () => { const dom = document.createElement("div"); dom.className = "cm-techwright-tip"; dom.textContent = tooltip(found.name); return { dom }; },
  };
});

// Folding of techwright's blocks, as the VS Code extension folds them: [[IF:]] to [[ENDIF]], ::: divs and the rest
const foldEnds = new WeakMap();
const techwrightFolding = foldService.of((state, lineStart) => {
  let ends = foldEnds.get(state.doc);
  if (!ends) {
    ends = new Map(foldingRanges(state.doc.toString().split("\n")).map((r) => [r.start, r.end]));
    foldEnds.set(state.doc, ends);
  }
  const line = state.doc.lineAt(lineStart);
  const end = ends.get(line.number - 1);
  return end === undefined ? null : { from: line.to, to: state.doc.line(end + 1).to };
});

// --- a line shown for a moment, such as the one a lint issue is on ----------------------------------------

const flash = StateEffect.define();
const flashed = StateField.define({
  create: () => Decoration.none,
  update(value, tr) {
    value = value.map(tr.changes);
    for (const effect of tr.effects) {
      if (effect.is(flash)) value = effect.value === null ? Decoration.none : Decoration.set([Decoration.line({ class: "cm-flash" }).range(effect.value)]);
    }
    return value;
  },
  provide: (field) => EditorView.decorations.from(field),
});

// Tab indents a selection, else puts two spaces
function tab(view) {
  if (view.state.selection.ranges.some((r) => !r.empty)) return indentMore(view);
  view.dispatch(view.state.replaceSelection("  "), { scrollIntoView: true, userEvent: "input" });
  return true;
}

// --- the editor ------------------------------------------------------------------------------------------

function extensions(path, handlers) {
  const markdown = /\.(md|markdown)$/i.test(path);
  return [
    lineNumbers(), highlightActiveLineGutter(), highlightSpecialChars(), history(), foldGutter(), drawSelection(),
    dropCursor(), EditorState.allowMultipleSelections.of(true), indentOnInput(), bracketMatching(),
    rectangularSelection(), crosshairCursor(), highlightActiveLine(), highlightSelectionMatches(),
    syntaxHighlighting(classHighlighter), syntaxHighlighting(moreClasses), EditorView.lineWrapping, indentUnit.of("  "), EditorState.tabSize.of(4),
    flashed, languageFor(path),
    markdown ? [techwrightMarks, directiveHover, techwrightFolding, autocompletion({ override: [snippetSource] })] : autocompletion(),
    keymap.of([
      { key: "Mod-s", preventDefault: true, run: () => { handlers.onSave(); return true; } },
      { key: "Tab", run: tab, shift: indentLess },
      ...completionKeymap, ...searchKeymap, ...foldKeymap, ...historyKeymap, ...defaultKeymap,
    ]),
    // Files pasted or dropped: the page keeps them beside the file and puts in a link
    EditorView.domEventHandlers({
      paste(event, view) { return files(event.clipboardData, view.state.selection.main.head, handlers); },
      drop(event, view) {
        const at = view.posAtCoords({ x: event.clientX, y: event.clientY }) ?? view.state.selection.main.head;
        return files(event.dataTransfer, at, handlers, event);
      },
    }),
    EditorView.updateListener.of((update) => {
      if (update.docChanged && !update.transactions.some((tr) => tr.annotation(reload))) handlers.onChange();
    }),
  ];
}

function files(transfer, at, handlers, event) {
  const list = transfer ? [...transfer.files] : [];
  if (!list.length || !handlers.onFiles) return false;
  if (event) event.preventDefault();
  handlers.onFiles(list, at);
  return true;
}

/** An editor in ``host``. ``onChange`` is called when the user changes the shown file, ``onSave`` on Ctrl+S. */
function create(host, handlers) {
  const view = new EditorView({ parent: host });
  let current = null;

  class Doc {
    constructor(text, path) { this.state = EditorState.create({ doc: text, extensions: extensions(path, handlers) }); }
    getValue() { return (this === current ? view.state : this.state).doc.toString(); }
    setValue(text) {
      const spec = { changes: { from: 0, to: this.getValue().length, insert: text }, annotations: reload.of(true) };
      if (this === current) view.dispatch(spec); else this.state = this.state.update(spec).state;
    }
  }

  return {
    newDoc: (text, path) => new Doc(text, path),
    swapDoc(doc) {
      if (current === doc) return;
      if (current) current.state = view.state;
      current = doc;
      view.setState(doc.state);
    },
    getValue: () => view.state.doc.toString(),
    getWrapperElement: () => view.dom,
    refresh: () => view.requestMeasure(),
    focus: () => view.focus(),
    find: () => openSearchPanel(view),
    /** Put text in at a place in the shown file (its end when the place is beyond it). */
    insert(text, at) {
      const pos = Math.min(at ?? view.state.selection.main.head, view.state.doc.length);
      view.dispatch({ changes: { from: pos, insert: text }, selection: { anchor: pos + text.length }, userEvent: "input" });
    },
    /** Go to a line (from 1) and show it for a moment. */
    jumpTo(number) {
      const line = view.state.doc.line(Math.min(Math.max(1, number), view.state.doc.lines));
      view.dispatch({ selection: { anchor: line.from }, effects: [flash.of(line.from), EditorView.scrollIntoView(line.from, { y: "center" })] });
      setTimeout(() => view.dispatch({ effects: flash.of(null) }), 2500);
      view.focus();
    },
  };
}

window.TechwrightEditor = { create };
