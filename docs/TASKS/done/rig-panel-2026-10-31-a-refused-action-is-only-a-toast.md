---
id: rig-panel-2026-10-31-a-refused-action-is-only-a-toast
project: free-llm-studio
source: owner
severity: important
depends_on: []
evidence:
  - "Owner, 2026-10-31: even when my commands arrived, the cards came back in the same state a couple of minutes later, with no error visible."
  - "CT 109 reviews/ced26954-....decision.result holds the refusal (state refused, the merge's reason). cards.js `watchDecision` showed it once as a
    toast (`i_decRefused`) if the page was still open; /api/inbox and /api/dash/task-page carried nothing of it, so the inbox showed the same
    mergeable card again."
acceptance: "A refused or failed owner's action is on its card, in red, on /inbox and on the task page, until the card's state changes (a new
  head, review, gate, fix round, merge); one reader of the decision results for both pages; the toast stays. tests/test_a_refused_action_stays_on_its_card_2026_10_31.py,
  tests/tier2/test_a_refused_action_on_its_card_api_2026_10_31.py, tests/tier3/test_a_refused_action_on_its_card_page_2026_10_31.py on CT 109."
generated_by: operator
proposed_on: 2026-10-31
done_on: 2026-10-31
---

# A refused owner's action is only a toast

## Fix
- `records.decision_result` writes `card_key` = `common.cardkey.of(goal)` (branch, settled/test head, review verdict and its head, merge gate
  and code, fix rounds, hygiene head, merged) beside the outcome.
- `panel.decisions.card_refusal` / `last_refusal` / `refusals_all`: the one reader. A refusal (any state but merged, parked, done, confirmed,
  queued) is shown while the record's key is the key it was given in; a result from before the key, while fresh (6 h).
- `panel.inbox.inbox_answer(refusals=...)` puts it on the card as `refused {action, state, text, at}`; `pageactions` hands it to the inbox
  (`refusals_now`) and to the task page (`task_page(refusals=...)`, the owner's card is the inbox's own).
- `cards.js` `refusedHtml`: «злити» не виконано, N хв тому: <why> (`i_lastRefused`, uk and en), class `ferr t-bad`, on both pages.
