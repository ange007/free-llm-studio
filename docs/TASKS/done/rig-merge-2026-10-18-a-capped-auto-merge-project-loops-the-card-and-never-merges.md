---
id: rig-merge-2026-10-18-a-capped-auto-merge-project-loops-the-card-and-never-merges
project: free-llm
source: operator-audit
severity: major
priority: P1
estimate_h: 2
depends_on: []
evidence:
  - "Live task pie-js-43-history-calls-a-shape-an-annotation (project components/pie-js), room e6690f6b: branch task/components-pie-js-pie-js-43-history-calls-a-sh-e6690f6b green (849 passed), review ok, merge_ok true, `git merge-tree` clean, NOT merged. Goal record: no `automerge_at`, no `automerge_key`, `merge_asked_key` be19ccd:ok, no `automerge_blocked`."
  - "Bridge log on CT 109 (`docker logs oh-telegram | grep e6690f6b`): from 10:59 to 18:59 UTC two cards every ~34 min, always in the same order: `картка: e6690f6b: merge -> повідомлення <id>` (10:59, 11:34, 12:08, 12:41, 13:16, 13:50, 14:23, 14:56, 15:31, 16:04, 16:38, 17:45, 18:19, 18:53) then 2-3 min later `картка: e6690f6b: automerge -> повідомлення <id>` (11:03, 11:37, 12:10, 12:44, 13:17, 13:52, 14:25, 14:59, 15:34, 16:07, 16:41, 17:13, 17:47, 18:21, 18:59). The merge card is the due-time fall-back, the automerge card is the next pass scheduling the same head again."
  - "`run-snapshots/automerge-daily.json` on CT 109: `components/pie-js: {date: 2026-10-18, count: 3}`; `AUTOMERGE_DAILY_CAP` is 3. The ledger (`merges.jsonl`) holds the three automatic merges of that day: 39 at 00:09 UTC, 30 at 01:03, 40 at 01:30."
  - "Code: `decide._auto_merge_pass` scheduled a row without asking `policy.automerge_capped`; `decide._automerge_run_due` asked it only at the due time, cleared `automerge_at`/`automerge_key`, called `ask_merge` and said a note - and nothing remembered it, so the next pass (every ~70 s: `auto-merge: pass rows=56 evaluated=39 head_calls=4 condition_runs=0 acted=0 dropped=17 probes=4`) found the same head with conditions passing and scheduled it again."
  - "Panel inbox listed it under `rig` as `mergeable` / `merge_ok` (`states.task_state`: `NEXT_ACTOR` is `rig` on an auto-merge project) while `rig-autodispatch --dry-run --why` said it 'waits for the owner's merge'. Nobody's queue: no inbox card, no merge."
  - "Same loop, other doors: a condition that fails at the due time but passes at the pass (preview expired, base moved) or a merge git refuses re-schedules every pass the same way; the card's own 'stop' button popped the schedule (`card_act` `automerge_stop`) so the next pass scheduled the head again within a minute. Two more rows were scheduled behind the cap on 2026-10-18 (pie-js-42 6a459232, 6067eaf1) and were going to loop the same way."
acceptance: "(1) A mergeable task on an auto-merge project is merged by the pass, or the owner's inbox shows a merge card with the reason (cap, refusal at the due time, git refusal, stop). (2) The automerge card and the merge card are posted once per head, not every half hour. (3) pie-js-43 is either merged by the pass after the daily cap turns over (Europe/Kyiv midnight) or shows an owner merge card with the cap reason until then."
generated_by: operator-audit
triage: "Fixed on branch fix/automerge-never-acts: policy.automerge_hold / automerge_held_for (sticky holds), decide._automerge_hand_to_owner, the cap checked when scheduling and at the due time, a refusal at the due time and a refused merge held for that head, the 'stop' press held instead of popped, `held=` in the pass log line; tests/test_automerge_hands_a_task_it_will_not_merge_to_the_owner.py; OPERATOR.md rule. Not done: a clock-based net for causes nobody has named yet (a mergeable task on an auto-merge project with no schedule and no hold for longer than the delay stays the rig's in the inbox)."
---

A project at its daily auto-merge cap made the pass schedule, refuse and re-schedule the same green task forever, posting two Telegram cards every ~34 minutes and leaving the task in nobody's queue.

Fixed in the same turn; see `triage`. The residual idea (a clock-based net in the inbox for an unknown cause) is the only open part.

## Closed 2026-10-19

On `installed` (merge c40922db (archive: «Merge branch 'fix/automerge-never-acts' into ship/amg»), 2026-10-18; code 1ca290d8 (archive: «automerge: hand a task it will not merge to the owner, once, with the…»)): `policy.automerge_hold` / `automerge_held_for` (devtools-stacks/rig-core/rigcore/merge/policy.py:270,290),
`decide._automerge_hand_to_owner` (decide.py:82), tests/test_automerge_hands_a_task_it_will_not_merge_to_the_owner.py, OPERATOR.md rule. Acceptance 1 and 2 are the tests (one card per
head, a refusal or the cap becomes an owner card with the reason). Acceptance 3, live: the merge ledger on CT 109 (`/data/merges.jsonl`) shows pie-js-43 (room e6690f6b, head be19ccd6) merged by the
pass (`path: auto`) at 2026-10-18 20:05:58 UTC, and the dispatcher ran 10 s later (`triggered by: merge landed`); pie-js-42 (6067eaf1) merged the same way at 20:19. Not done, and not part of the acceptance:
a clock-based net for causes nobody has named yet.
