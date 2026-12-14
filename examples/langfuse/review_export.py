"""Review literal instructions in a Langfuse export with the LintLang CLI."""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

DYNAMIC_TAG = re.compile(r"{{[^{}]*}}|@@@langfusePrompt:.*?@@@")


def records(data):
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list) or not data:
        raise ValueError("Expected a nonempty Langfuse export array or one synced prompt object.")

    for index, record in enumerate(data):
        if (
            not isinstance(record, dict)
            or not isinstance(record.get("name"), str)
            or not record["name"].strip()
            or type(record.get("version")) is not int
            or record["version"] < 1
        ):
            raise ValueError(f"Record {index} needs a prompt name and positive integer version.")
        yield record


def reviewable_blocks(record, label):
    prompt = record.get("prompt")
    if record.get("type") == "text" and isinstance(prompt, str):
        yield "prompt", prompt
        return
    if record.get("type") != "chat" or not isinstance(prompt, list):
        raise ValueError(f"{label}: expected a text string or chat message array in prompt.")

    for index, message in enumerate(prompt):
        location = f"prompt[{index}]"
        if not isinstance(message, dict):
            raise ValueError(f"{label} {location}: expected a message object.")
        if message.get("type") == "placeholder" and isinstance(message.get("name"), str):
            print(f"{label} {location}: SKIP message placeholder")
        elif not isinstance(message.get("role"), str) or not isinstance(message.get("content"), str):
            raise ValueError(f"{label} {location}: expected a message with string role and content.")
        elif message["role"] in ("system", "developer"):
            yield f"{location}.content", message["content"]
        else:
            print(f"{label} {location}: SKIP role {json.dumps(message['role'])}")


def scan(text, label, fail_on):
    command = [sys.executable, "-m", "lintlang", "scan", "-", "--stdin-filename", "langfuse-prompt.txt", "--format", "json"]
    if fail_on:
        command.extend(("--fail-on", fail_on))
    try:
        result = subprocess.run(command, input=text.encode("utf-8"), capture_output=True, check=False, timeout=30)
        entries = json.loads(result.stdout)
        entry = entries[0]
        verdict = entry["verdict"]
        if (
            len(entries) != 1
            or entry.get("input_error")
            or not entry.get("inspected", {}).get("system_prompt")
            or entry.get("not_inspected")
            or verdict not in ("PASS", "REVIEW", "FAIL")
            or result.returncode not in (0, 1)
        ):
            raise ValueError
        findings = [
            f"{label}:{finding.get('line') or '?'}: {finding['code']} ({finding['severity']})"
            for finding in entry["structural_findings"]
        ]
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, IndexError, TypeError):
        raise ValueError(
            f"{label}: scan did not complete. Confirm LintLang 0.10.0 is installed in this Python."
        ) from None

    print(f"{label}: {verdict}")
    for finding in findings:
        print(finding)
    if DYNAMIC_TAG.search(text):
        print(f"{label}: variables and prompt references stay unresolved")
    return result.returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, help="Bulk export or Git-synced prompt JSON")
    parser.add_argument("--name", help="Review only this exact prompt name")
    parser.add_argument("--version", type=int, help="Review only this version of --name")
    parser.add_argument("--fail-on", choices=("review", "fail"), help="Exit 1 on the selected LintLang threshold")
    args = parser.parse_args()
    if args.version is not None and (not args.name or args.version < 1):
        parser.error("--version needs --name and a positive integer")

    reviewed = 0
    unreviewed = 0
    status = 0
    try:
        data = json.loads(args.export.read_text(encoding="utf-8-sig"))
        for record in records(data):
            if args.name is not None and record["name"] != args.name:
                continue
            if args.version is not None and record["version"] != args.version:
                continue
            label = f"{json.dumps(record['name'])} v{record['version']}"
            count_before = reviewed
            for location, block in reviewable_blocks(record, label):
                if not block.strip():
                    print(f"{label} {location}: SKIP empty instruction")
                    continue
                if not DYNAMIC_TAG.sub("", block).strip():
                    print(f"{label} {location}: SKIP instruction consists only of unresolved variables or references")
                    continue
                status = max(status, scan(block, f"{label} {location}", args.fail_on))
                reviewed += 1
            if reviewed == count_before:
                print(f"{label}: no literal instructions reviewed")
                unreviewed += 1
    except (OSError, UnicodeError, json.JSONDecodeError):
        print("ERROR: could not read the export as UTF-8 JSON.", file=sys.stderr)
        return 2
    except ValueError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2

    if not reviewed:
        print("ERROR: no matching literal instructions to review.", file=sys.stderr)
        return 2
    print(f"Reviewed {reviewed} instruction block(s). Prompt versions without reviewable instructions: {unreviewed}.")
    if args.fail_on and unreviewed:
        print("ERROR: the gate requires literal instructions in every selected prompt version.", file=sys.stderr)
        return 2
    return status


if __name__ == "__main__":
    raise SystemExit(main())
