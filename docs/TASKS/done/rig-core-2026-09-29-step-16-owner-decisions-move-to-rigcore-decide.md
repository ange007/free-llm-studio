---
id: rig-core-2026-09-29-step-16-owner-decisions-move-to-rigcore-decide
project: free-llm
source: measurement
severity: moderate
depends_on:
- rig-core-2026-09-29-step-15-room-supervision-moves-to-rigcore-supervise
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 1.1): decide 9 functions 684 lines (card_act 194, take_reviews 144, ask_merge 78, auto_merge_pass 93),
  touched by 10 of 43 commits since 2026-09-22.'
acceptance: take_reviews, card_act, card_merge, auto_merge_pass, ask_merge, maybe_offer_merge, merge_unblock and
  resend_card live in rigcore/decide.py; `rig/rigcore-move-check` passes against the parent commit, `rig/run-tests`
  tiers 1-3 are green on Linux with the parent's test count plus this step's new tests (layer test and `_legacy`
  ratchet included), `devtools-stacks/rig-core/install` reports every module and bridge.py md5-equal to origin/main
  on 109, and after the install `rig/panel-smoke` passes, `automerge_conditions()` for three recently reviewed rooms
  prints the same before and after, the next goal-watch run exits 0 and one real room reaches its card with no Traceback
  in `docker logs oh-telegram`, plus one owner decision from the panel (/api/decide) resolved after the install.
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 4
triage: "2026-10-19: take_reviews, card_act, card_merge, auto_merge_pass, ask_merge, maybe_offer_merge and merge_unblock are in rigcore/decide.py (961 lines); resend_card was deleted as dead in slim 1 (the acceptance names it); installed (release f8f4cf43 (archive: «Merge branch 'fix/paused-room-reason' into ship/pr»), md5 equal, 0 Traceback in 20 h). Open: one owner decision through /api/decide resolved after the install (none found: the newest merges.jsonl entry is 2026-10-18 20:19 UTC, before the 09:44 UTC restart), rig/panel-smoke and the automerge_conditions() before/after - awaiting live proof"
---

# Step 16: Owner decisions move to rigcore decide

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

Every path to a merge still goes through `merge_allowed()`. The layer test proves that decide is the only caller above merge.
