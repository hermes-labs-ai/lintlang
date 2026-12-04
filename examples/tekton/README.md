# Gate an instruction file in Tekton

A Tekton v1 Task runs LintLang 0.9.0 against one file in a read-only source workspace. It uses a digest-pinned Python 3.12 image for Linux amd64 and arm64. The scanner runs locally without a model or provider credentials.

## Run the example

Use an existing Tekton namespace whose policy allows these sample workloads. The default setup pulls the runner image and downloads two hash-locked wheels from PyPI. Bind a read-only `wheels` workspace containing the two pinned wheels for the runner architecture to make package installation offline. Image availability is a separate cluster prerequisite.

```sh
kubectl apply -f task.yaml
kubectl create -f demo.yaml
```

The demo creates one ConfigMap and three TaskRuns against its fictional instructions. Its Pod template disables API service-account token mounting and sets the filesystem group for the non-root step. Use the generated TaskRun names printed by `kubectl`. Check each TaskRun's conditions and read the step log once the pod has started.

```sh
kubectl get taskrun "$run_name" -o yaml
kubectl logs -l "tekton.dev/taskRun=$run_name" -c step-lintlang
```

| Input | Receipt state | Step exit | Meaning |
| --- | --- | --- | --- |
| `clean.md` | `PASS` | 0 | No finding meets the review threshold. |
| `hold.md` | `HOLD` | 1 | LintLang reported REVIEW or FAIL. |
| `missing.md` | `ERROR` | 2 | The task could not inspect the requested input. |

The step emits one JSON receipt to its log and writes the same JSON to the declared `receipt` result. On failed runs, use the log if your Tekton configuration does not surface the result. The JSON includes the scanner version, state, and either the verdict and total finding count or a fixed error category. Raw tool logs, paths, source text, and finding excerpts stay out of those outputs. The runner launches Python in isolated mode and installs and scans from a private temporary directory. The TaskRun parameter itself is normal Tekton metadata, so pass a non-sensitive relative filename.

## Replay the embedded step

Install Python 3.12 and PyYAML 6.0.3 in a disposable environment. Download the published wheels for your host before running the replay.

```sh
python -m pip download --only-binary=:all: --dest wheelhouse lintlang==0.9.0 PyYAML==6.0.3
python replay.py wheelhouse
```

The replay executes the Task's Python step and its hash-locked install from the wheelhouse. It checks PASS, HOLD, missing and malformed input, escaping symlinks, workspace module shadowing, and a synthetic private-looking filename and value. This tests the step in a local process. Kubernetes scheduling and TaskRun result collection require a Tekton cluster.
