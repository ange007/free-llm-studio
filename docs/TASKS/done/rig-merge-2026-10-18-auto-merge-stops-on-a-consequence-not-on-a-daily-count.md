---
id: rig-merge-2026-10-18-auto-merge-stops-on-a-consequence-not-on-a-daily-count
project: free-llm
source: owner-decision
severity: major
priority: P1
estimate_h: 4
depends_on: []
evidence:
  - "Owner decision 2026-10-18: replace the auto-merge DAILY COUNT cap with a breaker on consequences. The count slows good merges as much as bad ones and does not stop the first bad merge."
  - "components/pie-js (live, 2026-10-18): `run-snapshots/automerge-daily.json` held `components/pie-js: {date: 2026-10-18, count: 3}` against `AUTOMERGE_DAILY_CAP` 3. The merge ledger (`merges.jsonl`) has the three automatic merges of that day: 39 at 00:09 UTC, 30 at 01:03, 40 at 01:30. The project merged nothing for the rest of the day; pie-js-43 sat green and approved behind the cap (see rig-merge-2026-10-18-a-capped-auto-merge-project-loops-the-card-and-never-merges)."
  - "Every automatic merge already passes a green gate run, the review verdict, the diff caps (`AUTOMERGE_DIFF_FILE_CAP`/`AUTOMERGE_DIFF_LINE_CAP`), the forbidden paths, the key-shape scan and a head check (`policy.automerge_conditions`); the count added nothing a merge's own evidence did not already say, and it would have allowed the first bad merge of the day just the same."
  - "Code: `policy.automerge_capped` counted per project and Kyiv day (`automerge_daily_count`); the base's state after the merge was read by nothing. `onbase.failures_on_base` (one full suite per project and base head, the failing-test identities the gate compares with in `gate.tests.base_red_line`) and the merge ledger line (`record_merge`) already existed; the ledger did not keep the head the merge was made on."
acceptance: "(1) A project's automatic merges are not limited by a count when `AUTOMERGE_DAILY_CAP` is 0 (the default); a positive value still limits per project and day. (2) After an automatic merge lands, the base is measured; a failure that was not there before the merge trips the project's breaker, a red the merge did not add does not. (3) A tripped breaker stops auto-merge in that project, turns every mergeable task of it into an owner merge card with the reason, and says one notice naming the merge (task, sha) and the new failures. (4) The owner's revert of an automatic merge trips it too. (5) It resets by the owner (panel project action, rig-ops `automerge_reset`) or when the base is green on a later head. (6) tests/test_automerge_breaker_replaces_the_daily_count.py passes; OPERATOR.md carries the rule."
generated_by: operator-audit
triage: "Fixed on branch feat/automerge-breaker: rigcore/merge/breaker.py (watch, settle, trip, recheck, reset, resume; store `automerge-breaker.json` beside the goal records), the merge ledger line carries `base_before`, decide._automerge_run_due registers the watch and waits while a merge into the project is unmeasured, decide._automerge_breaker_hold hands tasks to the owner (`automerge_hold` kind `breaker`), the revert button trips it, panel `/api/dash/project` action `automerge_reset` and rig-ops `automerge_reset`, AUTOMERGE_DAILY_CAP default 0. Not done: a panel listing of tripped projects (the owner cards and the one notice carry the reason); the demo rebuild (`follow_demos`) is fire-and-forget and returns nothing readable, so it is not a signal; a revert made by hand outside the rig is not seen."
---

Auto-merge was stopped by a count of merges per day, which delayed good merges as much as bad ones and let the first bad one through. It now stops on a consequence: a per-project breaker that trips when the base gets failures an automatic merge added, or the owner reverts one.

Fixed in the same turn; see `triage`.

## Closed 2026-10-19

On `installed` (merge 816393d5 (archive: «Merge branch 'feat/automerge-breaker' into ship/batchA») into ship/batchA, 2026-10-19; code 26ad3744 (archive: «automerge: stop on a consequence (a per-project breaker), not on a…»), 67b8275f (archive: «tests: the capped-hold test names its own cap now that the default is…»)): rigcore/merge/breaker.py, `decide._automerge_breaker_hold`, `AUTOMERGE_DAILY_CAP` default 0
(rigcore/common/config.py:434), panel action `automerge_reset` (panel/pageactions.py) and rig-ops `automerge_reset` (rig/mcp/rig_ops.py), OPERATOR.md rule (lines ~714-737),
tests/test_automerge_breaker_replaces_the_daily_count.py and tests/test_a_reset_breaker_re_trips_on_the_same_rooms.py. Every clause of the acceptance is a code/test clause. Live: no breaker has been tripped
yet (nothing to read), so the trip-on-a-real-regression path is proven by the tests only. Not done (stated in the triage): a panel list of tripped projects; a revert made by hand outside the rig is not seen.
