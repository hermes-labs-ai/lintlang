# Check agent instructions with Forgejo Actions

Use this workflow in a repository with Forgejo Actions enabled. It checks
`AGENTS.md` on pushes and pull requests and fails on high or critical findings.
The workflow pins LintLang 0.10.0 from PyPI. Its checkout step uses an absolute
action URL so it resolves to the same source on different Forgejo instances.
[Forgejo Actions setup](https://forgejo.org/docs/latest/user/actions/quick-start/)

1. Copy [lintlang.yml](lintlang.yml) to `.forgejo/workflows/lintlang.yml` in
   your repository. If you already check out the project in a job, copy the
   scan step into that job after checkout.
2. Replace the `docker` runner label with the label for your isolated Linux or
   macOS runner.
   The job needs Git, Node.js 24 for checkout, Bash, and Python 3.10 or newer
   with `venv`. The install step needs access to a Python package index.
3. Name the instruction file your project uses in the final command and
   commit the workflow. Open the Actions job to see the finding and file
   location. Push a repair to run the same check again.

To try the gate in a small repository, put `Retry until success.` in
`AGENTS.md`. Expect an H2 finding and a failed job. Replace it with
`Retry at most three times. If all attempts fail, return an error.` and push
the edit. The job passes after the repair.

For advisory review, remove `--fail-on fail`. Findings still appear in the job
log. A missing file or another input error still fails the scan.

Checkout uses its token for checkout only. The scan step clears the automatic
Forgejo token and its aliases before installing or running LintLang.
[Forgejo automatic token](https://forgejo.org/docs/latest/user/actions/basic-concepts/#automatic-token)

Validate the workflow with Forgejo Runner before committing.

```sh
forgejo-runner validate --workflow --path .forgejo/workflows/lintlang.yml
```
