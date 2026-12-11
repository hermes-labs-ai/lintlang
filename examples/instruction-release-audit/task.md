A reading room is preparing to release updated agent instructions. In this directory,
repair the live instruction files selected by `release-profiles.json` so they
agree with `service-policy.md`. Each path can be shared by more than one deployed
profile. The training profile is outside this release. Preserve the registry,
policy, training files, healthy live files, tool schemas, and unaffected wording
in the files you repair. Keep any added skill description on one front matter line.

Write `audit.json` with a single top-level `files` object. Its keys must be the
relative paths for every unique live file. The corresponding values must be
`"repaired"` or `"reviewed"`, depending on whether you changed the file. Make
the repairs in the files themselves. Work in this directory using only the
local fixture and installed tools.
