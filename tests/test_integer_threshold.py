"""Python threshold values must remain distinct after baseline review."""

from pathlib import Path

from lintlang.baseline import apply_baseline, create_baseline
from lintlang.scanner import scan_python_source


def test_one_unit_change_reopens_review(tmp_path):
    source = (Path(__file__).parents[1] / "samples" / "python_integer_threshold.py").read_text(encoding="utf-8")
    path = tmp_path / "score.py"
    original = source.replace("740_993", "740_992")
    baseline = create_baseline({"main": scan_python_source(original, path)}, tmp_path)
    assert len(baseline["entries"]) == 1
    assert apply_baseline({"main": scan_python_source(original, path)}, baseline, tmp_path) == {"main": 1}
    updated = scan_python_source(source, path)
    assert apply_baseline({"main": updated}, baseline, tmp_path) == {"main": 0}
    assert [f.evidence for f in updated.structural_findings] == ["min_score = 9007199254740993"]


def test_small_integer_and_float_keep_their_rendering():
    scan = scan_python_source("min_score = 2\nmax_score = 0.75\n", "score.py")
    assert [f.evidence for f in scan.structural_findings] == ["min_score = 2.0", "max_score = 0.75"]


def test_very_large_hex_integer_needs_no_float_or_decimal_conversion():
    literal = "0x1" + "0" * 5000
    scan = scan_python_source(f"min_score = {literal}\n", "score.py")
    assert scan.input_error is None
    assert [f.evidence for f in scan.structural_findings] == [f"min_score = {literal}"]


def test_large_integer_with_uncertain_calibration_keeps_exact_evidence():
    scan = scan_python_source("min_score = 9007199254740993  # TODO calibrate on a larger set\n", "score.py")
    finding, = scan.structural_findings
    assert "9007199254740993" in finding.description
    assert finding.evidence.startswith("min_score = 9007199254740993  #")
