# /// script
# requires-python = ">=3.13,<3.14"
# dependencies = ["mcp==2.3.0", "jsonschema==4.26.0", "pydantic==2.14.4", "lintlang==0.10.0"]
# ///
"""Compare three descriptions of the same in-memory stockroom."""

import argparse
import asyncio
import json
import subprocess
import sys
from importlib.metadata import version
from typing import Annotated

from jsonschema import Draft202012Validator
from mcp import Client
from mcp.server import MCPServer
from mcp.types import DiscoverResult
from pydantic import Field

PROTOCOL = "2026-07-28"
Sku = Annotated[str, Field(description="Stock keeping unit printed on the item label.")]
# SKU -> (shelf count, reservations)
STOCK = {"MUG-4": (12, 5), "PIN-2": (3, 0)}
SHELF = "Count physical units on the shelf, including reservations."
FREE = "Return units free for new orders after subtracting reservations."
CATALOGS = {
    "vague": {"on_hand": "Get stock for this SKU.", "available": "Fetch stock for this SKU."},
    "reversed": {"on_hand": FREE, "available": SHELF},
    "repaired": {"on_hand": SHELF, "available": FREE},
}


def stockroom(descriptions):
    server = MCPServer("stockroom")

    @server.tool(description=descriptions["on_hand"])
    def on_hand(sku: Sku) -> int:
        return STOCK[sku][0]

    @server.tool(description=descriptions["available"])
    def available(sku: Sku) -> int:
        total, reserved = STOCK[sku]
        return total - reserved

    return server


async def exercise(descriptions):
    async with Client(stockroom(descriptions), mode=PROTOCOL) as client:
        discovery = DiscoverResult.model_validate(await client.session.send_discover(PROTOCOL))
        client.session.adopt(discovery)
        listed = await client.list_tools()
        catalog = listed.model_dump(mode="json", by_alias=True, exclude_none=True)
        assert len(listed.tools) == 2 and not listed.next_cursor
        assert {t.name: t.description for t in listed.tools} == descriptions
        results = {}
        for tool in listed.tools:
            schema = tool.input_schema
            Draft202012Validator.check_schema(schema)
            validator = Draft202012Validator(schema)
            assert not validator.is_valid({})
            assert (await client.call_tool(tool.name, {})).is_error
            results[tool.name] = {}
            for sku in STOCK:
                args = {"sku": sku}
                validator.validate(args)
                response = await client.call_tool(tool.name, args)
                assert not response.is_error
                results[tool.name][sku] = response.structured_content["result"]

    assert results == {"on_hand": {"MUG-4": 12, "PIN-2": 3}, "available": {"MUG-4": 7, "PIN-2": 3}}, results
    return catalog, results


def check_promises(catalog, results):
    # Hand-labelled expectations for two exact sentences. Never infer meaning from free text.
    promised = {SHELF: 12, FREE: 7}
    matches = []
    for tool in catalog["tools"]:
        claim = tool["description"]
        if claim not in promised:
            return "unscored"
        matches.append(results[tool["name"]]["MUG-4"] == promised[claim])
    return f"{sum(matches)}/{len(matches)}"


def scan(catalog, strict):
    command = [
        sys.executable,
        "-I",
        "-m",
        "lintlang",
        "scan",
        "-",
        "--stdin-filename",
        "stock.json",
        "--format",
        "json",
    ]
    if strict:
        command.extend(["--fail-on", "review"])
    run = subprocess.run(command, text=True, input=json.dumps(catalog), stdout=subprocess.PIPE)
    (report,) = json.loads(run.stdout)
    assert report["inspected"]["tools_with_schema"] == report["inspected"]["tools_described"] == 2
    return report["verdict"], [f["code"] for f in report["structural_findings"]], run.returncode


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", choices=CATALOGS, help="Print just this tools/list result as JSON")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run without -O to enable the checks.")
    if args.catalog:
        catalog, _ = await exercise(CATALOGS[args.catalog])
        print(json.dumps(catalog, indent=2))
        return

    print(f"MCP {version('mcp')} | LintLang {version('lintlang')}")
    baseline = None
    for case, descriptions in CATALOGS.items():
        catalog, results = await exercise(descriptions)
        other_fields = {t["name"]: {k: v for k, v in t.items() if k != "description"} for t in catalog["tools"]}
        if baseline is None:
            baseline = other_fields
        assert other_fields == baseline
        verdict, codes, default = scan(catalog, strict=False)
        strict_verdict, strict_codes, strict = scan(catalog, strict=True)
        assert (strict_verdict, strict_codes) == (verdict, codes)
        promises = check_promises(catalog, results)
        print(
            f"{case:9}  schema OK  named OK  {verdict} {' '.join(codes):4}  "
            f"exits {default}/{strict}  promises {promises}"
        )
        expected = {
            "vague": ("REVIEW", ["H1.6"], 0, 1, "unscored"),
            "reversed": ("PASS", [], 0, 0, "0/2"),
            "repaired": ("PASS", [], 0, 0, "2/2"),
        }
        assert (verdict, codes, default, strict, promises) == expected[case]


if __name__ == "__main__":
    asyncio.run(main())
