---
id: rig-panel-2026-10-04-settings-s04-review-and-merge-knobs-leave-the-env
project: free-llm-studio
source: measurement
severity: moderate
status: proposed
depends_on: [rig-panel-2026-10-04-settings-s01-one-registry-and-one-store]
evidence:
  - "AUTO_FIX_ROUNDS_MAX (config.py:441, default 2, also set to 2 in the bridge .env) is read by gate/rounds.py:367
    and gate/hygiene.py:342. Owner asked about fix rounds on 2026-09-29 and 2026-09-30; four tasks cite it."
  - "AUTOMERGE_DELAY_MINUTES 30, AUTOMERGE_DAILY_CAP 3 (config.py:336-337), ARBITER_DAILY_CAP 5 (config.py:471),
    AUTODISPATCH_SCOUT on (rig-autodispatch:141): all env-only. The bridge reads .env only when the container is
    created, so each change needs an operator."
priority: P2
estimate_h: 4
triage: "keys absent from common/settings.py; AUTO_FIX_ROUNDS_MAX, AUTOMERGE_DELAY_MINUTES still in config.py:412,517 (2026-10-13)"
---

# Fix rounds, auto-merge pace, the arbiter cap and the scout move to the registry

## What to do

1. Add these registry keys:

   | Key | Default | Range | Takes effect |
   |---|---|---|---|
   | `review.fix_rounds` | 2 | 0 to 4 | read |
   | `merge.delay_min` | 30 | 0 to 240 | read |
   | `merge.per_day` | 3 | 0 to 10; 0 pauses auto-merge | read |
   | `money.arbiter_per_day` | 5 | 0 to 20 | read |
   | `dispatch.scout` | on | bool | next tick |

2. Replace every `_config.<NAME>` read with `settings.get(...)`.
3. Delete the five constants from `config.py` and `rig-autodispatch`, and the `AUTO_FIX_ROUNDS_MAX` line
   from the bridge `.env` (with a dated backup).
4. Add controls in the groups "Перевірка і злиття", "Гроші" and "Робота".

## Acceptance

- Set fix rounds to 0 on the page. The next room whose review says `changes` gets a "rounds exhausted"
  card immediately, with no container restart.
- Set `merge.per_day` to 0. No auto-merge happens, and the card says why.
- `grep -rn "AUTO_FIX_ROUNDS_MAX\|AUTOMERGE_DELAY_MINUTES\|AUTOMERGE_DAILY_CAP\|ARBITER_DAILY_CAP\|AUTODISPATCH_SCOUT"`
  over devtools-stacks finds nothing.
