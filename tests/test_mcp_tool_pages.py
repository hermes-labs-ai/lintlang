"""The two halves of one catalog can hide a cross-page ambiguity."""

import asyncio
import json
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "mcp-inspector"
SCRIPT = EXAMPLE / "tool_pages.py"
collect_tools = runpy.run_path(str(SCRIPT))["collect_tools"]


def scan(catalog, expected):
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "lintlang",
            "scan",
            "-",
            "--stdin-filename",
            "tools.json",
            "--fail-on",
            "review",
            "--format",
            "json",
        ],
        input=json.dumps(catalog),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert run.returncode == expected, run.stderr
    (report,) = json.loads(run.stdout)
    assert report["inspected"]["tools"] == len(catalog["result"]["tools"])
    return [finding["code"] for finding in report["structural_findings"]]


@pytest.mark.parametrize("catalog", ["ambiguous", "clear"])
def test_demo_joins_pages_before_scanning(catalog):
    run = subprocess.run([sys.executable, str(SCRIPT), catalog], capture_output=True, text=True, check=True, timeout=15)
    joined = json.loads(run.stdout)
    assert joined == json.loads((EXAMPLE / f"{catalog}.json").read_text(encoding="utf-8"))
    if catalog == "ambiguous":
        first, last = joined["result"]["tools"]
        assert scan({"result": {"tools": [first], "nextCursor": "more"}}, 0) == []
        assert scan({"result": {"tools": [last]}}, 0) == []
        assert scan(joined, 1) == ["H1.6"]
    else:
        assert scan(joined, 0) == []


def test_follow_opaque_cursors_even_after_an_empty_page():
    pages = {
        None: {"tools": [], "nextCursor": ""},
        "": {"tools": [{"name": "a"}], "nextCursor": "  +/==  "},
        "  +/==  ": {"tools": [{"name": "b"}]},
    }
    seen = []

    async def fetch(cursor):
        seen.append(cursor)
        return pages[cursor]

    result = asyncio.run(collect_tools(fetch, max_pages=3))
    assert result == {"result": {"tools": [{"name": "a"}, {"name": "b"}]}}
    assert seen == list(pages)


@pytest.mark.parametrize(
    "last",
    [
        None,
        {},
        {"tools": {}},
        {"tools": [None]},
        {"tools": [{"name": " "}]},
        {"tools": [{"name": "a"}]},
        {"tools": [], "nextCursor": None},
        {"tools": [], "nextCursor": "more"},
        {"resultType": "input_required", "tools": []},
    ],
)
def test_bad_later_page_never_returns_a_partial_catalog(last):
    async def fetch(cursor):
        return {"tools": [{"name": "a"}], "nextCursor": "more"} if cursor is None else last

    with pytest.raises(ValueError):
        asyncio.run(collect_tools(fetch))


def test_unfinished_empty_and_single_page_lists():
    async def page(cursor):
        return {"tools": [{"name": "a"}], "nextCursor": "more"}

    async def empty(cursor):
        return {"tools": []}

    async def one(cursor):
        return {"tools": [{"name": "a"}]}

    async def interrupted(cursor):
        if cursor is None:
            return await page(cursor)
        raise TimeoutError

    with pytest.raises(ValueError, match="limit"):
        asyncio.run(collect_tools(page, max_pages=1))
    with pytest.raises(ValueError, match="No tools"):
        asyncio.run(collect_tools(empty))
    with pytest.raises(TimeoutError):
        asyncio.run(collect_tools(interrupted))
    assert asyncio.run(collect_tools(one)) == {"result": {"tools": [{"name": "a"}]}}
