---
id: rig-ship-2026-10-24-the-panel-probe-fails-a-ship-while-the-panel-starts
project: free-llm
source: operator
severity: minor
priority: P3
estimate_h: 1
depends_on: []
evidence:
  - "2026-10-24 20:03, ship of 4fa5fd90: 'panel /api/now HTTP 000' -> VERIFY FAILED, record not moved; review-server had restarted at 20:03:08 and logged a BrokenPipeError at 20:03:24 (the probe hung up). 30 s later /api/now answered 200 in 1.0 s; the same ship run again recorded cleanly."
acceptance: "rig-ship's verify waits for the panel to come up after a restart it caused (bounded retries of /api/now within e.g. 60 s, the bound from data of measured start times) before it calls the ship failed; a panel that stays down still fails the verify. Test in tests/test_rig_ship.py."
generated_by: operator
proposed_on: 2026-10-24
---

# The panel probe fails a ship while the panel is still starting

rig-ship probes `/api/now` once with a 10 s timeout right after restarting review-server. A cold panel can take longer, and a good
install is reported as failed and must be shipped again.

## Outcome

`rig/rig-ship` `script_verify_109` probes `/api/now` up to `PANEL_PROBE_TRIES` = 6 times (10 s timeout, 5 s pause): a panel that
answers 200 within 90 s passes, one that stays down is still `NOW-HTTP 000` and fails VERIFY; the 109 verify call's ssh timeout
went from 120 to 180 s. The tracebacks are still counted before the probe, so a probe that hangs up on a cold panel (the BrokenPipe
of 2026-10-24 20:03:24) is not counted against the ship. The bound is from the journal of review-server on CT 109: of ~20 restarts
2026-10-22..24 one did not answer within 10 s at +6 s and answered in 1.0 s by +45 s; a warm panel answers in 0.02-1.3 s
(measured 2026-10-25). Tests (tests/test_rig_ship.py): `test_the_panel_probe_waits_for_a_panel_that_is_still_starting`,
`test_a_panel_that_stays_down_still_fails_the_probe_within_its_bound` run the real verify script under bash with curl answering
000 then 200 / always 000. Not proven live: the next ship that restarts review-server.
