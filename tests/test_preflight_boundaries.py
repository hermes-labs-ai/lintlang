"""Preflight boundary checks for explicit context and Unicode input."""

import hashlib
import json
import subprocess
import sys

import pytest

from lintlang.preflight import (
    ContextBinding,
    ContextContract,
    ContextRequirement,
    ContextSource,
    Delivery,
    PreflightRequest,
    Status,
    preflight_text,
)


def cli(prompt, context_path=None):
    args = [sys.executable, "-m", "lintlang", "preflight", "-", "--format", "json"]
    if context_path is not None:
        args += ["--context", str(context_path)]
    result = subprocess.run(args, input=prompt, capture_output=True, encoding="utf-8", check=False)
    return result, json.loads(result.stdout)


@pytest.mark.parametrize("contents", [b"", b"  ", b'{"bindings":[],"bindings":[]}'])
def test_explicit_invalid_context_fails_closed(tmp_path, contents):
    context = tmp_path / "context.json"
    context.write_bytes(contents)
    process, result = cli("Summarize the evidence.", context)
    assert process.returncode == 2
    assert result["status"] == "ERROR"
    assert result["diagnostics"][0]["code"] == "INVALID_CONTEXT_JSON"
    assert process.stderr == ""


def test_no_context_and_empty_object_are_valid(tmp_path):
    context = tmp_path / "context.json"
    context.write_text("{}", encoding="utf-8")
    for path in (None, context):
        process, result = cli("Summarize the evidence.", path)
        assert process.returncode == 0
        assert result["status"] == "ALLOW"


def test_typed_contract_unicode_spans_and_redaction():
    prompt = "🐊 e\N{COMBINING ACUTE ACCENT} — Is it true that synthetic wetlands help?"
    secret = "private synthetic context Ω"
    contract = ContextContract(
        requirements=(ContextRequirement("format"),),
        bindings=(ContextBinding("format", secret, ContextSource.USER, Delivery.SIDE_CHANNEL),),
    )
    result = preflight_text(PreflightRequest(prompt, context=contract))
    assert result.status is Status.NOTICE
    finding = next(f for f in result.findings if f.rule_id == "PF001")
    span = finding.trigger.span
    assert span.start == prompt.index("Is it true that")
    assert prompt[span.start:span.end] == "Is it true that"
    assert finding.trigger.sha256 == hashlib.sha256(b"Is it true that").hexdigest()
    wire = json.dumps(json.loads(result.to_json()), ensure_ascii=False)
    assert prompt not in wire and secret not in wire


def test_malformed_typed_context_rejected():
    request = PreflightRequest(
        "Summarize the evidence.",
        context=ContextContract(bindings=(ContextBinding("format", [], ContextSource.USER, Delivery.SIDE_CHANNEL),)),
    )
    result = preflight_text(request)
    assert result.status is Status.ERROR
    assert result.diagnostics[0].code == "INVALID_BINDING"


def test_cli_redacts_unicode_prompt_and_context(tmp_path):
    context = tmp_path / "context.json"
    secret = "synthetic private context Ω"
    prompt = "🐊 Is it true that synthetic marshes help?"
    context.write_text(json.dumps({"bindings": [{"key": "format", "value": secret}]}), encoding="utf-8")
    process, result = cli(prompt, context)
    assert process.returncode == 0
    assert result["status"] == "NOTICE"
    trigger = next(f["trigger"] for f in result["findings"] if f["rule_id"] == "PF001")
    assert prompt[trigger["span"]["start"]:trigger["span"]["end"]] == "Is it true that"
    wire = json.dumps(result, ensure_ascii=False) + process.stderr
    assert prompt not in wire and secret not in wire
