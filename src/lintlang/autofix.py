"""Conservative rewrites for the first instruction under an explicit heading."""

from __future__ import annotations

import difflib
import errno
import os
import re
import stat
import sys
import tempfile
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from .preflight.scope import analyze_scope

_VERBOSITY_NEGATIVE = re.compile(r"Don't be verbose(?P<period>\.)?|Don’t be verbose(?P<curly_period>\.)?")
_SUPPORTED_SUFFIXES = {".md", ".txt", ".prompt"}
_INSTRUCTION_HEADER = re.compile(r"# Instructions(?:[ \t]+#+)?[ \t]*\r?\n(?:[ \t]*\r?\n)*")


def _html_comment_ranges(text: str) -> list[tuple[int, int]]:
    """Return comment spans, treating an unclosed comment as lasting to EOF."""
    ranges: list[tuple[int, int]] = []
    cursor = 0
    while (start := text.find("<!--", cursor)) >= 0:
        close = text.find("-->", start + 4)
        end = len(text) if close < 0 else close + 3
        ranges.append((start, end))
        cursor = end
        if close < 0:
            break
    return ranges


def _has_explicit_instruction_context(text: str, line_start: int) -> bool:
    """Require a literal top-level header and no preceding body content."""
    header = _INSTRUCTION_HEADER.match(text)
    return header is not None and header.end() == line_start


class AutoFixError(ValueError):
    """The requested automatic rewrite cannot be applied safely."""


@dataclass(frozen=True, slots=True)
class PreparedFix:
    path: Path
    original: bytes
    updated: bytes
    diff: str
    backup_path: Path
    file_mode: int
    device: int
    inode: int
    rewrite_count: int


def prepare_fix(path: str | Path, *, backup: bool = False) -> PreparedFix:
    """Prepare a byte-preserving rewrite without changing the input file."""
    source = Path(path)
    try:
        metadata = source.lstat()
    except OSError as error:
        raise AutoFixError(f"Cannot inspect {source}: {error}") from error

    if stat.S_ISLNK(metadata.st_mode):
        raise AutoFixError("Automatic fixes do not follow symbolic links.")
    if not stat.S_ISREG(metadata.st_mode):
        raise AutoFixError("Automatic fixes require one regular file.")
    if metadata.st_nlink > 1:
        raise AutoFixError("Automatic fixes do not modify hard-linked files.")
    if source.suffix.lower() not in _SUPPORTED_SUFFIXES:
        raise AutoFixError("Automatic fixes support only .md, .txt, and .prompt files.")

    try:
        original = source.read_bytes()
        text = original.decode("utf-8")
    except (OSError, UnicodeError) as error:
        raise AutoFixError(f"Cannot read UTF-8 input {source}: {error}") from error

    # An incomplete or malformed scope map is not evidence that any phrase is
    # live instruction text, so fail closed for the whole file.
    scope = analyze_scope(text)
    if scope.unavailable_reason is not None:
        raise AutoFixError(f"Cannot establish instruction scope: {scope.unavailable_reason}.")

    lines = text.splitlines(keepends=True)
    comments = _html_comment_ranges(text)
    offset = 0
    changed = False
    rewrite_count = 0
    updated_lines: list[str] = []
    for line in lines:
        content = line.rstrip("\r\n")
        newline = line[len(content) :]
        match = _VERBOSITY_NEGATIVE.fullmatch(content)
        in_comment = any(start <= offset < end for start, end in comments)
        if (
            match is not None
            and not in_comment
            and _has_explicit_instruction_context(text, offset)
            and scope.is_direct(offset, offset + len(content))
        ):
            period = "." if match.group("period") or match.group("curly_period") else ""
            updated_lines.append(f"Be concise{period}{newline}")
            changed = True
            rewrite_count += 1
        else:
            updated_lines.append(line)
        offset += len(line)

    updated = "".join(updated_lines).encode("utf-8") if changed else original
    backup_path = source.with_name(f"{source.name}.lintlang.bak")
    if changed and backup and backup_path.exists():
        raise AutoFixError(f"Backup already exists; refusing to overwrite {backup_path}.")

    diff = "".join(
        difflib.unified_diff(
            text.splitlines(keepends=True),
            updated.decode("utf-8").splitlines(keepends=True),
            fromfile=str(source),
            tofile=f"{source} (fixed)",
        )
    )
    return PreparedFix(
        source,
        original,
        updated,
        diff,
        backup_path,
        stat.S_IMODE(metadata.st_mode),
        metadata.st_dev,
        metadata.st_ino,
        rewrite_count,
    )


def _rename_exclusive(source: Path, destination: Path) -> None:
    """Publish on linkless volumes only with a native no-replace primitive."""
    # A pre-check followed by ordinary POSIX rename would lose a racing
    # writer's file. The stdlib exposes neither platform's exclusive flag.
    if "\0" in str(source) or "\0" in str(destination):
        raise OSError(errno.EINVAL, "Invalid backup path")
    if sys.platform not in {"darwin", "linux"}:
        raise OSError(errno.ENOTSUP, "Exclusive rename unavailable")
    try:
        import ctypes

        libc = ctypes.CDLL(None, use_errno=True)
        string, integer = ctypes.c_char_p, ctypes.c_int
        if sys.platform == "darwin":
            rename = libc.renamex_np
            rename.argtypes = [string, string, ctypes.c_uint]
            args = (os.fsencode(source), os.fsencode(destination), 0x00000004)  # RENAME_EXCL
        else:
            rename = libc.renameat2
            rename.argtypes = [integer, string, integer, string, ctypes.c_uint]
            # AT_FDCWD = -100, RENAME_NOREPLACE = 1.
            args = (-100, os.fsencode(source), -100, os.fsencode(destination), 1)
        rename.restype = integer
    except (ImportError, AttributeError) as error:
        raise OSError(errno.ENOTSUP, "Exclusive rename unavailable") from error
    if rename(*args) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), destination)


def _create_backup(prepared: PreparedFix) -> os.stat_result:
    """Publish complete, private backup bytes without clobbering a competing file."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=prepared.path.parent, prefix=".lintlang-backup-", delete=False
        ) as stream:
            temporary = Path(stream.name)
            if os.name == "posix" and os.fstat(stream.fileno()).st_mode & 0o077:
                raise OSError(errno.EACCES, "Filesystem cannot create a private backup")
            stream.write(prepared.original)
            stream.flush()
            os.fsync(stream.fileno())
            # Some volumes assign a stable file ID only after allocating data.
            identity = os.fstat(stream.fileno())
        if not os.path.samestat(identity, temporary.lstat()):
            temporary = None  # the name now belongs to another writer
            raise AutoFixError("Backup staging file changed before publication.")
        # Windows rename refuses an existing destination, including on
        # volumes without hard links. POSIX rename would overwrite it.
        if os.name == "nt":
            os.rename(temporary, prepared.backup_path)
            temporary = None
        else:
            try:
                os.link(temporary, prepared.backup_path)
            except OSError as error:
                if error.errno not in (errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS):
                    raise
                _rename_exclusive(temporary, prepared.backup_path)
                temporary = None
        return identity
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_fix(prepared: PreparedFix, *, backup: bool = False) -> None:
    """Persist a prepared rewrite atomically, optionally preserving exact bytes."""
    if prepared.updated == prepared.original:
        return

    def ensure_unchanged() -> None:
        current_metadata = prepared.path.lstat()
        if (
            not stat.S_ISREG(current_metadata.st_mode)
            or stat.S_ISLNK(current_metadata.st_mode)
            or current_metadata.st_nlink > 1
            or current_metadata.st_dev != prepared.device
            or current_metadata.st_ino != prepared.inode
            or stat.S_IMODE(current_metadata.st_mode) != prepared.file_mode
            or prepared.path.read_bytes() != prepared.original
        ):
            raise AutoFixError("Input changed after the diff was prepared; refusing to overwrite it.")
        # A writable directory can permit replacing even a read-only input.
        if prepared.file_mode & 0o222 == 0 or not os.access(prepared.path, os.W_OK):
            raise AutoFixError(f"Input is not writable; refusing to replace {prepared.path}.")

    try:
        ensure_unchanged()
    except OSError as error:
        raise AutoFixError(f"Cannot recheck {prepared.path} before writing: {error}") from error

    backup_identity = None
    if backup:
        try:
            backup_identity = _create_backup(prepared)
        except OSError as error:
            raise AutoFixError(f"Cannot create backup {prepared.backup_path}: {error}") from error

    temp_path: Path | None = None
    try:
        if backup_identity is not None:
            ensure_unchanged()
        descriptor, temp_name = tempfile.mkstemp(
            prefix=f".{prepared.path.name}.lintlang-",
            dir=prepared.path.parent,
        )
        temp_path = Path(temp_name)
        with os.fdopen(descriptor, "wb") as temp_file:
            temp_file.write(prepared.updated)
            temp_file.flush()
            os.fsync(temp_file.fileno())
        os.chmod(temp_path, prepared.file_mode)
        if backup_identity is not None:
            current = prepared.backup_path.lstat()
            if (
                not os.path.samestat(backup_identity, current)
                or not stat.S_ISREG(current.st_mode)
                or current.st_nlink != 1
                or current.st_mode != backup_identity.st_mode
                or prepared.backup_path.read_bytes() != prepared.original
            ):
                raise AutoFixError("Backup changed before the rewrite; refusing to replace the input.")
        ensure_unchanged()
        os.replace(temp_path, prepared.path)
        temp_path = None  # the name is available to other writers again
    except OSError as error:
        raise AutoFixError(f"Cannot write fixed file {prepared.path}: {error}") from error
    finally:
        if temp_path is not None:
            with suppress(OSError):
                temp_path.unlink(missing_ok=True)
