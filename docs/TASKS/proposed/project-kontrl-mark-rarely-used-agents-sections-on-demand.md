---
id: project-kontrl-mark-rarely-used-agents-sections-on-demand
project: kontrl
source: measurement
severity: moderate
generated_by: rig room p1-repoctx (rig-room-2026-10-13-the-repo-context-block-is-a-fifth-of-every-prompt)
---

# kontrl: two AGENTS.md sections move behind a pointer

Owner action, in the kontrl repo. Saves about 1290 characters (about 360 tokens) from every call of every kontrl room.

How it works (rig side, committed on branch p1-repoctx): a heading that ends in `<!-- on-demand: <file> | <trigger> -->` is sent to rooms as the heading plus the line `(more: <file> - read when <trigger>)`. The section body must be moved, unchanged, to `<file>` (relative to the project root). The rig only elides a section when that file exists, so the two edits can land in either order. Sections that mention never/secrets/credentials stay inline whatever the marking says. Rooms act on none of these sections in the measured 70 rooms (7 days): 0 agent actions that quote or run what they name, except where noted.

Measured in the 10 kontrl rooms: queue-worker commands (`queue:restart`, restart queue) 0 rooms; throttle / rate_limits 0 rooms.

1. Create `docs/agents/queue-worker.md` with the body of `## Робітник черги не бачить правок сам` (464 chars), and `docs/agents/rate-limits.md` with the body of `## Межі частоти: політика` (1097 chars), both moved verbatim.
2. In `AGENTS.md` change the two headings to:

```
## Робітник черги не бачить правок сам <!-- on-demand: docs/agents/queue-worker.md | read when you change anything FoundationServiceProvider registers (translations, channels, bindings) -->
## Межі частоти: політика <!-- on-demand: docs/agents/rate-limits.md | read when you add or change a route throttle -->
```

and delete their bodies from AGENTS.md. Stays inline: environment facts, "what makes it actually visible" (5 of 10 rooms act on it), and the never-reset-the-database rule.
