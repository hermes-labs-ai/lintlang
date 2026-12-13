/** OpenCode V2 server plugin for LintLang. */

import { execFile } from "node:child_process"
import { constants } from "node:fs"
import { lstat, open, realpath } from "node:fs/promises"
import { basename, delimiter, dirname, extname, isAbsolute, relative, resolve, sep } from "node:path"

// Each adapter installs as one standalone file. Both use the same CLI
// contract, independently of the version recommended for fresh installs.
function supportedScanner(output) {
  const match = /^lintlang ([01])\.(0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)$/.exec(output.trim())
  return !!match && (match[1] === "1" || Number(match[2]) >= 9)
}
const SUPPORTED_SUFFIXES = new Set([".json", ".md", ".prompt", ".py", ".txt", ".yaml", ".yml"])
const MAX_FINDINGS = 8
const MAX_FILE_BYTES = 256 * 1024

// Descriptions, suggestions, locations and parser errors can quote source text.
// Send stable rule IDs and line numbers with fixed guidance instead.
const REPAIRS = new Map([
  ["H1.2", "Expand the description to say what it does and when to use it."],
  ["H1.3", "Start the description with a verb that names the specific action."],
  ["H1.9", "Use a valid skill name in the front matter that matches the parent directory name."],
])
const LOCAL_DIAGNOSTICS = "Run LintLang locally for details."
const SEVERITIES = new Set(["critical", "high", "medium", "low", "info"])

function isWithin(root, path) {
  const rel = relative(root, path)
  return rel !== "" && rel !== ".." && !rel.startsWith(`..${sep}`) && !isAbsolute(rel)
}

function editedPath(event) {
  if (event.tool !== "edit" || event.status !== "completed" || event.codemode) return
  const path = event.input?.path
  if (typeof path !== "string" || !isAbsolute(path) || !SUPPORTED_SUFFIXES.has(extname(path).toLowerCase())) return

  // OpenCode's edit metadata gives a changed resource relative to the session cwd.
  // Use it to confirm a change on the local host, never to guess an absolute path.
  const files = event.result?.metadata?.files
  if (!Array.isArray(files) || files.length !== 1) return
  const change = files[0]
  if (change?.status !== "modified" || !(change.additions > 0 || change.deletions > 0)) return
  if (typeof change.file !== "string" || change.file.includes(":") || basename(change.file) !== basename(path)) return
  return resolve(path)
}

function createdFile(event, root) {
  if (event.status !== "completed" || event.codemode !== false) return
  const { path, content } = event.input ?? {}
  if (typeof path !== "string" || !isAbsolute(path) || !SUPPORTED_SUFFIXES.has(extname(path).toLowerCase())) return
  if (typeof content !== "string" || content.length > MAX_FILE_BYTES || Buffer.byteLength(content) > MAX_FILE_BYTES) return

  const target = resolve(path)
  if (!isWithin(root, target)) return
  // OpenCode v2.4.5 emits this marker only for a new file and reports its resource
  // relative to the session cwd. The hook does not expose the cwd, so require the
  // absolute input path and an exact match to the plugin location's relative path.
  const resource = relative(root, target).split(sep).join("/")
  if (resource.includes(":")) return
  const output = `Created file successfully: ${resource}`
  const blocks = event.result?.content
  if (event.result?.output !== output || !Array.isArray(blocks) || blocks.length !== 1 ||
      blocks[0]?.type !== "text" || blocks[0].text !== output) return
  return { path: target, content: Buffer.from(content) }
}

async function readProjectFile(root, path) {
  if (!isWithin(root, path)) return
  const canonicalRoot = await realpath(root)
  const expected = resolve(canonicalRoot, relative(root, path))
  if ((await realpath(path)) !== expected) return // includes symlinks in parent directories
  const file = await open(expected, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK)
  try {
    const opened = await file.stat()
    // Confirm the open descriptor still corresponds to the scoped path before reading it.
    const named = await lstat(expected)
    if (!opened.isFile() || opened.size > MAX_FILE_BYTES || opened.dev !== named.dev || opened.ino !== named.ino) return
    if ((await realpath(expected)) !== expected) return
    const buffer = Buffer.alloc(opened.size + 1)
    const { bytesRead } = await file.read(buffer)
    if (bytesRead !== opened.size) return
    const current = await lstat(expected)
    if (opened.dev !== current.dev || opened.ino !== current.ino || opened.size !== current.size ||
        opened.mtimeMs !== current.mtimeMs || opened.ctimeMs !== current.ctimeMs) return
    if ((await realpath(expected)) === expected) return buffer.subarray(0, bytesRead)
  } finally {
    await file.close()
  }
}

function runScanner(args, timeout, input) {
  // Ignore relative PATH entries and Python imports injected via PYTHONPATH.
  // Windows environment keys are case-insensitive only before copying process.env.
  // Remove aliases such as Path and PythonPath before passing the filtered values.
  const env = { ...process.env }
  for (const name of Object.keys(env)) {
    const key = process.platform === "win32" ? name.toUpperCase() : name
    if (key === "PATH" || key === "PYTHONPATH" || key === "PYTHONSAFEPATH") delete env[name]
  }
  env.PYTHONSAFEPATH = "1"
  env.PATH = (process.env.PATH ?? "").split(delimiter).filter(isAbsolute).join(delimiter)
  return new Promise((resolve, reject) => {
    if (!env.PATH) return reject(new Error("LintLang is unavailable"))
    const child = execFile("lintlang", args, {
      cwd: dirname(process.execPath), env, timeout, maxBuffer: 512 * 1024, killSignal: "SIGKILL",
    }, (error, text) => error ? reject(error) : resolve(text))
    child.stdin?.on("error", () => {}) // An early scanner exit is reported by execFile.
    child.stdin?.end(input)
  })
}

function formatResult(result, action) {
  if (!result || result.input_error || !Array.isArray(result.structural_findings) ||
      !["PASS", "REVIEW", "FAIL", "SKIPPED"].includes(result.verdict) ||
      (result.verdict === "SKIPPED") !== Boolean(result.skipped)) throw new Error("Invalid scan result")
  if (result.skipped || !result.structural_findings.length) return
  const lines = result.structural_findings.slice(0, MAX_FINDINGS).map((finding) => {
    const code = finding.code ?? finding.pattern_id
    if (typeof code !== "string" || !/^(H[1-7]|P[12])(?:\.\d{1,3})?$/.test(code) || !SEVERITIES.has(finding.severity)) {
      return `- ${LOCAL_DIAGNOSTICS}`
    }
    const location = Number.isSafeInteger(finding.line) && finding.line > 0 ? ` at line ${finding.line}` : ""
    return `- [${finding.severity.toUpperCase()} ${code}]${location} ${REPAIRS.get(code) ?? LOCAL_DIAGNOSTICS}`
  })
  const count = result.structural_findings.length
  if (count > MAX_FINDINGS) lines.push(`- ${count - MAX_FINDINGS} additional finding(s). ${LOCAL_DIAGNOSTICS}`)
  return [`LintLang found ${count} issue(s) in the ${action} file.`, ...lines].join("\n")
}

function append(result, note) {
  const original = result.content ?? result.output
  const content = Array.isArray(original) ? original : original ? [{ type: "text", text: original }] : []
  return { ...result, content: [...content, { type: "text", text: note }] }
}

export default {
  id: "lintlang",
  async setup(ctx) {
    const root = ctx.location?.directory
    if (!root || !isAbsolute(root) || ctx.location.workspaceID) return
    await ctx.tool.hook("execute.after", async (event) => {
      const created = event.tool === "write" ? createdFile(event, root) : undefined
      const path = created?.path ?? editedPath(event)
      if (!path) return
      let file
      try {
        file = await readProjectFile(root, path)
      } catch {
        return // The path disappeared or cannot be read.
      }
      if (!file || (created && !file.equals(created.content))) return

      const action = created ? "created" : "edited"
      let note
      try {
        const version = await runScanner(["--version"], 3_000)
        if (!supportedScanner(version)) throw new Error("Unexpected scanner version")
      } catch {
        event.result = append(event.result, "LintLang check unavailable. Use a stable scanner from 0.9.0 up to, but excluding, 2.0.0 on the OpenCode server's PATH.")
        return
      }
      try {
        const output = await runScanner([
          "scan", "--format", "json", "--allow-uninspected", `--stdin-filename=${relative(root, path)}`, "--", "-",
        ], 5_000, file)
        const parsed = JSON.parse(output)
        note = formatResult(Array.isArray(parsed) && parsed.length === 1 ? parsed[0] : null, action)
      } catch {
        note = `LintLang could not check the ${action} file. Run LintLang locally for diagnostics.`
      }
      if (note) event.result = append(event.result, note)
    })
  },
}
