# Check skill descriptions in Microsoft Agent Framework

Microsoft Agent Framework .NET 1.29.0 can drop the continuation of a valid YAML skill description. Check both the source with LintLang and the text `AgentSkillsProvider` advertises before model selection. [Microsoft issue #9392](https://github.com/microsoft/agent-framework/issues/9392)

## First check

From `examples/dotnet-skill-loading`, use the .NET 10 SDK and `uv`. The first scan and build may fetch the pinned packages.

```sh
skill=./skills/meeting-notes
expected='Produce decisions and assigned follow-ups from meeting transcripts. Use when the user asks for meeting notes.'
probe_bin="$(mktemp -d)"
uvx --from lintlang==0.10.0 lintlang scan "$skill/SKILL.md" --fail-on fail
dotnet build check-description.cs --output "$probe_bin"
dotnet "$probe_bin/check-description.dll" "$skill" "$expected"
```

LintLang reports `PASS` on the sample, and the provider prints the full description and exits 0. For your own skill, set `skill` to its directory and `expected` to the complete description you intend the model to see.

## Check an edit offline

Change only the sample's description to a plain continuation.

```yaml
description: Produce decisions and assigned follow-ups from meeting transcripts.
  Use when the user asks for meeting notes.
```

In the same shell, reuse the warmed uv cache and the compiled probe. The probe reads the edited file on each run.

```sh
uvx --offline --from lintlang==0.10.0 lintlang scan "$skill/SKILL.md" --fail-on fail
dotnet "$probe_bin/check-description.dll" "$skill" "$expected"
```

The static check still passes. The provider prints only the first line and exits 1. Restore the original single-line description or use an explicit folded block, then rerun both checks. Both repairs retain the routing sentence.

```yaml
description: >-
  Produce decisions and assigned follow-ups from meeting transcripts.
  Use when the user asks for meeting notes.
```

The probe invokes the provider directly with a client that throws on any model call.
