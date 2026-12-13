import assert from "node:assert/strict"
import { execFileSync } from "node:child_process"
import legacy from "../integrations/opencode/lintlang.js"
import { mkdir, readFile, symlink, writeFile } from "node:fs/promises"
import { basename, delimiter, dirname, join, relative, sep } from "node:path"
import plugin from "../integrations/opencode/v2/index.js"

const scratch = process.argv[2]
const root = join(scratch, "repo")
const outside = join(scratch, "repo-other")
const bin = join(scratch, "bin")
const log = join(scratch, "invocations.jsonl")
await Promise.all([root, outside, bin].map((path) => mkdir(path, { recursive: true })))
const path = join(root, "agent config.yaml")
const original = "Edited agent config.yaml (1 replacement)"
const invalid = "tools:\n  - name: lookup_ticket\n    description: Handle FAKE_SECRET\n    parameters: {type: object, properties: {}}\n"
const corrected = invalid.replace("Handle FAKE_SECRET", "Look up an existing ticket by its ID when the user asks for the current status.")

function eventFor(path) {
  return {
    tool: "edit", status: "completed", codemode: false, input: { path },
    result: {
      output: original,
      content: [{ type: "text", text: original }],
      metadata: { files: [{ file: basename(path), status: "modified", additions: 1, deletions: 1, patch: "FAKE_SECRET" }] },
    },
  }
}

function creationFor(path, content, resource = relative(root, path).split(sep).join("/")) {
  const output = `Created file successfully: ${resource}`
  return {
    tool: "write", status: "completed", codemode: false, input: { path, content },
    result: { output, content: [{ type: "text", text: output }] },
  }
}

let after
await plugin.setup({
  location: { directory: root },
  tool: { async hook(name, callback) {
    assert.equal(name, "execute.after")
    after = callback
  } },
})
assert.equal(plugin.id, "lintlang")
await plugin.setup({ location: { directory: root, workspaceID: "remote-workspace" } })

await writeFile(join(bin, process.platform === "win32" ? "scanner.cjs" : "lintlang"), `#!${process.execPath}
const fs = require("node:fs")
const args = process.argv.slice(2)
if (process.env.PYTHONPATH !== undefined || process.env.PYTHONSAFEPATH !== "1" ||
    process.env.PATH.split(require("node:path").delimiter).includes("relative-bin")) process.exit(2)
const mode = process.env.TEST_OPENCODE_SCANNER_MODE
fs.appendFileSync(process.env.TEST_OPENCODE_SCANNER_LOG, JSON.stringify(args) + "\\n")
if (args[0] === "--version") {
  if (mode === "timeout") setTimeout(() => console.log("lintlang 0.9.0"), 10000)
  else console.log(process.env.TEST_OPENCODE_VERSION ?? (mode === "wrong-version" ? "lintlang 0.8.0" : "lintlang 0.9.0"))
} else {
  const text = fs.readFileSync(0, "utf8")
  const finding = {
    code: mode === "unknown-code" ? "H3.2" : "H1.2", severity: "high", line: 3,
    description: text, location: "FAKE_SECRET", evidence: "FAKE_SECRET", suggestion: "FAKE_SECRET",
  }
  if (mode === "malformed") console.log("FAKE_SECRET")
  else if (mode === "error") {
    console.error("FAKE_SECRET")
    process.exitCode = 2
  } else console.log(JSON.stringify([{
    verdict: mode === "unknown-verdict" ? "UNKNOWN" : text === "uninspected" ? "SKIPPED" : text.includes("FAKE_SECRET") ? "FAIL" : "PASS",
    skipped: text === "uninspected" || null,
    input_error: mode === "parse-error" ? "FAKE_SECRET" : null,
    structural_findings: text.includes("FAKE_SECRET") ? Array(mode === "bounded" ? 12 : 1).fill(finding) : [],
  }]))
}
`, { mode: 0o755 })
await writeFile(log, "")
process.env.TEST_OPENCODE_SCANNER_LOG = log
delete process.env.TEST_OPENCODE_VERSION
delete process.env.TEST_OPENCODE_SCANNER_MODE
const actualScanner = process.env.LINTLANG_OPENCODE_TEST_SCANNER
const windows = process.platform === "win32"
delete process.env.PATH
process.env[windows ? "Path" : "PATH"] = ["relative-bin", bin, dirname(process.execPath)].join(delimiter)
process.env[windows ? "PythonPath" : "PYTHONPATH"] = "relative-import"
process.env[windows ? "PythonSafePath" : "PYTHONSAFEPATH"] = "0"

await writeFile(path, invalid)
const finding = eventFor(path)
const metadata = finding.result.metadata
await after(finding)
assert.equal(finding.result.output, original)
assert.equal(finding.result.metadata, metadata)
assert.equal(finding.result.content[0].text, original)
assert.match(finding.result.content[1].text, /\[HIGH H1\.2\] at line 3 Expand the description/)
assert.doesNotMatch(finding.result.content[1].text, /FAKE_SECRET/)
assert.equal(await readFile(path, "utf8"), invalid)
assert.deepEqual((await readFile(log, "utf8")).trim().split("\n").map(JSON.parse), [
  ["--version"], ["scan", "--format", "json", "--allow-uninspected", `--stdin-filename=${basename(path)}`, "--", "-"],
])

for (const text of [corrected, "uninspected"]) {
  await writeFile(path, text)
  const clean = eventFor(path)
  const result = clean.result
  await after(clean)
  assert.equal(clean.result, result)
  assert.equal(await readFile(path, "utf8"), text)
}

await writeFile(path, invalid)
for (const suffix of [".JSON", ".md", ".prompt", ".py", ".txt", ".yaml", ".yml"]) {
  const supported = join(root, `example${suffix}`)
  await writeFile(supported, invalid)
  const event = eventFor(supported)
  await after(event)
  assert.match(event.result.content[1].text, /H1\.2/)
}
const missing = join(root, "missing.yaml")
const unsupported = join(root, "contract.js")
const outsideFile = join(outside, "agent.yaml")
const colonFile = join(root, "agent:local.yaml")
const link = join(root, "link.yaml")
const linkedDir = join(root, "parent-link")
const directory = join(root, "folder.yaml")
const large = join(root, "large.yaml")
await Promise.all([writeFile(unsupported, invalid), writeFile(outsideFile, invalid), ...(process.platform === "win32" ? [] : [writeFile(colonFile, invalid)]), mkdir(directory),
  writeFile(large, Buffer.alloc(256 * 1024 + 1))])
await symlink(outsideFile, link)
await symlink(outside, linkedDir, process.platform === "win32" ? "junction" : "dir")
const remote = eventFor(path)
remote.result.metadata.files[0].file = `remote:${path}`
const unchanged = eventFor(path)
unchanged.result.metadata.files[0].additions = unchanged.result.metadata.files[0].deletions = 0
const ambiguous = eventFor(path)
delete ambiguous.result.metadata
const beforeSkips = await readFile(log, "utf8")
for (const event of [
  eventFor(missing), eventFor(unsupported), eventFor(outsideFile), eventFor(link), eventFor(join(linkedDir, "agent.yaml")),
  eventFor(directory), eventFor(large), eventFor(colonFile), eventFor(basename(path)), remote, unchanged, ambiguous,
  { ...eventFor(path), status: "error" }, { ...eventFor(path), tool: "read" }, { ...eventFor(path), tool: "write" },
  { ...eventFor(path), tool: "patch" }, { ...eventFor(path), codemode: true },
]) {
  const result = event.result
  await after(event)
  assert.equal(event.result, result)
}
assert.equal(await readFile(log, "utf8"), beforeSkips)

const newDir = join(root, "nested")
const newPath = join(newDir, "agent config.yaml")
await mkdir(newDir)
const newContent = invalid.replace("Handle", "Hándle")
await writeFile(newPath, newContent)
const created = creationFor(newPath, newContent)
const createdOutput = created.result.output
const originalBlock = created.result.content[0]
const beforeCreation = await readFile(log, "utf8")
await after(created)
assert.equal(created.result.output, createdOutput)
assert.equal(created.result.content[0], originalBlock)
assert.match(created.result.content[1].text, /in the created file\.\n- \[HIGH H1\.2\] at line 3/)
assert.doesNotMatch(created.result.content[1].text, /FAKE_SECRET|Hándle/)
assert.equal(await readFile(newPath, "utf8"), newContent)
assert.deepEqual((await readFile(log, "utf8")).slice(beforeCreation.length).trim().split("\n").map(JSON.parse), [
  ["--version"], ["scan", "--format", "json", "--allow-uninspected", `--stdin-filename=${relative(root, newPath)}`, "--", "-"],
])

const cleanPath = join(newDir, "clean.yaml")
await writeFile(cleanPath, corrected)
const cleanCreation = creationFor(cleanPath, corrected)
const cleanResult = cleanCreation.result
await after(cleanCreation)
assert.equal(cleanCreation.result, cleanResult)

const overwrite = creationFor(newPath, newContent)
overwrite.result.output = overwrite.result.content[0].text = "Wrote file successfully: nested/agent config.yaml"
const wrongStructuredOutput = creationFor(newPath, newContent)
wrongStructuredOutput.result.output = overwrite.result.output
const wrongContentBlock = creationFor(newPath, newContent)
wrongContentBlock.result.content[0].text = "Unrelated tool response"
const malformedResult = creationFor(newPath, newContent)
malformedResult.result.content = {}
const beforeWriteSkips = await readFile(log, "utf8")
for (const event of [
  overwrite,
  wrongStructuredOutput,
  wrongContentBlock,
  malformedResult,
  { ...creationFor(newPath, newContent), result: undefined },
  { ...creationFor(newPath, newContent), status: "error" },
  { ...creationFor(newPath, newContent), codemode: true },
  { ...creationFor(newPath, newContent), codemode: undefined },
  creationFor("nested/agent config.yaml", newContent, "nested/agent config.yaml"),
  creationFor(newPath, newContent, "agent config.yaml"),
  creationFor(newPath, newContent, newPath),
  creationFor(newPath, newContent.replace("Hándle", "Hèndle")),
  creationFor(newPath, undefined),
  creationFor(newPath, "é".repeat(128 * 1024 + 1)),
  creationFor(missing, invalid),
  creationFor(unsupported, invalid),
  creationFor(outsideFile, invalid),
  creationFor(colonFile, invalid),
  creationFor(link, invalid),
  creationFor(join(linkedDir, "agent.yaml"), invalid),
  creationFor(directory, invalid),
  creationFor(large, ""),
]) {
  const result = event.result
  await after(event)
  assert.equal(event.result, result)
}
assert.equal(await readFile(log, "utf8"), beforeWriteSkips)

for (const mode of ["wrong-version", "timeout", "malformed", "unknown-verdict", "error", "parse-error", "bounded", "unknown-code"]) {
  process.env.TEST_OPENCODE_SCANNER_MODE = mode
  const event = eventFor(path)
  await after(event)
  assert.equal(event.result.output, original)
  assert.doesNotMatch(event.result.content[1].text, /FAKE_SECRET/)
  if (mode === "bounded") {
    assert.equal(event.result.content[1].text.match(/H1\.2/g).length, 8)
    assert.match(event.result.content[1].text, /4 additional finding/)
  } else if (mode === "unknown-code") {
    assert.match(event.result.content[1].text, /\[HIGH H3\.2\] at line 3 Run LintLang locally for details/)
  } else {
    assert.match(event.result.content[1].text, /LintLang (could not check|check unavailable)/)
  }
}

// Both adapters can be copied as a single file. Exercise their handshake
// independently so a release recommendation cannot become an exact gate.
async function legacyScan(run) {
  const hooks = await legacy({
    $(parts, ...values) {
      const args = [...parts[0].trim().split(" ").slice(1), ...values]
      return {
        quiet() { return this },
        nothrow() { return this },
        async text() { return run(args) },
      }
    },
  })
  const output = { output: original }
  await hooks["tool.execute.after"]({ tool: "edit", args: { path } }, output)
  return output.output
}

const legacyFinding = JSON.stringify([{
  verdict: "FAIL", structural_findings: [{ code: "H1.2", severity: "high" }],
}])
delete process.env.TEST_OPENCODE_SCANNER_MODE
for (const version of [
  "0.9.0", "0.9.1", "0.9.12", "0.10.0", "1.0.0", "1.9.7",
  "0.8.99", "2.0.0", "1.0.0rc1", "0.9.1+local", "0.09.0", "1.00.0", "0.9", "0.9.0\nerror",
]) {
  const accepted = ["0.9.0", "0.9.1", "0.9.12", "0.10.0", "1.0.0", "1.9.7"].includes(version)
  const banner = "lintlang " + version
  process.env.TEST_OPENCODE_VERSION = banner
  const before = (await readFile(log, "utf8")).length
  const event = eventFor(path)
  await after(event)
  const calls = (await readFile(log, "utf8")).slice(before).trim().split("\n")
  assert.equal(calls.length, accepted ? 2 : 1, version)
  assert.match(event.result.content[1].text, accepted ? /H1\.2/ : /check unavailable/, version)
  const advice = await legacyScan(args => {
    if (args[0] === "--version") return banner
    assert.ok(accepted, version)
    assert.deepEqual(args, ["scan", "--format", "json", "--", path])
    return legacyFinding
  })
  assert.match(advice, accepted ? /H1\.2/ : /unsupported/, version)
}
delete process.env.TEST_OPENCODE_VERSION
for (const reply of ["[]", "[{}]", "[{},{}]", "broken", '[{"verdict":"UNKNOWN","structural_findings":[]}]']) {
  const result = await legacyScan(args => args[0] === "--version" ? "lintlang 1.0.0" : reply)
  assert.match(result, /could not check/)
}

if (actualScanner) {
  const actual = args => execFileSync(actualScanner, args, { encoding: "utf8" })
  assert.match(await legacyScan(actual), /H1\.2/)
  process.env.PATH = [dirname(actualScanner), dirname(process.execPath)].join(delimiter)
  const optionPath = join(root, "-agent.yaml")
  await writeFile(optionPath, invalid)
  for (const candidatePath of [path, optionPath]) {
    const event = eventFor(candidatePath)
    await after(event)
    assert.match(event.result.content[1].text, /\[HIGH H1\.2\] at line 3/)
    assert.match(event.result.content[1].text, /\[MEDIUM H1\.3\] at line 3/)
    assert.doesNotMatch(event.result.content[1].text, /FAKE_SECRET/)
  }
  await writeFile(path, corrected)
  assert.equal(await legacyScan(actual), original)
  const fixed = eventFor(path)
  await after(fixed)
  assert.equal(fixed.result.content.length, 1)
  assert.equal(await readFile(path, "utf8"), corrected)

  const skillDir = join(root, "ticket-lookup")
  const skillPath = join(skillDir, "SKILL.md")
  const skill = "---\nname: fake-secret\ndescription: Use when the user asks to look up an existing ticket.\n---\n\n# Ticket lookup\n"
  await mkdir(skillDir)
  await writeFile(skillPath, skill)
  const skillCreation = creationFor(skillPath, skill)
  const skillOutput = skillCreation.result.output
  await after(skillCreation)
  assert.equal(skillCreation.result.output, skillOutput)
  assert.match(skillCreation.result.content[1].text, /\[MEDIUM H1\.9\] at line 2 .*matches the parent directory name/)
  assert.doesNotMatch(skillCreation.result.content[1].text, /fake-secret/)

  const mismatch = eventFor(skillPath)
  mismatch.result.metadata.files[0].file = "ticket-lookup/SKILL.md"
  await after(mismatch)
  assert.match(mismatch.result.content[1].text, /\[MEDIUM H1\.9\] at line 2 .*matches the parent directory name/)
  assert.doesNotMatch(mismatch.result.content[1].text, /fake-secret/)

  const repaired = skill.replace("name: fake-secret", "name: ticket-lookup")
  await writeFile(skillPath, repaired)
  const repair = eventFor(skillPath)
  repair.result.metadata.files[0].file = "ticket-lookup/SKILL.md"
  const repairResult = repair.result
  await after(repair)
  assert.equal(repair.result, repairResult)
  assert.equal(await readFile(skillPath, "utf8"), repaired)
}
