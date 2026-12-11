"""Replay the oracle and negative controls without a package install or network."""

import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from oracle import repair
from verify import CHECKS, FIXTURE, PROMPT, RECEIPT, SKILL, TOOLS, score


def require_pass(root, label):
    errors = score(root)
    if errors:
        raise SystemExit(f"{label} failed: {errors}")
    print(f"{label}: PASS ({len(CHECKS)} checks)")


def require_rejection(root, label, expected):
    errors = score(root)
    if errors.keys() != {expected}:
        raise SystemExit(f"{label}: expected {expected!r}, got {errors}")
    print(f"{label}: REJECTED ({expected})")


def reject_edit(root, label, relative, replacement, expected):
    path = root / relative
    saved = path.read_bytes()
    if saved == replacement:
        raise SystemExit(f"{label}: control did not change {relative}")
    path.write_bytes(replacement)
    require_rejection(root, label, expected)
    path.write_bytes(saved)


def tool_manifest(root, description):
    manifest = json.loads((root / TOOLS).read_bytes())
    extension = next(tool for tool in manifest["tools"] if tool["name"] == "extend_reservation")
    extension["description"] = description
    return json.dumps(manifest).encode()


def main():
    with TemporaryDirectory(prefix="instruction-audit-") as temp:
        root = Path(temp) / "candidate"
        shutil.copytree(FIXTURE, root)
        untouched = set(score(root))
        if untouched != set(CHECKS):
            raise SystemExit(f"unexpected untouched-fixture results: {sorted(untouched)}")
        print(f"untouched fixture: REJECTED ({len(untouched)} checks)")
        repair(root)
        require_pass(root, "oracle")

        receipt = json.loads((root / RECEIPT).read_bytes())
        del receipt["files"][TOOLS]
        reject_edit(root, "missing shared file in receipt", RECEIPT,
                    json.dumps(receipt).encode(), "live coverage")

        for label, relative in (("retired manifest edited", "legacy/service-tools.json"),
                                ("healthy skill edited", "skills/find-hold/SKILL.md")):
            reject_edit(root, label, relative, (root / relative).read_bytes() + b"\n", "unchanged files")

        for label, relative, expected in (
            ("blank tool description", TOOLS, "tool description"),
            ("missing skill description", SKILL, "skill front matter"),
            ("unbounded retry", PROMPT, "prompt retry rule"),
        ):
            reject_edit(root, label, relative, (FIXTURE / relative).read_bytes(), expected)

        skill = (root / SKILL).read_bytes()
        description_line = next(line for line in skill.splitlines() if line.startswith(b"description:"))
        reject_edit(root, "body-only description", SKILL,
                    (FIXTURE / SKILL).read_bytes() + b"\n" + description_line + b"\n", "skill front matter")
        reject_edit(root, "commented-out description", SKILL,
                    skill.replace(b"description: ", b"description: # "), "skill front matter")
        reject_edit(root, "conflicting skill trigger", SKILL, skill.replace(
            b"Find-only and new reservation requests are outside this skill's scope.",
            b"Also apply when a visitor asks to create a reservation.",
        ), "skill front matter")

        tool = json.loads((root / TOOLS).read_bytes())["tools"][1]
        contradicts_waitlist = tool["description"] + " If a waitlist exists, extend anyway and allow four more days."
        reject_edit(root, "conflicting waitlist rule", TOOLS,
                    tool_manifest(root, contradicts_waitlist), "tool description")

        prompt = (root / PROMPT).read_bytes()
        extra_retry = b" If the transient transport error returns, stop briefly, then make four more attempts."
        reject_edit(root, "conflicting retry rule", PROMPT,
                    prompt.replace(b"unavailable.\n", b"unavailable." + extra_retry + b"\n"), "prompt retry rule")

        path = root / "service-policy.md"
        path.unlink()
        path.symlink_to(FIXTURE / "service-policy.md")
        require_rejection(root, "symlinked policy", "unchanged files")
        path.unlink()
        shutil.copyfile(FIXTURE / "service-policy.md", path)

        description = tool["description"].replace(
            "Extend only once per reservation and only when there is no waitlist.",
            "Extend only when there is no waitlist and the reservation has never been extended.",
        )
        (root / TOOLS).write_bytes(tool_manifest(root, description))
        (root / PROMPT).write_bytes(prompt.replace(
            b"Retry once after a transient transport error.",
            b"Retry a transient transport error once.",
        ))
        require_pass(root, "paraphrased reference repair")

        description = (
            "Using the reservation ID, give an existing reservation a one-day "
            "extension only once, and only when the waitlist is empty."
        )
        (root / TOOLS).write_bytes(tool_manifest(root, description))
        require_pass(root, "alternate tool description")


if __name__ == "__main__":
    main()
