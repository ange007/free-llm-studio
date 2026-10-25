---
id: rig-host-2026-09-29-the-same-notify-wrapper-is-retyped-in-four-timers
project: free-llm-studio
source: measurement
severity: minor
evidence:
  - "def rig_notify(text, event, title, dry_run=False, markdown=True, urgent=False, extra=(), env=None) appears verbatim in devtools-stacks/host-scripts/model-watch-notify:75, sk-worktree-rooms:129, canvas-lane-follow:145, and (with one extra kind=\"\" parameter) room-outcome-audit:175. All four shell out to the rig-notify binary the same way."
  - "host-scripts already has a working precedent for shared, importable modules: rigconf.py, room_keys.py and infra_fault.py are each imported by other scripts in the same directory rather than copied."
acceptance: "The four call sites import one rig_notify() from a new devtools-stacks/host-scripts/rig_notify_client.py instead of each defining it; a diff of each script's notify output on a fixed input is byte-identical before and after; the four scripts' systemd units restart cleanly on the devtools host and one round of each timer's own notify path is observed to fire."
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 2
triage: "no `rig_notify_client.py` in host-scripts (2026-10-13)"
---

# The same notify wrapper is retyped in four timers

## Why
Four independent, systemd-timed scripts each carry their own copy of the same ~15-line function that
formats a notice and shells out to `rig-notify`. A change to the notify contract (a new field, a
markdown-escaping fix, a different retry policy) has to be made, and remembered, four times. One already
drifted: `room-outcome-audit`'s copy has an extra `kind=""` parameter the other three lack.

## What changes
Extract the shared body into `devtools-stacks/host-scripts/rig_notify_client.py`, following the same
import pattern `rigconf.py` already uses successfully across the directory. `room-outcome-audit`'s extra
`kind` parameter becomes an optional keyword argument on the shared function rather than being dropped.
Each of the four scripts is reduced to `from rig_notify_client import rig_notify` plus its own call sites.

## Out of scope
- `rig-stale-holds`'s separate `notify_if_due()` wrapper (a different shape: batches and rate-limits
  before calling `rig_notify`-equivalent logic) is not touched — it is a caller, not a duplicate of the
  definition itself.
- `review-server`'s `rig_notify_rooms()` is a differently-scoped helper (panel-specific) and stays where
  it is.

## Depends on
None. Independent, small, and behaviour-preserving — a good first step in the migration order set out in
`docs/research/2026-09-29-rig-maintainability-audit.md`.
