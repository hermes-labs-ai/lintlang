"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { test } = require("node:test");
const { bridge, parseScan, scan, legacyRunnerVersions } = require("../scan");

const python = process.env.LINTLANG_TEST_PYTHON;
assert.ok(python && path.isAbsolute(python), "Set LINTLANG_TEST_PYTHON to an absolute interpreter with a supported LintLang release installed.");

async function workspace(t) {
  const directory = await fs.mkdtemp(path.join(process.env.LINTLANG_TEST_SCRATCH || os.tmpdir(), "lintlang-vscode-"));
  t.after(() => fs.rm(directory, { recursive: true, force: true }));
  return directory;
}

test("only protocol 1 or known legacy versions with matching SARIF are accepted", () => {
  assert.deepEqual(legacyRunnerVersions, ["0.9.0", "0.9.1"]);
  function sarif(version) {
    return JSON.stringify({
      version: "2.1.0",
      runs: [{
        tool: { driver: { name: "LintLang", semanticVersion: version } },
        invocations: [{ executionSuccessful: true }],
        results: [],
      }],
    });
  }

  assert.deepEqual(parseScan(0, sarif("0.9.0"), "LL_EDITOR_RUNNER_VERSION=0.9.0"), {
    kind: "findings", findings: [],
  });
  assert.deepEqual(parseScan(0, sarif("0.9.1"), "LL_EDITOR_RUNNER_VERSION=0.9.1"), {
    kind: "findings", findings: [],
  });
  assert.deepEqual(parseScan(0, sarif("0.9.0"), "LL_EDITOR_RUNNER_VERSION=0.9.1"), {
    kind: "runner-error",
  });
  assert.deepEqual(parseScan(0, sarif("0.9.2"), "LL_EDITOR_RUNNER_VERSION=0.9.2"), {
    kind: "runner-version",
  });
  const rc = "LL_EDITOR_PROTOCOL=1\nLL_EDITOR_RUNNER_VERSION=1.0.0rc1";
  const report = JSON.parse(sarif("1.0.0-rc.1"));
  assert.deepEqual(parseScan(0, JSON.stringify(report), rc), { kind: "runner-error" });
  report.runs[0].tool.driver.version = "1.0.0rc1";
  assert.deepEqual(parseScan(0, JSON.stringify(report), rc), { kind: "findings", findings: [] });
  report.runs[0].tool.driver.semanticVersion = "1.0.0";
  assert.deepEqual(parseScan(0, JSON.stringify(report), rc), { kind: "runner-error" });
  for (const version of ["0.9.2", "0.10.0", "1.0.0", "2.1.2"]) {
    const marker = "LL_EDITOR_RUNNER_VERSION=" + version;
    const valid = "LL_EDITOR_PROTOCOL=1\r\n" + marker;
    assert.deepEqual(parseScan(0, sarif(version), valid), { kind: "findings", findings: [] });
    assert.deepEqual(parseScan(0, sarif("0.9.1"), valid), { kind: "runner-error" });
    assert.deepEqual(parseScan(0, sarif(version), marker), { kind: "runner-version" });
    for (const extra of ["LL_EDITOR_PROTOCOL=2", "LL_EDITOR_PROTOCOL=1\nLL_EDITOR_PROTOCOL=1"]) {
      assert.deepEqual(parseScan(0, sarif(version), extra + "\n" + marker), { kind: "runner-version" });
    }
    const report = JSON.parse(sarif(version));
    report.runs[0].invocations[0].toolExecutionNotifications = [{ descriptor: {id: "UNKNOWN"} }];
    assert.deepEqual(parseScan(0, JSON.stringify(report), valid), { kind: "runner-error" });
    report.runs[0].invocations[0].toolExecutionNotifications = null;
    assert.deepEqual(parseScan(0, JSON.stringify(report), valid), { kind: "runner-error" });
  }
  assert.deepEqual(parseScan(0, sarif("0.9.1"), "LL_EDITOR_PROTOCOL=2\nLL_EDITOR_RUNNER_VERSION=0.9.1"), {
    kind: "runner-version",
  });
  assert.deepEqual(parseScan(
    0,
    sarif("0.9.1"),
    "harmless startup warning\nLL_EDITOR_RUNNER_VERSION=0.9.1\nadditional diagnostic",
  ), { kind: "findings", findings: [] });
  assert.deepEqual(parseScan(
    0,
    sarif("0.9.1"),
    "LL_EDITOR_RUNNER_VERSION=0.9.1\nLL_EDITOR_RUNNER_VERSION=0.9.1",
  ), { kind: "runner-version" });
  assert.deepEqual(parseScan(
    0,
    sarif("0.9.1"),
    "LL_EDITOR_RUNNER_VERSION=0.9.0\nLL_EDITOR_RUNNER_VERSION=0.9.1",
  ), { kind: "runner-version" });
});

test("the files advertised in the listing show the guide's H6 warning on unsaved text", async (t) => {
  const root = await workspace(t);
  const manifest = require("../package.json");
  const guide = await fs.readFile(path.join(__dirname, "../README.md"), "utf8");
  assert.ok(guide.includes(`Extension ${manifest.version} supports`));
  const example = guide.match(/```markdown\r?\n([^\r\n]+)/)[1];
  for (const name of ["AGENTS.md", "CLAUDE.md", "SKILL.md"]) {
    assert.ok(manifest.description.includes(name));
    const filename = path.join(root, name);
    const header = name === "SKILL.md" ? "---\nname: review\ndescription: Reviews files.\n---\n" : "";
    const clean = header + "Return the result as JSON.";
    await fs.writeFile(filename, clean);
    const inspect = (text) => scan(python, root, filename, name, text);
    const changed = await inspect(header + example);
    assert.equal(changed.kind, "findings", name);
    const warning = changed.findings.find((finding) => finding.code === "H6");
    assert.equal(warning?.startLine, header ? 5 : 1, name);
    const fixed = await inspect(clean);
    assert.equal(fixed.kind, "findings", name);
    assert.ok(!fixed.findings.some((finding) => finding.code === "H6"), name);
    assert.equal(await fs.readFile(filename, "utf8"), clean);
  }
});

test("released CLI regards virtual Cursor instruction content as the active file, including unsaved edits", async (t) => {
  const root = await workspace(t);
  const relative = path.join(".cursor", "rules", "café # with % space.mdc");
  const filename = path.join(root, relative);
  await fs.mkdir(path.dirname(filename), { recursive: true });
  const clean = "---\ndescription: Writes a status summary from a template. Use when asked to summarize a project status.\n---\nSummarize project status.\n";
  await fs.writeFile(filename, clean);

  const changed = await scan(python, root, filename, relative, '---\ndescription: ""\n---\nSummarize project status.\n');
  assert.equal(changed.kind, "findings");
  const missing = changed.findings.find((finding) => finding.code === "H1.1");
  assert.ok(missing);
  assert.equal(missing.startLine, 2);
  assert.equal(await fs.readFile(filename, "utf8"), clean);

  const restored = await scan(python, root, filename, relative, clean);
  assert.deepEqual(restored, { kind: "findings", findings: [] });
});

test("Claude subagent discovery uses the unsaved buffer at any depth", async (t) => {
  const root = await workspace(t);
  const { execFileSync } = require("node:child_process");
  const version = execFileSync(python, [
    "-I", "-B", "-c", "from importlib.metadata import version; print(version('lintlang'))",
  ], { encoding: "utf8" }).trim();
  const document = "---\nname: review\ndescription: Reviews source files.\n---\nReturn the result as JSON and Markdown.\n";
  const helper = "# Notes\nReturn the result as JSON and Markdown.\n";
  for (const subdir of ["", "team"]) {
    const relative = path.join(".claude", "agents", subdir, "review.md");
    const filename = path.join(root, relative);
    await fs.mkdir(path.dirname(filename), { recursive: true });
    await fs.writeFile(filename, helper);
    const inspect = (text) => scan(python, root, filename, relative, text);
    const changed = await inspect(document);
    if (legacyRunnerVersions.includes(version)) {
      assert.deepEqual(changed, { kind: "unsupported" });
      continue;
    }
    assert.equal(changed.kind, "findings");
    assert.equal(changed.findings.find((f) => f.code === "H6")?.startLine, 5);
    if (!subdir) assert.ok(changed.findings.some((f) => f.code === "H1.8"));
    assert.equal(await fs.readFile(filename, "utf8"), helper);

    await fs.writeFile(filename, document);
    assert.deepEqual(await inspect(helper), { kind: "unsupported" });
    if (subdir) continue;
    for (const replacement of ["name: ''", "name: [invalid", "other: review"]) {
      assert.deepEqual(await inspect(document.replace("name: review", replacement)), { kind: "unsupported" });
    }
    assert.deepEqual(await inspect(document.replace("description:", "other:")), { kind: "unsupported" });
    const overLimit = "timeout: 1" + ":23".repeat(100);
    assert.deepEqual(await inspect(document.replace("name:", overLimit + "\nname:")), { kind: "input-error" });
  }
  assert.deepEqual(await scan(python, root, path.join(root, "review.md"), "review.md", document), { kind: "unsupported" });
});

test("protocol 1 does not require Claude discovery helpers", async (t) => {
  const { spawnSync } = require("node:child_process");
  const root = await workspace(t);
  const relative = path.join(".claude", "agents", "review.md");
  for (const helper of ["instructions._is_claude_agent_candidate", "parsers.has_claude_agent_front_matter"]) {
    const setup = `
from lintlang import scanner, instructions, parsers
scanner.EDITOR_SCAN_PROTOCOL = 1
${helper} = None
`;
    const child = spawnSync(python, [
      "-I", "-B", "-X", "utf8", "-c", setup + bridge, path.join(root, relative), relative,
    ], { cwd: root, input: "---\nname: review\ndescription: Review changes.\n---\n", encoding: "utf8", timeout: 15000 });
    assert.equal(child.status, 4, child.stderr);
    assert.equal(child.stdout, "");
  }
});

test("invalid YAML is an input error and ordinary Markdown is outside discovery", async (t) => {
  const root = await workspace(t);
  assert.deepEqual(
    await scan(python, root, path.join(root, "agent.yaml"), "agent.yaml", "personality: [broken"),
    { kind: "input-error" },
  );
  assert.deepEqual(
    await scan(python, root, path.join(root, "README.md"), "README.md", "# Notes"),
    { kind: "unsupported" },
  );
});

test("a nonexistent interpreter is a runner error", async (t) => {
  const root = await workspace(t);
  assert.deepEqual(
    await scan(path.join(root, "no executable"), root, path.join(root, "AGENTS.md"), "AGENTS.md", "# Agent instructions"),
    { kind: "runner-error" },
  );
});

test("the exact editor bridge refuses the released scanner’s Git subprocess", { skip: process.platform === "win32" }, async (t) => {
  const { execFile } = require("node:child_process");
  const root = await workspace(t);
  const filename = path.join(root, "AGENTS.md");
  const document = "# Instructions\nRead docs/missing.md before making changes.\n";
  const marker = path.join(root, "git-ran");
  await fs.mkdir(path.join(root, ".git"));
  await fs.writeFile(filename, document);
  await fs.writeFile(path.join(root, "git"), "#!/bin/sh\nprintf called > git-ran\n", { mode: 0o700 });

  // Prove the installed scanner reaches this optional helper with this exact fixture.
  function run(args) {
    return new Promise((resolve, reject) => {
      const child = execFile(python, ["-I", "-B", "-X", "utf8", ...args],
        { cwd: root, env: { PATH: root } },
        (error, stdout) => error ? reject(error) : resolve(JSON.parse(stdout)));
      child.stdin.on("error", reject);
      child.stdin.end(document, "utf8");
    });
  }

  const direct = await run(["-m", "lintlang", "scan", "-", "--stdin-filename", filename, "--format", "sarif"]);
  assert.equal(direct.runs[0].invocations[0].executionSuccessful, true);
  assert.equal(await fs.readFile(marker, "utf8"), "called");
  await fs.unlink(marker);

  // Same executable, cwd, input, and PATH. Only the editor bridge differs.
  const guarded = await run(["-c", bridge, filename, "AGENTS.md"]);
  assert.deepEqual(guarded, direct);
  await assert.rejects(fs.access(marker), { code: "ENOENT" });

  const veto = `
import sys
def deny_audit_hook_installation(event, _):
    if event == "sys.addaudithook":
        raise RuntimeError("simulated earlier hook")
sys.addaudithook(deny_audit_hook_installation)
`;
  await assert.rejects(run(["-c", veto + bridge, filename, "AGENTS.md"]), { code: 5 });
  await assert.rejects(fs.access(marker), { code: "ENOENT" });

  const withoutGit = await scan(python, root, filename, "AGENTS.md", document);
  assert.equal(withoutGit.kind, "findings");
  await assert.rejects(fs.access(marker), { code: "ENOENT" });
});

test("the released SARIF message retains an uncensored UTF-8 diagnostic", async (t) => {
  const root = await workspace(t);
  const document = "# Instructions\n\nRespond in JSON. Return Markdown only.\n";
  const result = await scan(python, root, path.join(root, "AGENTS.md"), "AGENTS.md", document);
  assert.equal(result.kind, "findings");
  const competing = result.findings.find((finding) => finding.code === "H6");
  assert.ok(competing?.message.includes("—"));
});

test("partial tool inspection is never a clean result and keeps located findings", async (t) => {
  const root = await workspace(t);
  const filename = path.join(root, "agent.json");
  const prompt = { system_prompt: "Return JSON." };
  const clean = JSON.stringify(prompt);
  await fs.writeFile(filename, clean);
  for (const tools of [[{}], [{}, { name: "lookup", description: "" }]]) {
    const result = await scan(python, root, filename, "agent.json", JSON.stringify({ ...prompt, tools }));
    assert.equal(result.kind, "findings");
    const coverage = result.findings.filter((item) => item.code === "LL_PARTIAL_INSPECTION");
    assert.equal(coverage.length, 1);
    assert.equal(coverage[0].level, "warning");
    assert.equal(result.findings.some((item) => item.code.startsWith("H1")), tools.length > 1);
  }
  assert.equal(await fs.readFile(filename, "utf8"), clean);
  assert.deepEqual(await scan(python, root, filename, "agent.json", clean), { kind: "findings", findings: [] });
  assert.deepEqual(await scan(python, root, filename, "agent.json", "{}"), { kind: "input-error" });
  assert.deepEqual(await scan(python, root, filename, "agent.json", '{"tools":[{}]}'), { kind: "input-error" });
});

test("the real bridge rejects missing, mistyped and unknown protocol declarations before scanning", async (t) => {
  const { spawnSync } = require("node:child_process");
  const root = await workspace(t);
  for (const declaration of ["", "True", "1.0", "'1'", "None", "2"]) {
    // Alter only this disposable interpreter. The scanner must never be called.
    const setup = `
import importlib.metadata
from lintlang import scanner
importlib.metadata.version = lambda name: "1.0.0"
if hasattr(scanner, "EDITOR_SCAN_PROTOCOL"):
    del scanner.EDITOR_SCAN_PROTOCOL
${declaration ? "scanner.EDITOR_SCAN_PROTOCOL = " + declaration : ""}
def unexpected(*args, **kwargs):
    raise AssertionError("scan called with an unsupported protocol")
scanner.scan_source = unexpected
`;
    const child = spawnSync(python, [
      "-I", "-B", "-X", "utf8", "-c", setup + bridge, path.join(root, "AGENTS.md"), "AGENTS.md",
    ], { cwd: root, input: "Scan this.", encoding: "utf8", timeout: 15000 });
    assert.equal(child.status, 5, child.stderr);
    assert.equal(child.stdout, "");
  }
});
