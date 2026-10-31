---
id: rig-state-2026-10-31-the-models-holder-reads-the-current-attempt
project: free-llm-studio
source: audit
severity: minor
priority: P2
estimate_h: 3
depends_on: []
evidence:
  - "2026-10-31 (branch card-current-attempt): the pages and the decide door now read one current attempt, `taskrows.current_attempts` (tasks()'s fold by branch, `attemptrank.pick_recommended_attempt`, helpers out), compared by `attemptrank.is_current`. The state model's holder (`rigcore/state/roles.py` `pick_holder`) still picks by its own order: rule c takes the newest WORKING attempt before any ranking, and rule d ranks only `_eligible` branch tips (no moved-on, no `superseded_by`, none older than the brief's last edit, none whose approved head lives only under attempt/)."
  - "Done on the same branch (owner decision 2026-10-31): a parked current attempt speaks on the pages and is eligible in `roles._eligible`. Left: rule c (the newest working room before any rank), the brief-edit and attempt/-tag exclusions, and the record-time recency (`record_at` vs the panel's file mtime)."
  - "The two answers differ on a task whose current attempt (by /api/tasks) is parked or superseded-by-record while a newer room works, and on a task whose brief was edited after its current attempt began - the shadow logs these as `room` differences."
acceptance: "`roles.pick_holder` names the attempt `taskrows.current_attempts` would name for the same inputs (one pure function both call, over the same candidate set: branch tips, helpers out), or each remaining difference is a written rule in docs/OPERATOR.md that the pages follow too; the shadow's standing `room` differences for such tasks are 0; tests/test_one_state_shadow_causes_2026_10_27.py and tests/test_card_names_the_current_attempt_2026_10_31.py both pass."
generated_by: operator agent (card-current-attempt)
proposed_on: 2026-10-31
---

# The state model's holder reads the task's current attempt

The cards, the task page and the decide door now agree on one current attempt per task. The state model (`rig-state`, shadow only today) still
keeps its own holder order. Before the cutover makes the model the one every page reads, its holder must be that same attempt, or the cards
will again name a room the door refuses.
