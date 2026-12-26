import re
import shutil
import sys
import tarfile
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from hatchling.build import build_sdist

# A published artifact must not describe the machine it was built on. Absolute
# home-directory paths and the names of unrelated private repositories mean
# nothing to someone who downloaded a tarball, and they leak more than they
# help.
#
# This guards the class rather than a filename. The first version of this fix
# excluded one document by name; a second document carrying the same paths was
# already shipping beside it, and the exclusion did not catch it because it was
# written against the example rather than the rule.
_LOCAL_PATH = re.compile(r"/(?:Users|home)/[A-Za-z0-9._-]+/")
_PRIVATE_REFERENCES = ("ai-infra", "Documents/HAL", "Documents/Codex")


def test_package_readme_links_work_outside_the_repository() -> None:
    # PyPI renders the root README without GitHub's repository-relative URLs.
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
    markdown_links = re.findall(r"\]\(\s*<?([^\s)>]+)", readme)
    reference_links = re.findall(r"(?m)^ {0,3}\[[^]\n]+\]:[ \t]*<?([^\s>]+)", readme)
    html_links = re.findall(r"\b(?:src|href)\s*=\s*[\"']([^\"']+)[\"']", readme)

    relative_links = [
        target
        for target in markdown_links + reference_links + html_links
        if not urlsplit(target).netloc
    ]
    assert not relative_links, f"Links in the published README need an absolute URL: {relative_links}"


@pytest.fixture(scope="module")
def sdist(tmp_path_factory):
    """Inspect a single build with representative local-only files."""
    tmp_path = tmp_path_factory.mktemp("package")
    repo_root = Path(__file__).parents[1]
    source = tmp_path / "source"
    shutil.copytree(
        repo_root,
        source,
        ignore=shutil.ignore_patterns(
            ".git", ".venv", "venv", "build", "dist", "*.egg-info"
        ),
    )
    virtualenv_bin = source / "venv" / "bin"
    virtualenv_bin.mkdir(parents=True)
    interpreter = virtualenv_bin / "python"
    try:
        interpreter.symlink_to(sys.executable)
    except OSError:
        # Windows commonly denies symlink creation without Developer Mode.
        interpreter.write_text("virtualenv interpreter placeholder")
    for directory in ("env", "ENV"):
        candidate = source / directory / "bin"
        candidate.mkdir(parents=True, exist_ok=True)
        (candidate / "python").write_text("virtualenv interpreter placeholder")

    output = tmp_path / "dist"
    output.mkdir()
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(source)
        artifact = output / build_sdist(str(output), {})

    with tarfile.open(artifact) as archive:
        # This module itself names the private strings it checks for.
        contents = dict.fromkeys(archive.getnames(), "")
        for member in archive:
            if member.isfile() and not member.name.endswith("/tests/" + Path(__file__).name):
                contents[member.name] = archive.extractfile(member).read().decode("utf-8", errors="replace")
        return contents


def test_sdist_excludes_local_files(sdist):
    for name in sdist:
        assert not {"venv", ".venv", "env", "ENV", ".hermes"}.intersection(Path(name).parts), name
        assert not name.endswith("/.github/workflows/hermes-quality.yml")
        assert Path(name).name != "WORKSPACE.md"


def test_sdist_contains_no_local_filesystem_paths(sdist) -> None:
    offenders = {
        name: match.group(0)
        for name, text in sdist.items()
        if (match := _LOCAL_PATH.search(text))
    }
    assert not offenders, (
        "published source distribution describes the machine it was built on: "
        + ", ".join(f"{name} ({path})" for name, path in sorted(offenders.items()))
    )


def test_sdist_names_no_private_repositories(sdist) -> None:
    offenders = {
        name: reference
        for name, text in sdist.items()
        for reference in _PRIVATE_REFERENCES
        if reference in text
    }
    assert not offenders, (
        "published source distribution references unrelated private repositories: "
        + ", ".join(f"{name} ({ref})" for name, ref in sorted(offenders.items()))
    )
