# Check agent instructions in Jenkins

Use a Pipeline from SCM or a Multibranch Pipeline and install
[Warnings Next Generation](https://plugins.jenkins.io/warnings-ng/) on the
controller. The build agent needs a POSIX shell,
[uv](https://docs.astral.sh/uv/getting-started/installation/), and Python 3.10+.
The example was tested with Jenkins LTS 2.580.3 and Warnings NG
`13.10513.v07e1b_1608694`.

Copy the [Jenkinsfile](Jenkinsfile) to the root of a repository containing
agent files such as `AGENTS.md` or `SKILL.md`, then run the pipeline. For an
existing Scripted Pipeline, copy the stage after checkout. The first build may
download the pinned LintLang 1.0.1 package and its dependencies.

Open **LintLang** on the build page to see the Warnings Next Generation report
or download `lintlang.sarif` from the build artifacts. The stage blocks on
`REVIEW`, `FAIL`, or a scan error. It publishes available findings before
failing the build. Edit the reported file and rerun the pipeline. To gate only
on high and critical findings, change `--fail-on review` to `--fail-on fail`.

LintLang 1.0 also discovers `AGENTS.override.md`, and more tool schema and retry
problems can be reported. A project that passed with 0.10.0 can fail here.
If you already run this stage with 0.10.0, compare both reports before you change
the pin.

An empty issue list can accompany a failed scan. Check the build console and
the SARIF invocation when the report is available. The stage clears its
previous workspace report, so an installation or startup failure cannot
publish findings from an earlier build.
