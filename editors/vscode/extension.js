/**
 * vscode-techwright-preview: the live preview of techwright Markdown in VS Code.
 *
 * The preview (src/watch.js) runs `techwright preview` on the open file and shows the page it serves beside the
 * editor, rebuilt on each save. It is techwright's own output, so every block, diagram and theme looks as it will in
 * the build, and it writes nothing beside the Markdown. The kind of a file is chosen from its content
 * (src/detect.js). Closing the preview's tab stops it, so it does not come back on the next Markdown file.
 *
 * The highlighting of techwright Markdown is in syntaxes/ and the snippets in snippets/, both declared in package.json.
 * Folding for techwright's blocks ([[IF:]] to [[ENDIF]] and the like) is src/folding.js.
 */

'use strict';

const { detectFormat, detectDocumentFormat } = require('./src/detect');
const { foldingRanges } = require('./src/folding');
const { setting } = require('./src/settings');

let vscode;
try { vscode = require('vscode'); } catch (e) { vscode = null; }  // absent when the tests run in Node

let live = null;

// Whether a tab is VS Code's Simple Browser, where the preview is shown
function isBrowserTab(tab) {
  const input = tab && tab.input;
  return Boolean(input && typeof input.viewType === 'string' && input.viewType.includes('simpleBrowser'));
}

function browserOpen() {
  if (!vscode.window.tabGroups) return true;  // no tabs API: assume it is
  return vscode.window.tabGroups.all.some((group) => group.tabs.some(isBrowserTab));
}

// Whether a switch to `doc` should move the running preview to it
function follows(doc) {
  return (
    live.running &&
    live.address &&
    browserOpen() &&
    doc.languageId === 'markdown' &&
    !doc.isUntitled &&
    doc.uri.scheme === 'file' &&
    doc.uri.fsPath !== live.filePath &&
    setting(vscode, 'watch.followActiveEditor', true)
  );
}

function activate(context) {
  if (!vscode) return;
  const { LiveWatch } = require('./src/watch');
  live = new LiveWatch(vscode);

  const preview = (command, doc) => {
    const folder = vscode.workspace.getWorkspaceFolder(doc.uri);  // where techwright.yml and themes are found
    return live.start(command || detectDocumentFormat(doc), doc.uri.fsPath, folder ? folder.uri.fsPath : undefined);
  };

  // Run a live preview command on the Markdown file of the active editor
  const onActiveFile = (command) => async () => {
    const editor = vscode.window.activeTextEditor;
    if (!editor) {
      vscode.window.showErrorMessage('No active Markdown file to preview.');
      return;
    }
    const doc = editor.document;
    if (doc.isUntitled) {
      vscode.window.showErrorMessage('Save the file first: techwright builds it from disk.');
      return;
    }
    await preview(command, doc);
  };

  context.subscriptions.push(
    vscode.commands.registerCommand('techwright.openLiveWatch', onActiveFile(null)),
    vscode.commands.registerCommand('techwright.openDocxWatch', onActiveFile('docx')),
    vscode.commands.registerCommand('techwright.openSlidesWatch', onActiveFile('slides')),
    vscode.commands.registerCommand('techwright.openPosterWatch', onActiveFile('poster')),
    vscode.commands.registerCommand('techwright.stopLiveWatch', async () => {
      if (await live.stop()) vscode.window.showInformationMessage('techwright live preview stopped.');
    }),
    // The preview follows the editor to another Markdown file, unless techwright.watch.followActiveEditor is off
    vscode.window.onDidChangeActiveTextEditor((editor) => {
      if (editor && follows(editor.document)) preview(null, editor.document);
    }),
    // Closing the preview's tab stops techwright, so switching to another Markdown file does not open it again
    ...(vscode.window.tabGroups
      ? [
        vscode.window.tabGroups.onDidChangeTabs((event) => {
          if (live.running && live.address && event.closed.some(isBrowserTab) && !browserOpen()) live.stop();
        }),
      ]
      : []),
    // techwright's blocks fold, beside VS Code's own folding of headings and lists
    vscode.languages.registerFoldingRangeProvider(
      { language: 'markdown' },
      {
        provideFoldingRanges: (doc) =>
          foldingRanges(doc.getText().split(/\r?\n/)).map(
            ({ start, end }) => new vscode.FoldingRange(start, end, vscode.FoldingRangeKind.Region)
          )
      }
    ),
    live
  );
}

function deactivate() {
  return live ? live.stop() : undefined;
}

module.exports = {
  activate,
  deactivate,
  detectFormat,
  detectDocumentFormat
};
