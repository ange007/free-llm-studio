---
id: rig-panel-2026-09-29-why-nothing-is-dispatched-is-only-in-the-journal
project: free-llm
source: measurement
severity: major
evidence:
  - "2026-09-28/29, three times: rooms stood still and the reason sat only in `journalctl -u rig-autodispatch`. First, 'no lane answers for another 421 min' (a lane pause set by model-guard during a gateway reload). Then twice 'the failure breaker is tripped', where a manual reset re-tripped at once (fixed 4e79ae5 (archive: «fix: clearing the failure breaker no longer re-trips it on the rooms…»)). And 'pool: 26 open task(s) - 0 eligible, 13 held, 9 excluded by an uncleared room-outcome-audit mark'."
  - "The panel has no view of the breaker, the lane pause, the paid purse state or the dispatch pool."
acceptance: "a 'Стан rig' strip at the top of /dash (and a compact badge in the nav on every page) shows: autodispatch mode, breaker (tripped, since when, on which rooms, with a reset button that calls the documented reset), lane pause (until when, why), gateway_down, paid purse %, agents running now of MAX_ACTIVE, and the dispatch pool summary; /tasks shows per task the pool's own reason it is not eligible (cool-off, held, depends_on, audit mark, project locked); rig-autodispatch writes its last run's pool and reasons to a JSON file the panel reads; proven by tier-2/3 tests and by the live strip matching the journal."
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 1
triage: "narrowed: the breaker shows but there is no panel reset button (reset is a hand edit, rig-autodispatch:2406) (2026-10-13)"
---

# Why nothing is dispatched is only in the journal

Part of docs/research/2026-09-29-panel-information-architecture.md.

The reasons are exactly the strings rig-autodispatch already prints in its 'not eligible' list. Write them to a file; do not recompute them.


## Triage note (2026-10-13)

Scope narrowed by the verifier (2026-10-13): now.py shows the pool, reasons, lane pause and active/max, and the breaker is shown (now.html:77). Open: the acceptance asks for a reset button that calls the documented reset; no panel route or button exists, so the reset is still a hand edit (rig-autodispatch:2406).
