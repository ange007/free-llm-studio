---
id: rig-bridge-2026-09-29-a-handover-pauses-the-predecessor-before-the-heir-exists
project: free-llm
source: measurement
severity: important
evidence:
- '2026-09-29 13:21 UTC: room 8d7a5ef7 (vicus-prod-47-no-checkout, 2228 events) handed over to a11062a2 on a
  NEW branch task/vicus-prod-47-no-checkout-a11062a2 instead of task/vicus-vicus-prod-47-no-checkout-decbf9ea
  (8d7a5ef7 goal record still names the decbf9ea branch). The canvas never knew a11062a2 ("канва не знає цю
  розмову 3 рази поспіль - запис відставлено"; its record has gone_404); vicus stayed held by two paused rooms
  for ~6 h. 8d7a5ef7 has no handed_over.'
- 'maybe_auto_handover paused the predecessor first, created the heir, and trusted the returned id without asking
  the canvas; start_conversation named the heir tree task/<slug>-<cid8> itself before the switch back was
  attempted; the read-back of the branch compared the switch command output with itself when the heir had no
  directory.'
acceptance: 'a handover continues the task branch and never mints a fresh task branch; the heir is created and
  confirmed by the canvas API before the predecessor is paused; on creation or confirmation failure the
  predecessor stays live with one warn notice and no retry storm - proven by tests that fail on the old code.'
generated_by: measurement
proposed_on: 2026-09-29
---

# A handover pauses the predecessor before the heir exists

## Closed 2026-09-30

Fixed in `devtools-stacks/rig-core/rigcore/handover.py` (`maybe_auto_handover`, `task_branch_of`,
`_handover_warn`) and `rigcore/dispatch.py` (`start_conversation(keep_native_branch=...)`):
1. the branch is the record's, else the predecessor's own tree's current `task/*` branch, else the
   `inherit_of` chain;
2. the heir is created with `keep_native_branch=True` and `force=True` (it keeps its native branch only, no
   `task/<slug>-<cid8>`), held paused, and the canvas API is asked for it (`GET /conversations/<id>`);
3. only then the predecessor is stopped, committed and its worktree released (verified against git);
4. the heir is switched onto the task branch and the branch is read back (no directory = failure), then resumed;
5. failure before step 3: predecessor untouched; failure at 3: heir removed, predecessor resumed, claims
   restored; each raises one warn notice (`handover_create_failed`, `handover_heir_missing`,
   `handover_release_failed`, `handover_switch_failed`) and no new attempt for 10 minutes.

Proof (109, slot bridge): the 5 new tests in tests/test_handover_creates_and_confirms_the_heir_before_it_pauses.py
failed against the old code and pass; tier 1: 1445 passed, 0 failed. Residual, stated plainly: a failure at
step 4 (after the predecessor's tree is released) leaves the predecessor paused with its branch free and
committed, the heir removed, one notice raised - it is not resumed, because its tree is gone. Not exercised
on a live handover (none occurred in this session).
