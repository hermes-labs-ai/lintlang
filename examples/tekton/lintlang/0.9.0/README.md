# LintLang 0.9.0 for Tekton

Check one agent instruction file in CI. The Task runs the offline LintLang scanner with a hash-locked installation in a non-root step. It supports a Tekton `v1` cluster on Linux amd64 or arm64 and was exercised with Tekton Pipelines 1.19.0 on arm64.

Apply `lintlang.yaml` to the namespace running your pipeline. Bind your checkout as the `source` workspace and set the `file` parameter to the relative path of the file to inspect. The default is `AGENTS.md`. The scanner examines only that regular file. Missing paths, directories, paths that resolve outside the workspace, and inputs the scanner could not inspect all produce `ERROR`.

For a first run, use the [example setup](https://github.com/hermes-labs-ai/lintlang/tree/main/examples/tekton). Keep the example's `automountServiceAccountToken: false` and `fsGroup: 65532` Pod template settings when using a TaskRun. The runner image is digest-pinned. Package installation uses PyPI unless you bind the optional read-only `wheels` workspace with the LintLang 0.9.0 and PyYAML 6.0.3 wheels for the runner architecture.

| Receipt | Exit code | Meaning |
| --- | --- | --- |
| `PASS` | `0` | No finding meets the review threshold. |
| `HOLD` | `1` | LintLang classified the input as `REVIEW` or `FAIL`. |
| `ERROR` | `2` | The Task could not complete inspection. |

The Task writes the same JSON receipt to the step log and the `receipt` Task result. Use the step log for failed TaskRuns when the cluster omits their results. The receipt contains the version and outcome, with a finding count or an error category. Use a non-sensitive filename because the parameter is visible in TaskRun metadata.
