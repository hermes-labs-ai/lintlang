"""Bind the release tag, project version and both publishable archives."""

from __future__ import annotations

import argparse
import re
import sys
import tarfile
import zipfile
from email.parser import BytesHeaderParser
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10, installed by build and pytest
    import tomli as tomllib

_COMPONENT = r"(?:0|[1-9][0-9]*)"
VERSION = re.compile(rf"{_COMPONENT}\.{_COMPONENT}\.{_COMPONENT}(?:rc[1-9][0-9]*)?")


def project_version(pyproject: Path) -> str:
    project = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]
    if project["name"] != "lintlang":
        raise ValueError("expected the lintlang project")
    version = project["version"]
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise ValueError("expected X.Y.Z or X.Y.ZrcN with a positive RC number and no leading zeros")
    return version


def verify_distributions(dist: Path, version: str) -> None:
    """A correct filename alone cannot prevent uploading a stable build for an RC."""
    base = f"lintlang-{version}"
    wheel = dist / f"{base}-py3-none-any.whl"
    sdist = dist / f"{base}.tar.gz"
    if set(dist.iterdir()) != {wheel, sdist}:
        raise ValueError(f"expected only {wheel.name} and {sdist.name} in {dist}")
    with zipfile.ZipFile(wheel) as archive:
        wheel_metadata = archive.read(f"{base}.dist-info/METADATA")
    with tarfile.open(sdist, "r:gz") as archive:
        member = archive.getmember(f"{base}/PKG-INFO")
        if not member.isfile():
            raise ValueError("expected a regular PKG-INFO file")
        with archive.extractfile(member) as stream:
            sdist_metadata = stream.read()
    for path, data in ((wheel, wheel_metadata), (sdist, sdist_metadata)):
        headers = BytesHeaderParser().parsebytes(data)
        if headers.get_all("Name") != ["lintlang"] or headers.get_all("Version") != [version]:
            raise ValueError(f"{path.name} metadata does not match lintlang {version}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", required=True)
    parser.add_argument("--pyproject", type=Path, default=Path("pyproject.toml"))
    parser.add_argument("--dist", type=Path, help="also verify the freshly built wheel and sdist")
    args = parser.parse_args(argv)

    try:
        version = project_version(args.pyproject)
        if args.tag != f"v{version}":
            raise ValueError(f"release tag {args.tag!r} does not match expected tag 'v{version}'")
        if args.dist:
            verify_distributions(args.dist, version)
    except (OSError, ValueError, KeyError, TypeError, tarfile.TarError, zipfile.BadZipFile) as error:
        print(f"release verification failed: {error}", file=sys.stderr)
        return 1
    print(f"release tag {args.tag} matches package version {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
