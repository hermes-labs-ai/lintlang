"use strict";

const { execFile } = require("node:child_process");

const legacyRunnerVersions = Object.freeze(["0.9.0", "0.9.1"]);

const bridge = `
import sys
from importlib.metadata import PackageNotFoundError, version

LEGACY_RUNNER_VERSIONS = ${JSON.stringify(legacyRunnerVersions)}

try:
    runner_version = version("lintlang")
except PackageNotFoundError:
    raise SystemExit(5)

# The scanner can ask Git to list tracked files for H4. It catches
# OSError and already falls back to checking the working tree.
def install_subprocess_guard():
    installed = False

    def audit(event, _):
        nonlocal installed
        if event == "lintlang.editor.guardInstalled":
            installed = True
        if event == "subprocess.Popen":
            raise PermissionError("LintLang editor scans do not start helper processes")

    sys.addaudithook(audit)
    # An earlier hook can veto an addition without propagating an exception.
    sys.audit("lintlang.editor.guardInstalled")
    return installed

if sys.implementation.name != "cpython" or not install_subprocess_guard():
    raise SystemExit(5)

# A scanner opts into the editor contract independently of its release
# number. Only the two pre-protocol releases may omit the declaration.
from lintlang import scanner
if hasattr(scanner, "EDITOR_SCAN_PROTOCOL"):
    protocol = scanner.EDITOR_SCAN_PROTOCOL
    if type(protocol) is not int or protocol != 1:
        raise SystemExit(5)
    print("LL_EDITOR_PROTOCOL=1", file=sys.stderr)
elif runner_version not in LEGACY_RUNNER_VERSIONS:
    raise SystemExit(5)
print("LL_EDITOR_RUNNER_VERSION=" + runner_version, file=sys.stderr)

import json
from pathlib import Path
from lintlang import instructions, parsers
from lintlang.sarif import find_repository_root, format_sarif, format_sarif_error

filename, relative = sys.argv[1:]
recognized = instructions.is_recognized_instruction_path(relative)
if not recognized:
    # These discovery helpers are optional, even for protocol 1. The CLI's
    # disk-based eligibility check would ignore unsaved front matter.
    candidate = getattr(instructions, "_is_claude_agent_candidate", None)
    has_metadata = getattr(parsers, "has_claude_agent_front_matter", None)
    if not callable(candidate) or not callable(has_metadata) or not candidate(Path(filename)):
        raise SystemExit(4)
try:
    text = parsers.decode_file_bytes(sys.stdin.buffer.read())
    if not recognized and not has_metadata(text):
        raise SystemExit(4)
except (ValueError, OSError):
    # Decoding errors and the scanner's YAML limits are input errors.
    print(format_sarif_error("Could not inspect instruction file"))
    raise SystemExit(1)
# Scan the buffer once. Older formatters omit partial coverage from SARIF.
result = scanner.scan_source(text, filename, explicit=True)
if result.input_error is not None or result.skipped is not None:
    print(format_sarif_error("Could not inspect instruction file"))
    raise SystemExit(1)

cwd = Path.cwd()
report = json.loads(format_sarif(
    {filename: result}, repository_root=find_repository_root(cwd), source_base=cwd,
))
invocation = report["runs"][0]["invocations"][0]
if result.notes and invocation["executionSuccessful"]:
    notifications = invocation.setdefault("toolExecutionNotifications", [])
    if not any(n.get("descriptor", {}).get("id") == "LL_PARTIAL_INSPECTION" for n in notifications):
        notifications.append({
            "descriptor": {"id": "LL_PARTIAL_INSPECTION"},
            "level": "warning",
            "message": {"text": "Some content could not be inspected."},
        })
print(json.dumps(report, ensure_ascii=False))
raise SystemExit(0 if invocation["executionSuccessful"] else 1)
`;

function parseScan(code, stdout, stderr = "") {
  if (code === 4) return { kind: "unsupported" };
  if (code === 5) return { kind: "runner-version" };
  if (code !== 0 && code !== 1) return { kind: "runner-error" };

  try {
    const lines = stderr.split(/\r?\n/);
    const markers = lines.filter((line) => line.startsWith("LL_EDITOR_RUNNER_VERSION="));
    const protocols = lines.filter((line) => line.startsWith("LL_EDITOR_PROTOCOL="));
    if (markers.length !== 1) return { kind: "runner-version" };
    const runnerVersion = markers[0].slice("LL_EDITOR_RUNNER_VERSION=".length);
    const compatible = protocols.length === 0
      ? legacyRunnerVersions.includes(runnerVersion)
      : protocols.length === 1 && protocols[0] === "LL_EDITOR_PROTOCOL=1";
    if (!compatible || !/^(?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*)){2}(?:rc[1-9]\d*)?$/.test(runnerVersion)) {
      return { kind: "runner-version" };
    }
    const report = JSON.parse(stdout);
    const run = report.runs?.[0];
    if (
      report.version !== "2.1.0" ||
      !Array.isArray(report.runs) || report.runs.length !== 1 ||
      run.tool?.driver?.name !== "LintLang" ||
      run.tool.driver.semanticVersion !== runnerVersion.replace("rc", "-rc.") ||
      (runnerVersion.includes("rc") && run.tool.driver.version !== runnerVersion) ||
      (run.tool.driver.version !== undefined && run.tool.driver.version !== runnerVersion) ||
      !Array.isArray(run.invocations) || run.invocations.length !== 1 ||
      run.invocations[0].executionSuccessful !== (code === 0) ||
      !Array.isArray(run.results)
    ) {
      return { kind: "runner-error" };
    }
    if (code === 1) {
      const notifications = run.invocations[0].toolExecutionNotifications;
      return notifications?.some((item) => item.descriptor?.id === "LL_INPUT_ERROR")
        ? { kind: "input-error" }
        : { kind: "runner-error" };
    }

    const findings = run.results.map((result) => {
      const location = result.locations?.[0]?.physicalLocation;
      const region = location?.region;
      if (
        !Array.isArray(result.locations) || result.locations.length !== 1 ||
        typeof location?.artifactLocation?.uri !== "string" ||
        typeof result.ruleId !== "string" ||
        typeof result.message?.text !== "string" ||
        !["error", "warning", "note"].includes(result.level) ||
        (region && (!Number.isSafeInteger(region.startLine) || region.startLine < 1)) ||
        (region?.endLine !== undefined &&
          (!Number.isSafeInteger(region.endLine) || region.endLine < region.startLine))
      ) {
        throw new Error("Invalid LintLang SARIF finding");
      }
      return {
        code: result.ruleId,
        level: result.level,
        message: result.message.text,
        startLine: region?.startLine ?? 1,
        endLine: region?.endLine ?? region?.startLine ?? 1,
      };
    });
    const { toolExecutionNotifications: notifications = [] } = run.invocations[0];
    if (!Array.isArray(notifications)) return { kind: "runner-error" };
    for (const notification of notifications) {
      if (notification.descriptor?.id !== "LL_PARTIAL_INSPECTION" || notification.level !== "warning") {
        return { kind: "runner-error" };
      }
      findings.push({
        code: "LL_PARTIAL_INSPECTION",
        level: "warning",
        message: "LintLang could not inspect all content. Review the JSON scan report for details.",
        startLine: 1,
        endLine: 1,
      });
    }
    return { kind: "findings", findings };
  } catch {
    return { kind: "runner-error" };
  }
}

function scan(pythonPath, cwd, filename, relative, text) {
  // The selected interpreter is absolute. Windows may need its system
  // directory for process libraries. Nothing else comes from the host env.
  const env = process.platform === "win32" && process.env.SystemRoot
    ? { SystemRoot: process.env.SystemRoot }
    : {};
  return new Promise((resolve) => {
    const child = execFile(
      pythonPath,
      ["-I", "-B", "-X", "utf8", "-c", bridge, filename, relative],
      {
        cwd,
        env,
        encoding: "utf8",
        shell: false,
        windowsHide: true,
        timeout: 15000,
        killSignal: "SIGKILL",
        maxBuffer: 2 * 1024 * 1024,
      },
      (error, stdout, stderr) => {
        if (error?.killed) {
          resolve({ kind: "runner-error" });
          return;
        }
        resolve(parseScan(error ? error.code : 0, stdout, stderr));
      },
    );
    // An unsupported document or missing CLI can terminate before stdin is read.
    child.stdin.on("error", () => {});
    child.stdin.end(text, "utf8");
  });
}

module.exports = { bridge, parseScan, scan, legacyRunnerVersions };
