import lzma
import runpy
import sys
import zlib
from pathlib import Path
from zipfile import ZipFile, ZipInfo

import pytest

CHECK = Path(__file__).resolve().parents[1] / "examples" / "skill-package-audit" / "check.py"
EXAMPLE = runpy.run_path(str(CHECK))
archived_instructions = EXAMPLE["archived_instructions"]
ENTRY = "word-count/SKILL.md"


@pytest.fixture
def skill_source(tmp_path):
    source = tmp_path / ENTRY
    source.parent.mkdir()
    source.write_bytes(b"Reviewed instructions\n")
    return source


def test_reads_the_packaged_skill_bytes(skill_source, tmp_path):
    package = tmp_path / "word-count.skill"
    with ZipFile(package, "w") as archive:
        archive.write(skill_source, ENTRY)
        archive.writestr("word-count/references/notes.md", "Additional material")

    assert archived_instructions(skill_source, package) == (ENTRY, skill_source.read_bytes())


@pytest.mark.parametrize("contents", [b"Previous instructions\n", b"Old"])
def test_rejects_stale_packages_even_at_the_same_size(skill_source, tmp_path, contents):
    package = tmp_path / "word-count.zip"
    with ZipFile(package, "w") as archive:
        archive.writestr(ENTRY, contents)

    with pytest.raises(ValueError, match="differs from the source"):
        archived_instructions(skill_source, package)


def test_rejects_a_missing_or_duplicated_entry(skill_source, tmp_path):
    package = tmp_path / "word-count.zip"
    with ZipFile(package, "w") as archive:
        archive.write(skill_source, "word-count/readme.md")
    with pytest.raises(ValueError, match="Expected exactly one"):
        archived_instructions(skill_source, package)

    with ZipFile(package, "w") as archive:
        archive.write(skill_source, ENTRY)
        with pytest.warns(UserWarning, match="Duplicate name"):
            archive.write(skill_source, ENTRY)
    with pytest.raises(ValueError, match="Expected exactly one"):
        archived_instructions(skill_source, package)


@pytest.mark.parametrize(
    ("member", "expected"),
    [
        ("word-count/./SKILL.md", "Noncanonical member path"),
        ("word-count/SKILL.md.", "Noncanonical member path"),
        ("word-count\\SKILL.md", "Noncanonical member path"),
        ("word-count/skill.md", "Expected exactly one"),
        ("word-count/SKILL.md/", "Expected exactly one"),
    ],
)
def test_rejects_ambiguous_instruction_names(skill_source, tmp_path, member, expected):
    package = tmp_path / "word-count.zip"
    member_info = ZipInfo(member)
    # Preserve the raw test name on Windows, where ZipInfo converts backslashes.
    member_info.filename = member
    with ZipFile(package, "w") as archive:
        archive.write(skill_source, ENTRY)
        archive.writestr(member_info, b"")

    with pytest.raises(ValueError, match=expected):
        archived_instructions(skill_source, package)


@pytest.mark.parametrize(
    "error",
    [zlib.error("broken compression"), lzma.LZMAError("broken compression"), EOFError("truncated member")],
)
def test_package_read_error_has_a_distinct_exit_status(skill_source, tmp_path, monkeypatch, capsys, error):
    package = tmp_path / "word-count.zip"
    with ZipFile(package, "w") as archive:
        archive.write(skill_source, ENTRY)

    def broken_read(*_args, **_kwargs):
        raise error

    main = EXAMPLE["main"]
    monkeypatch.setattr(ZipFile, "read", broken_read)
    monkeypatch.setattr(sys, "argv", [str(CHECK), str(skill_source.parent), str(package)])

    with pytest.raises(SystemExit) as raised:
        main()
    assert raised.value.code == 2
    assert f"Cannot read packaged {ENTRY}" in capsys.readouterr().err
