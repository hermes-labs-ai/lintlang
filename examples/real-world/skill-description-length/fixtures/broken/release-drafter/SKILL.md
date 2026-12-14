---
name: release-drafter
description: >-
  Draft release notes from reviewed changes. Use when the user asks for release
  notes or a changelog. Put an overview before the list of changes. Use the
  exact tag from the release request as the title of the draft. Open each linked
  pull request and use its title as a starting point. Read the pull request
  description before summarizing any changes, since a title alone can omit
  important limits. Use short headings for changes that affect most users. Group
  fixes according to the behavior they restore, and group new features
  according to what a user can do with them. Call out breaking changes clearly
  and add one migration step for each change when the release gives a verified
  migration path. If documentation was updated, include the link that explains
  the new behavior. If a patch fixes a regression, give the first affected
  version when the release records it. Use the project's established names
  for related commands and settings. When contributors give incompatible
  details about a change, defer that entry until the maintainer confirms the
  intended behavior. End with an overview of verified upgrade requirements
  and provide source links for technical details that a reviewer can check.
---

# Release drafter

Draft release notes for the requested tag. Group reviewed changes by user
impact, cite their pull requests, and leave uncertain items for the maintainer.
