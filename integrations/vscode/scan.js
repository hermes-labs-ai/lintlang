"use strict";

const { execFile } = require("node:child_process");

const supportedRunnerVersions = Object.freeze(["0.9.0", "0.9.1"]);

const bridge = `
import sys
from importlib.metadata import PackageNotFoundError, version

SUPPORTED_RUNNER_VERSIONS = ${JSON.stringify(supportedRunnerVersions)}

try:
    runner_version = version("lintlang")
    if runner_version not in SUPPORTED_RUNNER_VERSIONS:
        raise SystemExit(5)
except PackageNotFoundError:
    raise SystemExit(5)

# The pinned CLI can ask Git to list tracked files for H4. It catches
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

# Pass the installed distribution version to the host so it can require an
# exact match with the version embedded in the CLI's SARIF output.
print("LL_EDITOR_RUNNER_VERSION=" + runner_version, file=sys.stderr)

from lintlang.cli import main
from lintlang.instructions import is_recognized_instruction_path

filename, relative = sys.argv[1:]
if not is_recognized_instruction_path(relative):
    raise SystemExit(4)
raise SystemExit(main(["scan", "-", "--stdin-filename", filename, "--format", "sarif"]))
`;

function parseScan(code, stdout, stderr = "") {
  if (code === 4) return { kind: "unsupported" };
  if (code === 5) return { kind: "runner-version" };
  if (code !== 0 && code !== 1) return { kind: "runner-error" };

  try {
    const markers = stderr
      .split(/\r?\n/)
      .filter((line) => line.startsWith("LL_EDITOR_RUNNER_VERSION="));
    if (markers.length !== 1) return { kind: "runner-version" };
    const markerMatch = /^LL_EDITOR_RUNNER_VERSION=(.+)$/.exec(markers[0]);
    const runnerVersion = markerMatch?.[1] || "";
    if (!supportedRunnerVersions.includes(runnerVersion)) {
      return { kind: "runner-version" };
    }
    const report = JSON.parse(stdout);
    const run = report.runs?.[0];
    if (
      report.version !== "2.1.0" ||
      report.runs.length !== 1 ||
      run.tool?.driver?.name !== "LintLang" ||
      run.tool.driver.semanticVersion !== runnerVersion ||
      run.invocations?.length !== 1 ||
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
        result.locations?.length !== 1 ||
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

module.exports = { bridge, parseScan, scan, supportedRunnerVersions };
