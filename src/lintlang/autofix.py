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
from io import StringIO
from pathlib import Path

from .preflight.scope import analyze_scope

_VERBOSITY_NEGATIVE = re.compile(r"Don['’]t be verbose(?P<period>\.)?")
_SUPPORTED_SUFFIXES = {".md", ".txt", ".prompt"}
_INSTRUCTION_HEADER = re.compile(r"# Instructions(?:[ \t]+#+)?[ \t]*\r?\n(?:[ \t]*\r?\n)*")
_SETEXT_UNDERLINE = re.compile(r" {0,3}(?:=+|-+)[ \t]*")
# Clear paragraph breaks: quotes, ATX headings, fences and list items.
_BLOCK_START = re.compile(r" {0,3}(?:>|#{1,6}(?:[ \t]|$)|~~~|`{3,}[^`]*$|(?:[-+*]|1[.)])[ \t]+[^ \t])")


def _standalone_instruction(text: str, *, markdown: bool) -> tuple[int, int] | None:
    """Select only a complete instruction immediately after the file-leading heading."""
    header = _INSTRUCTION_HEADER.match(text)
    if not header:
        return None
    # Keep Unicode separators inside the physical line for exact matching.
    body = StringIO(text[header.end():], newline="")
    first = body.readline().rstrip("\r\n")
    match = _VERBOSITY_NEGATIVE.fullmatch(first)
    if not match:
        return None
    for line in body:
        content = line.rstrip("\r\n")
        if not content.strip(" \t"):
            break
        if not match["period"]:
            # The next line could complete the sentence.
            return None
        if not markdown or _BLOCK_START.match(content):
            break
        # A Setext underline turns the entire preceding paragraph into a heading.
        if _SETEXT_UNDERLINE.fullmatch(content):
            return None
    return header.end(), header.end() + len(first)


def _preview(original: str, updated: str, source: Path) -> str:
    # Unified diff records are LF-delimited, even for unterminated input.
    records = difflib.unified_diff(
        StringIO(original).readlines(),
        StringIO(updated).readlines(),
        fromfile=str(source),
        tofile=f"{source} (fixed)",
    )
    return "".join(
        record if record.endswith("\n") else record + "\n\\ No newline at end of file\n"
        for record in records
    )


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

    span = _standalone_instruction(text, markdown=source.suffix.lower() == ".md")
    updated = original
    diff = ""
    if span is not None and scope.is_direct(*span):
        start, end = span
        replacement = "Be concise." if text[start:end].endswith(".") else "Be concise"
        fixed = text[:start] + replacement + text[end:]
        updated = fixed.encode("utf-8")
        diff = _preview(text, fixed, source)

    backup_path = source.with_name(f"{source.name}.lintlang.bak")
    if diff and backup and backup_path.exists():
        raise AutoFixError(f"Backup already exists; refusing to overwrite {backup_path}.")

    return PreparedFix(
        source,
        original,
        updated,
        diff,
        backup_path,
        stat.S_IMODE(metadata.st_mode),
        metadata.st_dev,
        metadata.st_ino,
        1 if diff else 0,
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
