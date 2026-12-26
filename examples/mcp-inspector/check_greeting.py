"""Try three argument objects against the local greeting example."""

import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", nargs="?", type=Path, default=Path(__file__).with_name("nullable.json"))
    catalog = json.loads(parser.parse_args().catalog.read_text(encoding="utf-8"))
    tool, = catalog["result"]["tools"]
    schema = tool["inputSchema"]
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, registry=Registry())
    for arguments in ({}, {"first_name": None}, {"first_name": "Sam"}):
        verdict = "valid" if validator.is_valid(arguments) else "invalid"
        print(json.dumps(arguments), verdict)


if __name__ == "__main__":
    main()
