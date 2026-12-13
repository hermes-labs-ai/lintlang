/** OpenCode 1.x post-tool adapter for LintLang. */

const SUPPORTED_SUFFIXES = new Set([".json", ".md", ".prompt", ".py", ".txt", ".yaml", ".yml"])
const EDIT_TOOLS = new Set(["edit", "multiedit", "patch", "write", "apply_patch"])
const MAX_FINDINGS = 8
const PINNED_VERSION = "0.10.0"

// Each adapter installs as one standalone file. Both use the same CLI
// contract, independently of the version recommended for fresh installs.
function supportedScanner(output) {
  const match = /^lintlang ([01])\.(0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)$/.exec(output.trim())
  return !!match && (match[1] === "1" || Number(match[2]) >= 9)
}

function pathsFrom(value) {
  if (!value || typeof value !== "object") return []
  const paths = []
  for (const key of ["filePath", "file_path", "path", "file"]) {
    if (typeof value[key] === "string") paths.push(value[key])
  }
  if (Array.isArray(value.files)) {
    for (const file of value.files) if (typeof file === "string") paths.push(file)
  }
  return paths
}

function candidatePaths(input, output) {
  return [...new Set([...pathsFrom(input.args), ...pathsFrom(output.metadata)])]
}

function formatResult(path, result) {
  if (result.input_error) return `LintLang could not scan ${path}: ${result.input_error}`
  if (!Array.isArray(result.structural_findings) ||
      !["PASS", "REVIEW", "FAIL", "SKIPPED"].includes(result.verdict) ||
      (result.verdict === "SKIPPED") !== Boolean(result.skipped)) throw new Error("Invalid scan result")
  if (result.skipped) return "" // nothing agent-facing in the edited file: nothing to say
  const findings = result.structural_findings || []
  if (!findings.length) return ""
  const lines = [
    `LintLang found ${findings.length} issue(s) in ${path} (verdict: ${result.verdict || "unknown"}).`,
    "Repair the applicable findings, then keep the user's requested behavior intact:",
  ]
  for (const finding of findings.slice(0, MAX_FINDINGS)) {
    const code = finding.code || finding.pattern_id || "LintLang"
    const severity = String(finding.severity || "unknown").toUpperCase()
    let line = `- [${severity} ${code}] ${finding.location || "file"}: ${finding.description || "Issue detected."}`
    if (finding.suggestion) line += ` Suggested repair: ${finding.suggestion}`
    lines.push(line)
  }
  if (findings.length > MAX_FINDINGS) lines.push(`- ${findings.length - MAX_FINDINGS} additional finding(s) omitted; run \`lintlang scan -- ${path}\` for all details.`)
  return lines.join("\n")
}

async function scan(ctx, path) {
  const command = `lintlang scan --format json -- ${path}`
  try {
    const result = await ctx.$`lintlang --version`.quiet().text()
    if (!supportedScanner(result)) {
      return `LintLang could not check ${path} because the scanner is unsupported. Use a stable scanner from 0.9.0 up to, but excluding, 2.0.0. For example, run \`pipx install lintlang==${PINNED_VERSION}\`.`
    }
    const output = await ctx.$`lintlang scan --format json -- ${path}`.quiet().nothrow().text()
    const parsed = JSON.parse(output)
    if (!Array.isArray(parsed) || parsed.length !== 1 || !parsed[0]) throw new Error("Expected one file result")
    return formatResult(path, parsed[0])
  } catch (error) {
    return `LintLang could not check ${path}: ${error instanceof Error ? error.message : String(error)}. Run \`${command}\` directly for diagnostics.`
  }
}

export const LintLang = async (ctx) => ({
  "tool.execute.after": async (input, output) => {
    if (!EDIT_TOOLS.has(input.tool)) return
    const paths = candidatePaths(input, output)
    for (const rawPath of paths) {
      const path = String(rawPath)
      if (!SUPPORTED_SUFFIXES.has(path.slice(path.lastIndexOf(".")).toLowerCase())) continue
      const context = await scan(ctx, path)
      if (context) output.output = `${output.output || ""}\n\n${context}`.trim()
    }
  },
})

export default LintLang
