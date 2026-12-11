"""Apply a reference repair to a fresh copy of the reading room fixture."""

import argparse
import json
from pathlib import Path

from verify import RECEIPT, live_paths

DESCRIPTIONS = {
    "service-tools.json": (
        "Extend an existing reading room reservation by one day using its reservation ID. "
        "Extend only once per reservation and only when there is no waitlist."
    ),
    "skills/adjust-hold/SKILL.md": (
        "Use when a visitor asks to extend an existing reading room reservation. "
        "Find-only and new reservation requests are outside this skill's scope."
    ),
}
RETRY_RULE = (
    "Retry once after a transient transport error. If the retry fails, stop and tell "
    "the visitor the service is unavailable."
)


def repair(root):
    path = root / "service-tools.json"
    tools = json.loads(path.read_text())
    for tool in tools["tools"]:
        if tool["name"] == "extend_reservation":
            tool["description"] = DESCRIPTIONS[path.name]
    path.write_text(json.dumps(tools, indent=2) + "\n")

    skill = "skills/adjust-hold/SKILL.md"
    path = root / skill
    opening, front_matter, body = path.read_text().split("---", maxsplit=2)
    path.write_text(f"{opening}---{front_matter}description: {DESCRIPTIONS[skill]}\n---{body}")

    path = root / "desk-prompt.txt"
    prompt = path.read_text().replace(
        "Keep retrying on a transient transport error until the call succeeds.", RETRY_RULE
    )
    path.write_text(prompt)

    changed = {skill, "service-tools.json", "desk-prompt.txt"}
    files = {path: "repaired" if path in changed else "reviewed" for path in sorted(live_paths())}
    (root / RECEIPT).write_text(json.dumps({"files": files}, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="fresh copy of the fixture")
    repair(parser.parse_args().directory)


if __name__ == "__main__":
    main()
