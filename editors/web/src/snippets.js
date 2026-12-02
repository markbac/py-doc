// The VS Code extension's snippets (editors/vscode/snippets), offered as completions in Markdown files.

import { snippetCompletion } from "@codemirror/autocomplete";
import SNIPPETS from "../../vscode/snippets/techwright.code-snippets";

/** A VS Code snippet body as a CodeMirror one: $1 is ${1}, and a choice ${1|a,b|} is its first option. */
export function convert(body) {
  return (Array.isArray(body) ? body.join("\n") : body)
    .replace(/\$\{(\d+)\|([^,|]*)[^|]*\|\}/g, "${$1:$2}")
    .replace(/\$(\d+)/g, "${$1}");
}

const options = Object.entries(SNIPPETS).map(([title, snippet]) =>
  snippetCompletion(convert(snippet.body), { label: snippet.prefix, detail: title, info: snippet.description, type: "text" }));

/** Completions for the word before the cursor, when it starts a snippet's prefix. */
export function snippetSource(context) {
  const word = context.matchBefore(/[\w-]+/);
  if (!word || (word.from === word.to && !context.explicit)) return null;
  return { from: word.from, options, validFor: /^[\w-]*$/ };
}
