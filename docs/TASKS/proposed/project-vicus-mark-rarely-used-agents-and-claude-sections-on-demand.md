---
id: project-vicus-mark-rarely-used-agents-and-claude-sections-on-demand
project: vicus
source: measurement
severity: moderate
generated_by: rig room p1-repoctx (rig-room-2026-10-13-the-repo-context-block-is-a-fifth-of-every-prompt)
---

# vicus: six AGENTS.md and two CLAUDE.md sections move behind a pointer

Owner action, in the vicus repo. Saves about 6280 characters (about 1740 tokens) from every call of every vicus room (AGENTS.md 8769 -> 4062, CLAUDE.md 4622 -> 3052).

How it works (rig side, committed on branch p1-repoctx): a heading that ends in `<!-- on-demand: <file> | <trigger> -->` is sent to rooms as the heading plus the line `(more: <file> - read when <trigger>)`. The section body must be moved, unchanged, to `<file>` (relative to the project root). The rig only elides a section when that file exists, so the two edits can land in either order. Sections that mention never/secrets/credentials stay inline whatever the marking says. Rooms act on none of these sections in the measured 70 rooms (7 days): 0 agent actions that quote or run what they name, except where noted.

Measured in the 4 vicus rooms plus rooms of other projects that read vicus files: task-spec rules (approved_at, revoke-approval, TaskStep*) 0 agent actions; git copies (/srv/git, local-before-rig) 0; restart web / 502 0; queue worker 0; rate limits 0; php-foundation wiring 1 room.

Move each body verbatim to the file named, then change the heading:

| file | heading in AGENTS.md (CLAUDE.md for the last two) | trigger | body chars |
|---|---|---|---|
| docs/agents/foundation-wiring.md | How `libs/php-foundation` is wired in | you cannot find where the package registers a provider | 529 |
| docs/agents/task-spec-editing.md | Коли ТЗ можна редагувати, і коли починається робота | you touch TaskStep approval, revoke-approval or start() | 1450 |
| docs/agents/git-copies.md | Яка копія веде і звідки береться історія git | git history, the rig remote or MEGA sync is the problem | 1408 |
| docs/agents/restart-web.md | Після перестворення контейнера `app` перезапустіть `web` | a request through web answers 502 | 670 |
| docs/agents/queue-worker.md | Робітник черги не бачить правок сам | you change anything FoundationServiceProvider registers | 464 |
| docs/agents/rate-limits.md | Межі частоти: політика | you add or change a route throttle | 1097 |
| docs/agents/product.md | 1. What the product is (CLAUDE.md) | the task is about what the product is | 788 |
| docs/agents/domain-model.md | 4. Domain model (CLAUDE.md) | you touch the Task, Work, WorkData or Message models | 1048 |

Heading form: `## <heading> <!-- on-demand: <file> | read when <trigger> -->`. Stays inline: environment facts, "what makes it actually visible", the never-reset-the-database rule, the CLAUDE.md layout, stack and index.
