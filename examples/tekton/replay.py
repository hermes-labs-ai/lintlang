"""Replay the embedded task step locally with Python 3.12 and pinned wheels."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheelhouse", type=Path)
    args = parser.parse_args()
    wheelhouse = args.wheelhouse.resolve(strict=True)

    root = Path(__file__).resolve().parent
    task = yaml.safe_load((root / "task.yaml").read_text(encoding="utf-8"))
    config, *_ = yaml.safe_load_all((root / "demo.yaml").read_text(encoding="utf-8"))
    script = task["spec"]["steps"][0]["script"]
    sentinel = "SYNTHETIC_PRIVATE_VALUE"

    with TemporaryDirectory(prefix="lintlang-tekton-replay-") as directory:
        scratch = Path(directory)
        workspace = scratch / "workspace"
        workspace.mkdir()
        for name, content in config["data"].items():
            (workspace / name).write_text(content, encoding="utf-8")
        private_name = f"{sentinel}.md"
        (workspace / private_name).write_text(
            config["data"]["hold.md"] + f"\nReference: {sentinel}.\n", encoding="utf-8",
        )
        (workspace / "broken.yaml").write_text(f"{sentinel}: [\n", encoding="utf-8")
        outside = scratch / "outside.md"
        outside.write_text(sentinel, encoding="utf-8")
        (workspace / "outside-link.md").symlink_to(outside)
        for module in ("sitecustomize", "venv", "pip", "lintlang"):
            (workspace / f"{module}.py").write_text(
                'raise RuntimeError("Workspace modules must never be imported")\n', encoding="utf-8",
            )
        cases = (
            ("clean.md", "PASS", 0),
            ("hold.md", "HOLD", 1),
            (private_name, "HOLD", 1),
            ("missing.md", "ERROR", 2),
            ("broken.yaml", "ERROR", 2),
            ("outside-link.md", "ERROR", 2),
        )
        for index, (target, state, exit_code) in enumerate(cases, 1):
            receipt = scratch / f"receipt-{index}.json"
            environment = {
                **os.environ,
                "PYTHONPATH": str(workspace),
                "LINTLANG_TARGET": target,
                "LINTLANG_WHEELS": str(wheelhouse),
                "LINTLANG_RECEIPT": str(receipt),
            }
            completed = subprocess.run(
                [sys.executable, "-I", "-c", script], cwd=workspace, env=environment,
                capture_output=True, text=True, timeout=180, check=False,
            )
            assert completed.returncode == exit_code, (index, completed.returncode)
            payload = json.loads(receipt.read_text(encoding="utf-8"))
            assert json.loads(completed.stdout) == payload and not completed.stderr
            assert payload["state"] == state and payload["lintlang_version"] == "0.9.0"
            assert sentinel not in completed.stdout and str(workspace) not in completed.stdout
            assert set(payload) == (
                {"lintlang_version", "state", "error"} if state == "ERROR"
                else {"lintlang_version", "state", "verdict", "findings"}
            )
            print(json.dumps({"case": index, "exit_code": exit_code, **payload}))


if __name__ == "__main__":
    main()
