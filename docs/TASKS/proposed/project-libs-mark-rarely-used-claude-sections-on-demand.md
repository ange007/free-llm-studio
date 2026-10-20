---
id: project-libs-mark-rarely-used-claude-sections-on-demand
project: libs/@foundation, libs/php-foundation
source: measurement
severity: low
generated_by: rig room p1-repoctx (rig-room-2026-10-13-the-repo-context-block-is-a-fifth-of-every-prompt)
---

# libs: CLAUDE.md sections of the two shared packages behind a pointer

Owner action in each package. @foundation saves about 1510 characters (about 420 tokens) per call, php-foundation about 200 (about 55 tokens). Their AGENTS.md files (2.4k, rules on dependencies and proof) stay whole.

How it works (rig side, committed on branch p1-repoctx): a heading that ends in `<!-- on-demand: <file> | <trigger> -->` is sent to rooms as the heading plus the line `(more: <file> - read when <trigger>)`. The section body must be moved, unchanged, to `<file>` (relative to the project root). The rig only elides a section when that file exists, so the two edits can land in either order. Sections that mention never/secrets/credentials stay inline whatever the marking says. Rooms act on none of these sections in the measured 70 rooms (7 days): 0 agent actions that quote or run what they name, except where noted.

1. @foundation/CLAUDE.md: move to docs/agents/ the bodies of `## Conventions inside the widget set` (747; trigger: you edit app-widgets, universal-table or an editor), `## Known traps` (622; trigger: you touch a drawer, nav ACL or a sidebar) and `## Open / not finished` (515; trigger: you are asked about theme decoupling or CI), and mark the headings as `<!-- on-demand: docs/agents/<topic>.md | read when <trigger> -->`. "The rules that matter here" stays inline.
2. php-foundation/CLAUDE.md: `## Open / not finished` (306; trigger: you are asked about CI or test coverage) the same way. Its eight rules stay inline.
