---
id: rig-panel-2026-10-04-settings-s03-one-limit-for-rooms-at-once
project: free-llm
source: measurement
severity: important
status: proposed
depends_on: [rig-panel-2026-10-04-settings-s01-one-registry-and-one-store]
evidence:
  - "rig-autodispatch:194 AUTODISPATCH_MAX_ACTIVE defaults to 2, with no Environment= in the live unit, so it is 2."
  - "rigcore/common/config.py:133 MAX_ACTIVE_TASKS defaults to 2; oh-telegram/compose.yaml:54 sets 4; `docker exec
    oh-telegram printenv MAX_ACTIVE_TASKS` printed 4 on 2026-10-04. It is read by rigcore/dispatch.py:410."
  - "review-server THROUGHPUT_MAX_ACTIVE = 2 is a hand copy of the first."
---

# One limit for how many rooms run at once

## What to do

1. Add the registry key `rooms.max_running`: an int, default 2, range 1 to 4. It reloads on the next tick
   and asks for confirmation above 2.
2. Make rig-autodispatch and `rigcore/dispatch.py` read that key.
3. Delete:
   - `AUTODISPATCH_MAX_ACTIVE`;
   - `MAX_ACTIVE_TASKS` (the config.py constant and the compose line);
   - `THROUGHPUT_MAX_ACTIVE` (the throughput code reads the registry instead).
4. Add a stepper on /settings in the group "Робота".

## Acceptance

- `grep -rn "MAX_ACTIVE_TASKS\|AUTODISPATCH_MAX_ACTIVE\|THROUGHPUT_MAX_ACTIVE" devtools-stacks` finds
  nothing.
- With the value set to 1 and one room running:
  - autodispatch skips with the capacity reason;
  - a Telegram `/task` is refused with "межа 1".
- Raising it to 2 lets the next tick dispatch. Running rooms are never stopped by lowering it.

## Closed 2026-10-11

Done by d45591cd (archive: «settings: one registry, one store, autodispatch mode and…») (S03): rooms.max_running (1-4, default 2) is the one limit read by rig-autodispatch, rigcore.dispatch ('межа N' for a Telegram /task) and the dashboard; lowering it never stops a running room. Verified at HEAD: no match for MAX_ACTIVE_TASKS, AUTODISPATCH_MAX_ACTIVE or THROUGHPUT_MAX_ACTIVE under devtools-stacks.
