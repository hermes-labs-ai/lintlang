"use strict";

const path = require("node:path");
const vscode = require("vscode");
const { scan } = require("./scan");

const severity = {
  error: vscode.DiagnosticSeverity.Error,
  warning: vscode.DiagnosticSeverity.Warning,
  note: vscode.DiagnosticSeverity.Information,
};

function diagnostic(document, finding) {
  // Compatible scanners report one-based line regions without columns.
  const lastLine = document.lineCount - 1;
  const start = document.lineAt(Math.min(finding.startLine - 1, lastLine));
  const end = document.lineAt(Math.min(finding.endLine - 1, lastLine));
  const item = new vscode.Diagnostic(
    new vscode.Range(start.range.start, end.range.end),
    finding.message,
    severity[finding.level],
  );
  item.source = "LintLang";
  item.code = finding.code;
  return item;
}

function activate(context) {
  const diagnostics = vscode.languages.createDiagnosticCollection("lintlang");
  const pending = new Map();

  function clear(document) {
    pending.delete(document.uri.toString());
    diagnostics.delete(document.uri);
  }

  async function scanActiveFile() {
    if (!vscode.workspace.isTrusted) {
      vscode.window.showWarningMessage("LintLang requires a trusted workspace.");
      return;
    }

    const document = vscode.window.activeTextEditor?.document;
    const folder = document && vscode.workspace.getWorkspaceFolder(document.uri);
    if (!folder || document.uri.scheme !== "file" || document.uri.authority ||
        folder.uri.scheme !== "file" || folder.uri.authority) {
      vscode.window.showWarningMessage("Open a named file in a trusted local workspace folder.");
      return;
    }

    const filename = document.uri.fsPath;
    const cwd = folder.uri.fsPath;
    const relative = path.relative(cwd, filename);
    if (!relative || path.isAbsolute(relative) || relative.split(path.sep)[0] === "..") {
      vscode.window.showWarningMessage("The active file is outside its local workspace folder.");
      return;
    }

    clear(document);
    const pythonPath = vscode.workspace.getConfiguration("lintlang").inspect("pythonPath")?.globalValue;
    if (
      typeof pythonPath !== "string" ||
      !path.isAbsolute(pythonPath) ||
      (process.platform === "win32" && !/^[a-z]:[\\/]/i.test(pythonPath))
    ) {
      vscode.window.showWarningMessage("Set lintlang.pythonPath in User Settings to the absolute path to CPython with a compatible LintLang scanner.");
      return;
    }

    const text = document.getText();
    const version = document.version;
    const key = document.uri.toString();
    const ticket = Symbol();
    pending.set(key, ticket);

    let result;
    try {
      result = await scan(pythonPath, cwd, filename, relative, text);
    } catch {
      result = { kind: "runner-error" };
    }
    if (pending.get(key) !== ticket) return;
    pending.delete(key);
    if (!vscode.workspace.isTrusted || document.isClosed || document.version !== version) return;

    // Diagnostics belong to the scanned document, even in a background tab.
    // Notifications about the active file must never describe a different tab.
    const active = vscode.window.activeTextEditor?.document === document;
    switch (result.kind) {
      case "unsupported":
        if (!active) return;
        vscode.window.showInformationMessage("LintLang does not recognize the active file as an agent instruction file.");
        return;
      case "runner-version":
        vscode.window.showWarningMessage("Select CPython with LintLang editor protocol 1 or the legacy 0.9.0 or 0.9.1 CLI in User Settings.");
        return;
      case "runner-error":
        vscode.window.showWarningMessage("LintLang did not complete the scan. Check the configured Python path and try again.");
        return;
      case "input-error":
        diagnostics.set(document.uri, [diagnostic(document, {
          code: "LL_INPUT_ERROR",
          level: "error",
          message: "LintLang could not inspect this document. Check its syntax and configuration.",
          startLine: 1,
          endLine: 1,
        })]);
        return;
      case "findings":
        diagnostics.set(document.uri, result.findings.map((finding) => diagnostic(document, finding)));
        if (active && !result.findings.length) {
          vscode.window.showInformationMessage("LintLang found no issues in the active instruction file.");
          return;
        }
    }
  }

  context.subscriptions.push(
    diagnostics,
    vscode.commands.registerCommand("lintlang.scanActiveFile", scanActiveFile),
    vscode.workspace.onDidChangeTextDocument(({ document, contentChanges }) => {
      if (contentChanges.length) clear(document);
    }),
    vscode.workspace.onDidCloseTextDocument(clear),
  );
}

module.exports = { activate };
