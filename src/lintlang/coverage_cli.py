"""Static coverage of project guide lines at a specified launch directory."""

from __future__ import annotations

import argparse
import json
import stat
import sys
from pathlib import Path

from .workspace_args import discovery_name

_DEFAULT_BYTES = 32 * 1024
_FILE_LIMIT = 4 * 1024 * 1024


def configure_coverage_parser(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "coverage", help="Estimate startup instruction coverage for one working directory",
        description="Project guides only. Static estimate, no model or harness execution. Reviews exit 0.",
    )
    parser.add_argument("root", type=Path, help="Explicit project boundary (usually the Git root)")
    parser.add_argument("--cwd", default=".", help="Launch directory relative to root (default: .)")
    parser.add_argument("--harness", required=True, choices=["codex", "claude-code"])
    parser.add_argument("--max-bytes", type=int, help="Codex project_doc_max_bytes (default: 32768)")
    parser.add_argument("--fallback", action="append", default=[], type=discovery_name,
                        help="Codex fallback text filename, repeat in priority order")
    parser.add_argument("--warn-bytes", type=int, help="Advise if selected source bytes exceed this team budget")
    parser.add_argument("--require", nargs=2, metavar=("GUIDE", "MARKER"), action="append", default=[],
                        help="Check a unique literal marker's complete line in a root-relative guide (repeatable)")
    parser.add_argument("--format", choices=["text", "json"], default="text")


def _relative(value: str) -> Path:
    path = Path(value)
    if not value.isprintable() or path.anchor or ".." in path.parts or "\\" in value or ":" in value:
        raise ValueError("expected a printable root-relative path with forward slashes")
    return path


def _guide(root: Path, path: Path) -> bool:
    """Accept regular guides and in-project aliases, never open a special file."""
    try:
        target = path.resolve(strict=True)
    except (FileNotFoundError, NotADirectoryError):
        return False
    if not target.is_relative_to(root):
        raise ValueError("guide resolves outside project")
    return stat.S_ISREG(target.stat().st_mode)


def _select(root: Path, dirs: list[Path], args: argparse.Namespace) -> list[Path]:
    if args.harness == "codex":
        chosen = []
        for directory in dirs:
            for name in ("AGENTS.override.md", "AGENTS.md", *args.fallback):
                if _guide(root, directory / name):
                    chosen.append(directory / name)
                    break
        return chosen

    # Default claude-md-or-agents-md policy applies across the entire ancestry.
    for names in (("CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md"), ("AGENTS.md", ".claude/AGENTS.md")):
        unique: dict[Path, Path] = {}
        for directory in dirs:
            for name in names:
                path = directory / name
                if _guide(root, path):
                    unique.setdefault(path.resolve(strict=True), path)
        if unique:
            return list(unique.values())
    return []


def _marker(data: bytes, marker: bytes, included: int) -> dict:
    start = data.find(marker)
    if start == -1:
        return {"status": "missing"}
    if data.find(marker, start + 1) != -1:
        return {"status": "ambiguous"}
    newline = data.find(b"\n", start)
    end = len(data) if newline == -1 else newline
    if end and data[end - 1] == 13:
        end -= 1
    line = data.count(b"\n", 0, start) + 1
    if end > included:
        return {"line": line, "status": "outside"}
    # Compare byte offsets in the source. Stripping comments first can join
    # unrelated fragments into another copy of the same marker.
    cursor = 0
    marker_end = start + len(marker)
    while (opening := data.find(b"<!--", cursor)) != -1 and opening < marker_end:
        # Markdown also allows the short closures <!--> and <!--->.
        closing = data.find(b"-->", opening + 2)
        if closing == -1 or closing + 3 > start:
            return {"line": line, "status": "comment"}
        cursor = closing + 3
    return {"line": line, "status": "covered"}


def _report(args: argparse.Namespace) -> dict:
    root = args.root.resolve(strict=True)
    cwd = (root / _relative(args.cwd)).resolve(strict=True)
    if not cwd.is_relative_to(root) or not cwd.is_dir():
        raise ValueError("expected a launch directory inside the project")
    dirs = [root]
    for part in cwd.relative_to(root).parts:
        dirs.append(dirs[-1] / part)
    if not cwd.relative_to(root).as_posix().isprintable():
        raise ValueError("unprintable working directory")
    limit = None
    if args.harness == "codex":
        if any((directory / ".git").exists() for directory in dirs[1:]):
            raise ValueError("nested Git boundary: specify the inner project root")
        limit = _DEFAULT_BYTES if args.max_bytes is None else args.max_bytes
    guides, checks = [], []
    for number, (name, marker) in enumerate(args.require, 1):
        if not marker.strip() or not marker.isprintable():
            raise ValueError("expected a nonempty single-line marker")
        checks.append({"id": number, "path": _relative(name).as_posix(), "status": "not-selected"})

    used = total = 0
    for path in _select(root, dirs, args):
        name = path.relative_to(root).as_posix()
        size = path.stat().st_size
        total += size
        included = 0
        item = {"path": name, "bytes": size}
        matching = [check for check in checks if check["path"] == name]
        if size > _FILE_LIMIT:
            if limit is not None:
                raise ValueError("Codex estimate supports files up to 4 MiB each")
            item["status"] = "oversize"
            for check in matching:
                check["status"] = "oversize"
        else:
            data = path.read_bytes()
            prefix = data if limit is None else data[:limit - used]
            if not prefix.decode("utf-8", errors="replace").strip():
                item["status"] = "blank" if size == len(prefix) else "omitted"
            else:
                included = len(prefix)
                item["status"] = "full" if included == size else "partial"
            if included < size and item["status"] != "blank":
                item["first_omitted_line"] = data.count(b"\n", 0, included) + 1
            for check in matching:
                marker = args.require[check["id"] - 1][1]
                check.update(_marker(data, marker.encode(), included))
        used += included
        guides.append({**item, "included_bytes": included})

    over = args.warn_bytes is not None and total > args.warn_bytes
    review = (over or not used or any(g["status"] != "full" for g in guides)
              or any(c["status"] != "covered" for c in checks))
    return {
        "estimate": "project-guides", "harness": args.harness, "cwd": cwd.relative_to(root).as_posix(),
        "max_bytes": limit, "warn_bytes": args.warn_bytes, "over_warning": over,
        "selected_bytes": total, "included_bytes": used, "guides": guides, "checks": checks,
        "result": "REVIEW" if review else "PASS",
    }


def run_coverage(args: argparse.Namespace) -> int:
    if args.harness != "codex" and (args.max_bytes is not None or args.fallback):
        print("Error: --max-bytes and --fallback apply only to Codex.", file=sys.stderr)
        return 2
    if any(n is not None and n < 0 for n in (args.max_bytes, args.warn_bytes)):
        print("Error: budgets must be nonnegative.", file=sys.stderr)
        return 2
    try:
        report = _report(args)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Coverage error: {error}", file=sys.stderr)
        return 1
    if args.format == "json":
        print(json.dumps(report, sort_keys=True))
        return 0
    print(f"{report['result']}  {args.harness}  cwd={report['cwd']}  static guide source estimate")
    print(f"  {report['included_bytes']}/{report['selected_bytes']} source bytes in scope"
          + (f" (limit {report['max_bytes']})" if report["max_bytes"] is not None else ""))
    if report["over_warning"]:
        print(f"  Selected guides exceed team budget of {args.warn_bytes} bytes.")
    for guide in report["guides"]:
        cutoff = guide.get("first_omitted_line")
        print(f"  {guide['path']}  {guide['included_bytes']}/{guide['bytes']}  {guide['status']}"
              + (f" from line {cutoff}" if cutoff else ""))
    for check in report["checks"]:
        line = check.get("line")
        print(f"  #{check['id']} {check['path']}" + (f":{line}" if line else "") + f"  {check['status']}")
    return 0
