# Show LintLang findings as notes in Microsoft APM

A tool can have an empty description even when APM's native audit passes.
Use APM's [experimental SARIF import](https://microsoft.github.io/apm/integrations/external-scanners/)
to put authoring feedback in the same report. Keep your existing native audit
as a separate required step. The optional import below runs only after a
successful LintLang inspection of a named tool list.

## Try one file

Use an activated Python 3.10+ virtual environment and
[APM 0.42.0](https://github.com/microsoft/apm/releases/tag/v0.42.0).
From this directory, install the pinned scanner and opt in to APM's experimental
feature. The second command persists the setting in your APM configuration.
Skip it if the feature is already enabled.

```sh
python -m pip install 'lintlang==0.10.0'
apm experimental enable external-scanners
```

Run the native check first.

```sh
apm audit --file tool.yaml --format json
```

Then run this optional step in a POSIX shell. The temporary report belongs
to this invocation alone. Keep the input unchanged throughout both scans.

```sh
(
  report=$(mktemp) || exit 1
  trap 'rm -f "$report"' EXIT
  python -I advisory.py tool.yaml > "$report" &&
    apm audit --file tool.yaml --external sarif --external-sarif "$report" --format json
)
```

On [tool.yaml](tool.yaml), the native audit returns no findings. The combined
report exits 0 and adds two informational findings.

| Line | APM category | Original SARIF level | What to change |
| ---: | --- | --- | --- |
| 2 | `sarif/H1.1` | error | Explain when to call `lookup`. |
| 7 | `sarif/H3` | warning | Explain what `city` means. |

Replace the empty description with `Look up the current temperature in a city.`
Add `description: City name for the weather query.` under `city`, aligned
with `type: string`. Repeat the two steps. Both reports should have zero
findings.

## What the result means

[advisory.py](advisory.py) runs the installed LintLang module in isolated
Python mode twice, with a 30-second timeout per CLI call. Use a regular file
up to 1 MiB in the current directory. Use a simple name like `tool.yaml`,
`tool.yml` or `tool.json`. Change the filename in both commands if needed.

Use a file containing only a top-level `tools` list. Each entry must have
a distinct name. It may also have a string description and a parameters object.
Use unique string keys and plain data without YAML anchors, aliases, explicit
tags or merge keys.
For a mixed manifest, make a separate example file. Line numbers refer
to that file.

The first scan checks the JSON inspection count against the number of entries.
The pinned parser matches each tool by list position and name. An unrelated
tool can give the right count, and a literal key like `tools[0]` can look like
a list position. The example excludes other root keys and tool wrappers.
These checks cannot prove that every nested field was understood.

The second scan produces SARIF. The script changes only the fresh LintLang
results to `note` and records the
original SARIF level in each message. Importing the raw report instead would
make APM treat `error` as critical and `warning` as a gating warning.
APM computes its own findings and exit status. An exit of 0 can still contain
writing suggestions.

A missing scanner, parse error, unrecognized input or reported inspection gap stops
the example before import. For details run
`python -I -m lintlang scan --format json -- tool.yaml` and inspect the
verdict and `not_inspected`. Keep the report private if it names internal
tools or parameters.

This example uses the released file import. It installs no APM plugin and
changes no install policy. It checks the written definition only. It cannot
predict which tool a model will choose.
