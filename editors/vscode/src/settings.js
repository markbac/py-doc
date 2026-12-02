'use strict';

/**
 * A techwright.* setting. When only the same setting under its old name (pydoc.*, from when techwright was
 * called py-doc) is set, that one.
 */
function setting(vscode, key, fallback) {
  const config = vscode.workspace.getConfiguration('techwright');
  const own = config.inspect(key);
  const set = own && [own.globalValue, own.workspaceValue, own.workspaceFolderValue].some((v) => v !== undefined);
  return (set ? config : vscode.workspace.getConfiguration('pydoc')).get(key, fallback);
}

module.exports = { setting };
