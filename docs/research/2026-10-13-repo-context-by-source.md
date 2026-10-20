# The repo context block by source, and which AGENTS.md sections rooms act on

Date: 2026-10-13. Read-only on CT 109 (`SystemPromptEvent`s of 70 rooms in `/root/.openhands-canvas/agent-canvas/conversations`).
Characters; tokens are about chars / 3.6. Scripts were run from /tmp on CT 109 and removed.

## dynamic_context per room (70 rooms)

| part | min | median | max | mean |
|---|---:|---:|---:|---:|
| whole `dynamic_context` | 4.3k | 19.6k | 67.1k | 29.4k |
| `<REPO_CONTEXT>` (project rules + skills) | 0 | 14.7k | 48.2k | 19.7k |
| `<MEMORY_CONTEXT>` | 2.2k | 2.3k | 2.3k | 2.3k |
| operator rules | 0 | 0.6k | 0.7k | 0.4k |
| `<CUSTOM_SECRETS>` block | 0 | 1.9k | 1.9k | 1.8k |
| (static system prompt, for scale) | 16.1k | 16.1k | 16.8k | 16.4k |

REPO_CONTEXT is made of: `00-defaults` 5.2k (27 older rooms), `01-workspace` (24-29k in rooms from before the skill was cut, 6.2k now),
and each project's `AGENTS.md` and `CLAUDE.md` (the SDK loads both as always-on skills).

Current rooms, per project (chars): workspace skill 6.2k everywhere, plus
kontrl AGENTS 5.4k + CLAUDE 2.6k; vicus 8.8k + 4.7k; libs/@foundation 2.4k + 5.1k; libs/php-foundation 2.4k + 4.0k; components/pie-js none.
So the project files are 2.4k-13.5k of the 8.6k-20.3k a current room carries; the rest is the workspace skill, memory, rules and secrets.

## Which sections rooms act on (agent-sourced events, 70 rooms)

A section counts as acted on when an agent action carries a string only that section names (`migrate:fresh`, `queue:restart`,
`throttle`, `revoke-approval`, `/srv/git`, `serverkit_compose_restart` ...). Rooms where the string appears only in observations
or the user message are not counted: those are echoes of the file itself and say nothing about use. Weak spots: probes are
substrings, and `npm_script` also matches the general `run_npm_script` tool, so "visible after change" is an upper bound.

| section | kontrl (10 rooms) | vicus (4) | php-foundation (6) | @foundation (7) | pie-js (13) | root, no project (30) |
|---|---:|---:|---:|---:|---:|---:|
| env facts (php, www-data, legacy-peer-deps) | 3 | 1 | 3 | 4 | 0 | 9 |
| visible after change (build / restart) | 5 | 0 | 4 | 5 | 5 | 24 |
| database never reset (migrate/seed tools) | 0 | 1 | 1 | 0 | 0 | 8 |
| queue worker restart | 0 | 0 | 3 | 0 | 0 | 0 |
| rate limits | 0 | 0 | 0 | 0 | 1 | 0 |
| php-foundation wiring | 0 | 1 | 1 | 0 | 0 | 1 |
| task-spec editing rules | 0 | 0 | 0 | 0 | 0 | 0 |
| git copies / MEGA | 0 | 0 | 1 | 1 | 0 | 1 |
| restart web after recreate | 0 | 0 | 0 | 0 | 0 | 0 |

The first three are the ones rooms use, and they stay inline. The rest are resent on every call and used in 0-3 rooms of a project in a week.
Saving if the rest move behind a pointer: kontrl AGENTS 1.3k chars, vicus AGENTS 4.7k + CLAUDE 1.6k, @foundation CLAUDE 1.5k,
php-foundation CLAUDE 0.2k (see the project task files in docs/TASKS/proposed/project-*).
That is about 10-35% of a project's rules, not half of `dynamic_context`; the acceptance of the task also needs the workspace
skill (6.2k, the largest single item) and memory/secrets reviewed, which are the rig's own text and not marked yet.
