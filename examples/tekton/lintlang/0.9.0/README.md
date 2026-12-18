# LintLang 0.9.0 for Tekton

Check one agent instruction file in CI. The Task runs the offline LintLang scanner with a hash-locked installation in a non-root step. It supports a Tekton `v1` cluster on Linux amd64 or arm64 and was exercised with Tekton Pipelines 1.19.0 on arm64.

## Try the packaged Task

Save the manifest for this package version as `lintlang.yaml`. Set your `kubectl` context to a Tekton namespace where you can run the demo, then apply the package and create the sample TaskRuns.

```sh
kubectl apply -f lintlang.yaml
kubectl create -f https://raw.githubusercontent.com/hermes-labs-ai/lintlang/19c2ece0680c0d52cc3a440bea036964aff6518a/examples/tekton/demo.yaml
```

The demo creates a ConfigMap and three TaskRuns, one for each receipt state below. It sets `automountServiceAccountToken: false` and `fsGroup: 65532` in each Pod template. Set `run_name` to a TaskRun name printed by `kubectl create` to inspect its step log.

```sh
kubectl logs -l "tekton.dev/taskRun=$run_name" -c step-lintlang
```

## Use the Task in a pipeline

Bind your checkout as the `source` workspace and set `file` to the relative path of the file to inspect. The default is `AGENTS.md`. The scanner examines only that regular file. Missing paths, directories, paths that resolve outside the workspace, and inputs the scanner could not inspect all produce `ERROR`. Keep the demo's Pod template settings for your own runs.

The runner image is digest-pinned. Package installation uses PyPI unless you bind the optional read-only `wheels` workspace with the LintLang 0.9.0 and PyYAML 6.0.3 wheels for the runner architecture.

| Receipt | Exit code | Meaning |
| --- | --- | --- |
| `PASS` | `0` | No finding meets the review threshold. |
| `HOLD` | `1` | LintLang classified the input as `REVIEW` or `FAIL`. |
| `ERROR` | `2` | The Task could not complete inspection. |

The Task writes the same JSON receipt to the step log and the `receipt` Task result. Use the step log for failed TaskRuns when the cluster omits their results. The receipt contains the version and outcome, with a finding count or an error category. Use a non-sensitive filename because the parameter is visible in TaskRun metadata.
