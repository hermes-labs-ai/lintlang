"""Check what happens when a client fills omitted MCP arguments from defaults."""

import argparse
import json
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from referencing import Registry
from referencing.exceptions import Unresolvable


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def exact_number(text):
    # Bound the work before expanding an exponent. JSON Schema compares
    # mathematical values, including exact multiples and integral decimals.
    if len(text) > 1024:
        raise ValueError("Numeric literal too long")
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise ValueError("Unsupported number") from None
    if not value.is_finite() or abs(value.as_tuple().exponent) > 2048:
        raise ValueError("Expected a finite number within the supported range")
    ratio = Fraction(value)
    return ratio.numerator if ratio.denominator == 1 else ratio


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique,
                      parse_constant=exact_number, parse_float=exact_number, parse_int=exact_number)


def check(catalog, name, arguments):
    result = catalog.get("result", catalog) if isinstance(catalog, dict) else None
    tools = result.get("tools") if isinstance(result, dict) else None
    if not isinstance(tools, list) or "nextCursor" in result:
        raise ValueError("Supply one complete tools/list result")
    matches = [tool for tool in tools if isinstance(tool, dict) and tool.get("name") == name]
    if len(matches) != 1:
        raise ValueError("Expected exactly one tool with that name")
    schema = matches[0].get("inputSchema")
    if not isinstance(schema, dict) or schema.get("type") != "object":
        raise ValueError("Expected an object inputSchema")
    if schema.get("$schema", Draft202012Validator.META_SCHEMA["$id"]) != Draft202012Validator.META_SCHEMA["$id"]:
        raise ValueError("Expected JSON Schema Draft 2020-12")
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, registry=Registry())
    if not isinstance(arguments, dict) or not validator.is_valid(arguments):
        raise ValueError("Start with a valid argument object before filling defaults")
    defaults = {
        key: prop["default"] for key, prop in schema.get("properties", {}).items()
        if key not in arguments and isinstance(prop, dict) and "default" in prop
    }
    if not defaults:
        raise ValueError("No omitted top-level properties with a direct default")

    # Check each change against the whole object, including cross-field constraints.
    rows = [("Original arguments", True)]
    for key, value in defaults.items():
        rows.append((f"Fill {json.dumps(key)}", validator.is_valid({**arguments, key: value})))
    rows.append(("Fill all omitted defaults", validator.is_valid({**arguments, **defaults})))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("tool")
    parser.add_argument("--arguments", type=Path, help="JSON object before copying defaults (default {})")
    args = parser.parse_args()
    try:
        rows = check(load(args.catalog), args.tool, load(args.arguments) if args.arguments else {})
    except (OSError, UnicodeError, json.JSONDecodeError):
        parser.error("Could not read a UTF-8 JSON file")
    except (SchemaError, Unresolvable, RecursionError):
        parser.error("Check the schema and its references. External resources are unavailable.")
    except ValueError as exc:
        parser.error(str(exc))
    for label, ok in rows:
        print(label, "valid" if ok else "invalid")
    return 0 if all(ok for _, ok in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
