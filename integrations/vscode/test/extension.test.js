"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// Run the real registered command with controlled editor events and scanner timing.
function editor() {
  const messages = [];
  const runs = [];
  const issues = new Map();
  const document = {
    uri: { scheme: "file", fsPath: path.join(__dirname, "AGENTS.md"), toString: () => "file:///AGENTS.md" },
    version: 1, lineCount: 1, lineAt: () => ({ range: { start: 0, end: 5 } }), getText: () => "draft",
  };
  const session = { document, messages, runs, issues };
  const vscode = {
    DiagnosticSeverity: { Error: 0, Warning: 1, Information: 2 },
    Diagnostic: class {},
    Range: class {},
    languages: { createDiagnosticCollection: () => issues },
    commands: { registerCommand: (_, command) => { session.scan = command; } },
    workspace: {
      isTrusted: true,
      getWorkspaceFolder: () => ({ uri: { scheme: "file", fsPath: __dirname } }),
      getConfiguration: () => ({ inspect: () => ({ globalValue: path.join(__dirname, "python") }) }),
      onDidChangeTextDocument: (cb) => { session.change = cb; },
      onDidCloseTextDocument: (cb) => { session.close = cb; },
    },
    window: {
      activeTextEditor: { document },
      showInformationMessage: (msg) => messages.push(msg),
      showWarningMessage: (msg) => messages.push(msg),
    },
  };
  session.window = vscode.window;
  const dependencies = {
    vscode,
    "node:path": path,
    "./scan": { scan: () => new Promise((resolve) => runs.push(resolve)) },
  };
  const extension = { exports: {} };
  vm.runInNewContext(fs.readFileSync(require.resolve("../extension"), "utf8"), {
    module: extension, require: (name) => dependencies[name], process: { platform: process.platform },
  });
  extension.exports.activate({ subscriptions: [] });
  return session;
}

const clean = { kind: "findings", findings: [] };
const partial = { kind: "findings", findings: [{
  code: "LL_PARTIAL_INSPECTION", level: "warning", startLine: 1, endLine: 1, message: "Incomplete",
}] };

test("switching tabs during a scan does not report success for the newly active document", async () => {
  for (const response of [clean, { kind: "unsupported" }, partial]) {
    const host = editor();
    const original = host.scan();
    host.window.activeTextEditor = { document: { ...host.document, uri: { fsPath: "other.md" } } };
    host.runs[0](response);
    await original;
    assert.deepEqual(host.messages, []);
    if (response === partial) assert.equal(host.issues.get(host.document.uri)[0].code, "LL_PARTIAL_INSPECTION");
  }
});

test("a new inspection supersedes a pending clean result and edits clear diagnostics", async () => {
  const host = editor();
  const stale = host.scan();
  const current = host.scan();
  host.runs[1](partial);
  await current;
  host.runs[0](clean);
  await stale;
  assert.equal(host.issues.get(host.document.uri)[0].code, "LL_PARTIAL_INSPECTION");
  assert.deepEqual(host.messages, []);
  host.change({ document: host.document, contentChanges: [{}] });
  assert.equal(host.issues.size, 0);
  const checked = host.scan();
  host.runs[2](clean);
  await checked;
  assert.match(host.messages[0], /no issues/);
});

test("closing the document cancels its pending diagnostics", async () => {
  const host = editor();
  const pending = host.scan();
  host.close(host.document);
  host.runs[0](partial);
  await pending;
  assert.equal(host.issues.size, 0);
  assert.deepEqual(host.messages, []);
});
