---
name: release-drafter
description: Draft release notes from reviewed changes. Use when the user asks for release notes or a changelog.
---

# Release drafter

Draft release notes for the requested tag. Group reviewed changes by user
impact, cite their pull requests, and leave uncertain items for the maintainer.

1. Use the requested tag as the title and put an overview before the change
   list. Read each linked pull request's title and description before drafting.
2. Use short headings for changes that affect most users. Group fixes by the
   behavior they restore and features by what users can do with them. Preserve
   the project's names for commands and settings.
3. Call out breaking changes and include a verified migration step where
   available. Link updated documentation and record a regression's first
   affected version when the release identifies it.
4. Defer entries with conflicting details until the maintainer confirms the
   behavior. Close with verified upgrade requirements and source links.
