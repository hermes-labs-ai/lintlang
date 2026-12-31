"""Keep source identity, discovery membership and scan results together."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from .scanner import ScanResult, build_input_filter, input_error_result
from .workspace_args import UNENCODABLE_PATH

PATH_ERROR = "Scan output error: source paths must be UTF-8 encodable."


class IdentityError(ValueError):
    """A virtual document cannot safely share an on-disk file's identity."""


class AliasError(ValueError):
    """Two paths to one baseline source selected different content."""


def _identity(path: Path, *, discovered: bool = False) -> Path:
    try:
        return path.resolve()
    except (OSError, RuntimeError):
        # Python <3.13 may raise RuntimeError for a symlink loop. Keep
        # explicit requests so the scanner can report their errors.
        return path if discovered else path.absolute()


def _root_error(root: Path, independent: bool) -> str | None:
    if UNENCODABLE_PATH.search(str(root)):
        return PATH_ERROR
    if independent:
        try:
            root.lstat()
        except OSError as error:
            return f"Cannot inspect discovery root: {error}"
        if root.is_symlink():
            return "A discovery root cannot be a symlink."
    if root.is_dir():
        return None
    if not root.exists():
        return "Discovery root not found"
    if independent:
        return "Discovery root is not a directory."
    return (
        "Discovery root is not a directory. '--discover' takes an optional ROOT directory, "
        "so 'scan --discover FILE' reads FILE as that root; write "
        "'scan FILE --discover' or 'scan --discover . FILE' instead."
    )


@dataclass
class ScanBatch:
    """Paths keep their display spelling. Only resolved identities decide
    whether a directory also selected an explicitly requested input.
    """

    paths: list[str]
    requested: set[Path]
    stdin_identity: Path | None = None
    results: dict[str, ScanResult] = field(default_factory=dict)
    swept: set[str] = field(default_factory=set)
    selection_paths: dict[Path, Path] = field(default_factory=dict)
    skipped_links: int = 0
    left_out: list[Path] = field(default_factory=list)
    pruned: list[Path] = field(default_factory=list)
    _discovered: set[str] = field(default_factory=set)
    _members: dict[str, list[str]] = field(default_factory=dict)

    @classmethod
    def select(cls, args: argparse.Namespace) -> ScanBatch:
        requested = {_identity(Path(name)) for name in args.files if name != "-"}
        batch = cls([] if args.independent_roots else list(args.files), requested)
        baseline = args.baseline or args.write_baseline
        if args.stdin_filename and (requested or baseline) and not UNENCODABLE_PATH.search(args.stdin_filename):
            try:
                batch.stdin_identity = Path(args.stdin_filename).resolve()
                if batch.stdin_identity in requested or (baseline and batch.stdin_identity == baseline.resolve()):
                    raise IdentityError("--stdin-filename must differ from disk inputs and the active baseline.")
            except (OSError, RuntimeError) as error:
                raise IdentityError(f"Cannot resolve input identities: {error}") from error

        if args.independent_roots:
            for name in args.files:
                batch._discover(Path(name), args, set())
        elif args.discover is not None:
            batch._discover(Path(args.discover), args, {os.path.abspath(name) for name in batch.paths})
        return batch

    def _discover(self, root: Path, args: argparse.Namespace, explicit: set[str]) -> None:
        from .instructions import discover_instruction_files

        # Include errors attributed to the root itself in its cross-file group.
        key = str(root)
        keys = [key]
        if args.independent_roots:
            self._members[key] = keys
        self.requested.add(_identity(root))
        message = _root_error(root, args.independent_roots)
        if message is not None:
            self.results[key] = input_error_result(root, message)
            return

        try:
            is_filtered = build_input_filter(root, args.exclude)
        except (OSError, UnicodeError) as error:
            self.results[key] = input_error_result(root, f"Failed to read .lintlangignore: {error}")
            return

        links: list[Path] = []
        errors: list[OSError] = []
        files = discover_instruction_files(
            root, additional_names=frozenset(args.also_discover), skipped_symlinks=links,
            is_excluded=is_filtered, is_excluded_dir=is_filtered.excludes_directory, onerror=errors.append,
            pruned=self.pruned,
        )
        for error in sorted(errors, key=lambda item: str(item.filename or root)):
            failed = Path(error.filename) if error.filename else root
            keys.append(str(failed))
            self.results[str(failed)] = input_error_result(failed, f"Failed to traverse: {error}")
            if failed != root and _identity(failed, discovered=True) not in self.requested:
                self.swept.add(str(failed))
        for path in files:
            if os.path.abspath(path) in explicit and _identity(path, discovered=True) in self.requested:
                continue
            keys.append(str(path))
            self.paths.append(str(path))
            self._discovered.add(str(path))
            self.swept.add(str(path))
            if path.suffix == ".md":
                # A direct Claude agent may have a bare filename relative to ROOT.
                layout = Path(os.path.abspath(path))
                if layout.parent.parts[-2:] == (".claude", "agents"):
                    self.selection_paths[path] = layout
        self.skipped_links += len(links)
        mode = "--independent-roots" if args.independent_roots else "--discover"
        for link in links:
            display = repr(str(link)) if UNENCODABLE_PATH.search(str(link)) else str(link)
            print(
                f"Warning: {mode} skipped {display}: it is a symlink, and discovery "
                "does not follow symlinks. Pass its target as an explicit file to scan it.",
                file=sys.stderr,
            )

    def record(self, key: str, result: ScanResult, *, from_directory: bool = False) -> None:
        if from_directory:
            source = _identity(Path(key))
            if source == self.stdin_identity:
                raise IdentityError("--stdin-filename must differ from files selected by a directory scan.")
            if source not in self.requested:
                self.swept.add(key)

        # An error survives another read. A contextual skip (such as
        # Python code below tests/) cannot replace an actual inspection.
        previous = self.results.get(key)
        if previous is not None:
            if previous.input_error is not None:
                return
            if result.input_error is None and result.skipped is not None and previous.skipped is None:
                return
        self.results[key] = result

    def is_settings_only(self, key: str) -> bool:
        """Did the scan itself pick up a file that 1.0.0 did not match? For --allow-empty it does not count."""
        from ._agent_paths import is_configuration, is_unsupported

        path = os.path.abspath(key)
        return key in self.swept and (is_unsupported(path) or (key in self._discovered and is_configuration(path)))

    def left_out_names(self) -> list[str]:
        """Documentation a directory scan passed over and no other input read."""
        read = {os.path.realpath(key) for key in self.results}
        return sorted({str(path) for path in self.left_out if os.path.realpath(path) not in read})

    def pruned_note(self) -> str:
        """Name the build output, dependency and cache folders that were not opened."""
        names = sorted({str(path) for path in self.pruned})
        return f"Folders not opened ({len(names)}): {', '.join(names)}" if names else ""

    def check_paths(self, output_format: str) -> None:
        # Keep original keys for repository output validation. A fabricated
        # replacement path could collide with a real input.
        for key in self.results:
            if UNENCODABLE_PATH.search(key):
                message = PATH_ERROR
                if output_format not in {"sarif", "gitlab"}:
                    message += f" Received {key!r}."
                self.results[key] = input_error_result("", message)
                self.swept.discard(key)

    def deduplicate(self, baseline: Path | None) -> None:
        """Exclude the active baseline and merge only equivalent source aliases."""
        if not baseline and not self._discovered:
            return
        from .baseline import equivalent_aliases

        unique: dict[str, ScanResult] = {}
        seen: dict[Path, list[ScanResult]] = {}
        resolved_baseline = baseline.resolve() if baseline else None
        for key, result in self.results.items():
            # An unresolvable input failure must never disappear during filtering.
            if result.input_error is not None:
                unique[key] = result
                continue
            try:
                source = Path(result.file).resolve()
            except (OSError, RuntimeError):
                if baseline:
                    raise
                unique[key] = result
                continue
            if source == resolved_baseline:
                continue
            previous = seen.setdefault(source, [])
            if previous and (baseline or key in self._discovered):
                if any(equivalent_aliases(other, result, source) for other in previous):
                    continue
                if baseline:
                    raise AliasError(
                        f"Conflicting scans for aliases {previous[0].file!r} and {result.file!r}. "
                        "Scan one path at a time with a baseline."
                    )
            previous.append(result)
            unique[key] = result
        self.results = unique

    def description(self, args: argparse.Namespace) -> str:
        return " ".join(self.paths) if self.paths else str(args.discover)

    def groups(self) -> Iterator[tuple[str | None, dict[str, ScanResult]]]:
        """Keep missing evidence local to the selected workspace."""
        if not self._members:
            yield None, self.results
        for root, keys in self._members.items():
            yield root, {key: self.results[key] for key in keys if key in self.results}
