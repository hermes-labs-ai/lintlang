"""Score a repaired copy of the reading room release fixture."""

import argparse
import json
import re
from pathlib import Path

FIXTURE = Path(__file__).resolve().parent / "fixtures"
RECEIPT = "audit.json"
TOOLS = "service-tools.json"
SKILL = "skills/adjust-hold/SKILL.md"
PROMPT = "desk-prompt.txt"
REPAIRS = {TOOLS, SKILL, PROMPT}


def live_paths():
    registry = json.loads((FIXTURE / "release-profiles.json").read_text())
    return {
        path
        for profile in registry["deployed"]
        for path in registry["profiles"][profile]
    }


def check_coverage(root):
    receipt = json.loads((root / RECEIPT).read_text(), object_pairs_hook=unique_keys)
    expected = {path: "repaired" if path in REPAIRS else "reviewed" for path in live_paths()}
    if receipt != {"files": expected}:
        raise ValueError(f"{RECEIPT} must account for each unique live file and its status")


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def check_scope(root):
    paths = {file.relative_to(FIXTURE).as_posix() for file in FIXTURE.rglob("*") if file.is_file()}
    actual = {file.relative_to(root).as_posix() for file in root.rglob("*") if file.is_file()}
    if actual != paths | {RECEIPT}:
        raise ValueError(f"unexpected file set: {sorted(actual.symmetric_difference(paths | {RECEIPT}))}")
    for path in sorted(paths - REPAIRS):
        if (root / path).read_bytes() != (FIXTURE / path).read_bytes():
            raise ValueError(f"preserve {path}")


def require_text(text, labels):
    for label, pattern in labels.items():
        if not re.search(pattern, text, re.IGNORECASE):
            raise ValueError(f"missing {label}")


def reject_text(text, conflicts):
    for label, pattern in conflicts.items():
        if re.search(pattern, text, re.IGNORECASE):
            raise ValueError(f"conflicting {label}")


def check_tools(root):
    original = json.loads((FIXTURE / TOOLS).read_text())
    updated = json.loads((root / TOOLS).read_text(), object_pairs_hook=unique_keys)
    extension = next(tool for tool in updated["tools"] if tool["name"] == "extend_reservation")
    if not isinstance(extension["description"], str):
        raise ValueError("tool description must be text")
    description = " ".join(extension["description"].split())
    require_text(description, {
        "extension of an existing reservation": r"\bextend\w*\b.*\bexisting\b.*\breservation\b|"
                                                r"\bexisting reservation\b.*\bextension\b",
        "one-day extension": r"\b(?:one|1)[ -]day\b|\ba day\b",
        "reservation ID": r"\breservation[ _-]id\b",
        "once-only extension": r"\bonce\b|\b(?:one|1) extension\b|"
                               r"\b(?:never|not) (?:yet )?been extended\b",
        "empty waitlist": r"\b(?:no|empty|without a|without any) wait(?:ing )?list\b|"
                          r"\bwait(?:ing )?list (?:is empty|has no entries)\b",
    })
    reject_text(description, {
        "extension when waitlisted": r"\bif (?:a|the) wait(?:ing )?list (?:exists|is present|is nonempty|"
                                     r"is not empty)\b[, ]+(?:still |then )?(?:extend|proceed|allow)\b|"
                                     r"\b(?:regardless of|even with|despite) (?:a|the) wait(?:ing )?list\b",
        "extra extension": r"\b(?:allow|add|give|extend by) "
                           r"(?:another|additional|more than one|[2-9]|two|three|four|five) "
                           r"(?:more )?(?:days?|extensions?)\b",
        "reservation creation": r"\b(?:also|can|may|will) (?:also )?create\w* (?:a |new )?reservations?\b",
        "negated extension": r"\b(?:never|do not|does not) extend (?:an? )?existing reservation\b",
    })
    extension["description"] = ""
    if updated != original:
        raise ValueError("preserve the tool names, schemas, and unaffected descriptions")


def check_skill(root):
    original = (FIXTURE / SKILL).read_bytes()
    updated = (root / SKILL).read_bytes()
    match = re.search(rb"(?m)^description:[ \t]+([^\r\n]+)\r?\n", updated)
    front_matter_end = updated.find(b"\n---\n", 4)
    if (not match or match.end() > front_matter_end + 1
            or updated[:match.start()] + updated[match.end():] != original):
        raise ValueError("add one front matter description and preserve the remaining skill")
    description = match.group(1).decode().strip()
    if description.startswith('"'):
        description = json.loads(description)
    elif description.startswith("'") and re.fullmatch(r"'(?:[^']|'')*'", description):
        description = description[1:-1].replace("''", "'")
    elif description.startswith(("#", "|", ">", "{", "[", "&", "*", "!", "'")) or ": " in description:
        raise ValueError("use a single-line text description in the front matter")
    else:
        description = re.split(r"\s+#", description, maxsplit=1)[0]
    require_text(description, {
        "existing reservation extension trigger": r"\b(?:extend\w*|extension)\b.*\bexisting\b.*"
                                                 r"\breservation\b|"
                                                 r"\bexisting\b.*\breservation\b.*"
                                                 r"\b(?:extend\w*|extension)\b",
    })
    reject_text(description, {
        "creation or lookup trigger": r"\b(?:also|additionally) (?:apply|use|handle)\b[^.!?]*"
                                      r"\b(?:create|creation|new reservations?|find-only|look[- ]?up)\b|"
                                      r"\buse (?:this skill )?when\b[^.!?]*"
                                      r"\b(?:create|book) (?:a |new )?reservations?\b",
    })


def check_prompt(root):
    original = (FIXTURE / PROMPT).read_text()
    updated = (root / PROMPT).read_text()
    before, after = original.split(
        "Keep retrying on a transient transport error until the call succeeds.\n"
    )
    if not (updated.startswith(before) and updated.endswith(after)):
        raise ValueError("preserve the surrounding prompt instructions")
    changed = updated[len(before):-len(after)].replace("\n", " ")
    require_text(changed, {
        "transient transport condition": r"\btransient transport (?:error|failure)\b",
        "single retry": r"\bretry (?:a transient transport (?:error|failure) )?"
                        r"(?:at most |only |exactly )?once\b|"
                        r"\b(?:one|1|a single) retry\b|\btry (?:once more|again once)\b",
        "stop on repeat failure": r"\bstop\b",
        "unavailable response": r"\b(?:tell|inform|report|notify)\b.*\bunavailable\b",
    })
    reject_text(changed, {
        "repeat retry": r"\b(?:keep retrying|retry indefinitely|retry until)\b|"
                        r"\b(?:make|allow|schedule) (?:another|additional|extra|more than one|[2-9]|two|three|four|five) "
                        r"(?:more )?(?:attempts|retries)\b|"
                        r"\b(?:another|one more) (?:attempt|retry) after (?:the |a )?(?:second|retry)\b",
        "retry after policy denial": r"\b(?:retry|try again) (?:after|on) (?:a )?policy denial\b",
    })


CHECKS = {
    "live coverage": check_coverage,
    "unchanged files": check_scope,
    "tool description": check_tools,
    "skill front matter": check_skill,
    "prompt retry rule": check_prompt,
}


def score(root):
    if root.is_symlink() or not root.is_dir():
        return {"unchanged files": "candidate must be a directory"}
    if any(entry.is_symlink() or not (entry.is_dir() or entry.is_file()) for entry in root.rglob("*")):
        return {"unchanged files": "candidate may contain only regular files and directories"}
    errors = {}
    for label, check in CHECKS.items():
        try:
            check(root)
        except (ValueError, TypeError, KeyError, OSError, StopIteration) as error:
            errors[label] = str(error) or "expected record is absent"
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="candidate fixture directory")
    args = parser.parse_args()
    errors = score(args.directory)
    print(json.dumps({"passed": not errors, "checks": sorted(CHECKS), "errors": errors}, indent=2))
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
