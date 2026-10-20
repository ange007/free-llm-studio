---
id: rig-core-2026-09-29-step-14-cards-move-to-rigcore-cards
project: free-llm
source: measurement
severity: moderate
depends_on:
- rig-core-2026-09-29-step-13-review-moves-to-rigcore-review
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 3.1): cards 11 functions 328 lines once the store went to records and the preview to preview.'
acceptance: send_card, card_facts, card_footer, drive_cards, card_resolved, card_answered and say_verdict live in
  rigcore/cards.py; `rig/rigcore-move-check` passes against the parent commit, `rig/run-tests` tiers 1-3 are green
  on Linux with the parent's test count plus this step's new tests (layer test and `_legacy` ratchet included),
  `devtools-stacks/rig-core/install` reports every module and bridge.py md5-equal to origin/main on 109, and after
  the install `rig/panel-smoke` passes, `automerge_conditions()` for three recently reviewed rooms prints the same
  before and after, the next goal-watch run exits 0 and one real room reaches its card with no Traceback in `docker
  logs oh-telegram`.
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 3
triage: "2026-10-19: on installed (refactor/bridge-slim-1 to 3 merged 2026-10-18; release f8f4cf43 (archive: «Merge branch 'fix/paused-room-reason' into ship/pr») live on CT 109 with rigcore and bridge.py md5 equal to the repo, 0 Traceback in 20 h of oh-telegram logs, one post-install card, verdict 10:04): send_card, card_facts, card_footer, drive_cards, card_resolved and say_verdict live in rigcore/cards.py; card_answered was deleted as dead in slim 1 (the acceptance names it). Open: rig/panel-smoke after the install and the automerge_conditions() before/after comparison were not run (awaiting live proof); then strike card_answered from the acceptance"
---

# Step 14: Cards move to rigcore cards

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

Small step. The card JSON on disk must stay the same, compared on a fixture card.
