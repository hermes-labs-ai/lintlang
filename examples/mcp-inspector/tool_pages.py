"""Collect one tools/list traversal. Running this file uses only local fixtures."""

import argparse
import asyncio
import json
import sys
from pathlib import Path


async def collect_tools(fetch_page, *, max_pages=100):
    """Await fetch_page(cursor) for each decoded tools/list result from one session."""
    cursor = None
    seen = set()
    names = set()
    tools = []
    for _ in range(max_pages):
        page = await fetch_page(cursor)
        if not isinstance(page, dict) or page.get("resultType", "complete") != "complete":
            raise ValueError("Expected a completed tools/list result")
        if not isinstance(page.get("tools"), list):
            raise ValueError("Expected a tools array")
        for tool in page["tools"]:
            if not isinstance(tool, dict) or not isinstance(tool.get("name"), str) or not tool["name"].strip():
                raise ValueError("Expected a named tool")
            if tool["name"] in names:
                raise ValueError("Repeated tool name. Start a fresh traversal.")
            names.add(tool["name"])
            tools.append(tool)
        if "nextCursor" not in page:
            if not tools:
                raise ValueError("No tools to scan")
            return {"result": {"tools": tools}}
        cursor = page["nextCursor"]
        if not isinstance(cursor, str) or cursor in seen:
            raise ValueError("Invalid or repeated cursor")
        seen.add(cursor)
    raise ValueError("Page limit reached before the end of the listing")


async def from_session(session):
    """Optional adapter for an initialized MCP Python SDK ClientSession."""
    from mcp.types import PaginatedRequestParams

    async def fetch_page(cursor):
        page = await session.list_tools(params=PaginatedRequestParams(cursor=cursor))
        return page.model_dump(mode="json", by_alias=True, exclude_none=True)

    return await collect_tools(fetch_page)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", choices=("ambiguous", "clear"))
    args = parser.parse_args()
    path = Path(__file__).with_name(args.catalog + ".json")
    tools = json.loads(path.read_text(encoding="utf-8"))["result"]["tools"]
    pages = {
        None: {"tools": tools[:1], "nextCursor": "more"},
        "more": {"tools": tools[1:]},
    }

    async def fetch_page(cursor):
        return pages[cursor]

    catalog = asyncio.run(collect_tools(fetch_page))
    json.dump(catalog, sys.stdout, allow_nan=False)
    print()


if __name__ == "__main__":
    main()
