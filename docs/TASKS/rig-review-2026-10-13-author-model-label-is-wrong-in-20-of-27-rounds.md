---
status: open
project: free-llm-studio
area: review / records
filed: 2026-10-13
source: docs/research/2026-10-13-independent-improvement-audit.md, "Follow-up measurements"
priority: P1
estimate_h: 5
triage: "2026-10-19: acceptance 1 met live on installed (merge 3531e6ee (archive: «Merge branch 'fix/author-label-and-verdict-rating' into ship/alv»)): 11 goal records on CT 109 carry round rows with author_shares, 10 of them with two or more models (for example fde3d222: nemotron-3-super 0.912, step-5-preview 0.088), author_source spend, lane or unknown. Open: acceptance 2 (no duplicate rounds): inherited records still copy review_rounds_history (handover.CARRY_KEYS), and the first-round store and route-verdicts dedupe by task and time"
---

# The author-model label is wrong in 20 of 27 review rounds

`review_rounds_history[].author_model` matched the model that made most of the turns since the last review in only 7 of 27 rounds. The other models were measured from the gateway spend log. Rooms switch models mid-run (ladder, fallbacks, condense), and the label records one name.

The round rows are also duplicated: inherited records copy the parent's history, so there are 91 rows for 73 rounds.

Wanted:
- Each round records the served-model share of the turns since the previous round, from the gateway's per-call model for that room's key, plus the dominant model and its share.
- Inherited records reference the parent's rounds instead of copying them.

Acceptance:
- The round rows of a room with a mid-run model switch carry both models with their shares.
- Counting unique rounds over all records gives no duplicates.

## Progress (2026-10-18, branch fix/author-label-and-verdict-rating, not installed)

- Root cause found by measurement: every live pick on 109 logged "author ... per lane head". `goal-watch.py` and the bridge run in the oh-telegram container; it has no management key and its own key is refused `/spend/logs` (401), so the spend read never worked there and the label was the lane head.
- Fix: the pick reads the spend rows through the panel (`GET /api/room-served?cid=`, `review-server`) when the direct read is unavailable; the author is the model with most successful calls since the previous round landed (`independence.author_served`); round rows carry `author_shares`, `author_share`, `author_source`; reviewer independence is checked against every model with at least 25% of those turns.
- Not done: inherited records still copy `review_rounds_history` (`handover.CARRY_KEYS`); the first-round store and `route-verdicts` dedupe by task and time instead. Acceptance 2 (no duplicate rounds) stays open.
- Acceptance 1 needs the install and one real review round on a room that switched models.

## Audit 2026-10-26 (PARTLY)

Acceptance 1 met live (merge 3531e6ee; 11 goal records with author_shares). Remains acceptance 2: no duplicate rounds (inherited records still copy review_rounds_history, handover.CARRY_KEYS).
