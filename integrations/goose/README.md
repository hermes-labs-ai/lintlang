# Audit a tool catalog in Goose

This source-tree example runs LintLang through a read-only MCP extension in a Goose CLI recipe. The extension scans a bundled story lookup tool catalog selected when you launch the recipe. The agent cannot change which file is scanned or pass a command.

Use Goose 1.61.1, Python 3.10 or newer, and LintLang 0.9.0 installed in the Python environment you pass to the recipe. Run from this directory with an available Goose model provider.

```sh
python_bin="$(python3 -c 'import sys; print(sys.executable)')"
"$python_bin" -m lintlang --version
goose run --recipe recipe.yaml --params "python=$python_bin" --params sample=unclear --no-session --max-turns 3
goose run --recipe recipe.yaml --params "python=$python_bin" --params sample=clear --no-session --max-turns 3
```

The audit tool returns a JSON receipt with the fixture hash, scan exit code, coverage counts, verdict, and finding codes. Read that receipt if the model omits or rephrases any part of it. The LintLang scan itself runs locally. Goose uses the selected inference provider for its conversation, including the audit receipt.

- `unclear` has no tool description and returns `FAIL` with `H1.1` and LintLang exit code `1`.
- `clear` adds a description and returns `PASS` with no structural findings and LintLang exit code `0`.

These verdicts cover the selected static checks on one synthetic catalog. The recipe offers no contact, filesystem editing, or shell execution tool. [Goose recipe reference](https://goose-docs.ai/docs/guides/recipes/recipe-reference/)
