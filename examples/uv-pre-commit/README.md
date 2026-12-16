# Would a LintLang upgrade change what can be committed?

An order lookup accepts `order_id`. Its schema requires `orderId` and forbids
extra properties. No object can satisfy both rules. Try this synthetic example
with two published releases before changing your project's lockfile.

| Tool definition | 0.2.2 | 0.10.0 |
| --- | --- | --- |
| Requires `orderId`, declares `order_id` | Hook passes | Hook blocks with a HIGH finding at `parameters.required` |
| Both names are `order_id` | Hook passes | Hook passes |

## Replay in a disposable repository

Use a POSIX shell with Git, uv, Python 3.12 and pre-commit on PATH. Start
outside any active virtual environment. The first sync can download packages.
The scans run locally. No commit, installed Git hook or model key is needed.

```sh
work=$(mktemp -d) && cd "$work" || exit 1
git init -q
uv init --bare --python 3.12
cat > .pre-commit-config.yaml <<'YAML'
repos:
  - repo: local
    hooks:
      - id: lintlang
        name: Check tool contracts
        entry: uv run --locked lintlang scan --fail-on fail
        language: system
        files: '^tool[.]json$'
YAML
cat > tool.json <<'JSON'
{
  "name": "lookup",
  "description": "Look up the order by order_id.",
  "parameters": {
    "type": "object",
    "additionalProperties": false,
    "properties": {
      "order_id": {"type": "string", "description": "Order number from the receipt."}
    },
    "required": ["orderId"]
  }
}
JSON
git add .pre-commit-config.yaml tool.json
uv add 'lintlang==0.2.2'
pre-commit run lintlang --files tool.json --verbose
```

The first run passes. The 0.2.2 package still prints `v0.2.1` in its scan
banner. Check the `lintlang` entry in `uv.lock` for the resolved version.

Change the project dependency and run the same hook.
Expect exit code 1 and a message that `orderId` is missing from `properties`.

```sh
uv add 'lintlang==0.10.0'
pre-commit run lintlang --files tool.json --verbose
```

Keep the published parameter name and fix the requirement. The next run passes.

```sh
sed 's/"orderId"/"order_id"/' tool.json > repaired.json
mv repaired.json tool.json
git add tool.json
pre-commit run lintlang --files tool.json --verbose
```

## Bring the check to a project

A local hook runs the version selected by the project's `uv.lock`. The
`--locked` flag stops uv from silently updating an out-of-date lockfile.
The separate [remote hook](../../docs/integrations.md#pre-commit) selects its
version with `rev`. Check which one you use before changing either pin.

In a branch, adapt `files` to your tool paths and compare the same files before
and after the dependency change. Review the lockfile diff and any new findings.
If you defer the upgrade, restore the prior project metadata and lockfile together.
This example checks one naming mismatch. Keep validating real calls against
the tool's schema.

## 中文说明

工具只接受 `order_id`，却要求调用方提供 `orderId`，同时禁止额外字段。因此，没有任何参数对象能通过这份 schema 的校验。

请在临时目录中按顺序运行上面的三组命令。第一组会通过，第二组升级后会阻止提交并指出缺失的字段。第三组把必填字段改为 `order_id`，检查就能通过。整个过程无需提交代码或安装 Git 钩子。

本地钩子使用项目的 `uv.lock`，远程钩子使用 `rev`。在自己的项目中，请先确认使用哪种方式，再调整文件匹配规则，并在单独的分支上对比升级前后的结果。
