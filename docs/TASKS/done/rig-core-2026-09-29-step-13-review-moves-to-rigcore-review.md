---
id: rig-core-2026-09-29-step-13-review-moves-to-rigcore-review
project: free-llm
source: measurement
severity: moderate
depends_on:
- rig-core-2026-09-29-step-12-lanes-handover-and-preview-move
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 1.1, 3.1): review 58 functions 1,795 lines, touched by 13 of 43 commits since 2026-09-22; sub-split reviewer
  (start_reviewer 123, reviewer_verdict 87, land_review_round 95), static (~330), arbiter (~130), sweeps (~270).'
acceptance: Reviewer rooms, the static reviewer, the arbiter and the sweeps live in rigcore/review/{reviewer,static,arbiter,sweeps}.py;
  `rig/rigcore-move-check` passes against the parent commit, `rig/run-tests` tiers 1-3 are green on Linux with the
  parent's test count plus this step's new tests (layer test and `_legacy` ratchet included), `devtools-stacks/rig-core/install`
  reports every module and bridge.py md5-equal to origin/main on 109, and after the install `rig/panel-smoke` passes,
  `automerge_conditions()` for three recently reviewed rooms prints the same before and after, the next goal-watch
  run exits 0 and one real room reaches its card with no Traceback in `docker logs oh-telegram`, plus one review
  round observed live after the install (a reviewer room started, its verdict landed in review_* of the goal record).
generated_by: measurement
proposed_on: 2026-09-29
---

# Step 13: Review moves to rigcore review

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

REVIEW_TOOL_SPEC and REVIEWER_BRIEF move with the reviewer. The canvas registers tools by name, so the
spec must stay byte-identical. A test asserts that.

## Closed 2026-10-11

Done by 95070e3d (archive: «refactor: rig-core step 13 - review moves to rigcore.review»): rigcore/review/{reviewer,static,arbiter,sweeps}.py exist at HEAD (plus independence, lifecycle, tree, recheck, anchors, brief) and are installed on 109; reviewer rooms and verdicts run through them daily (see the review tasks closed today, 3690fd84 (archive: «fix: the rig bugs that kept reviews from ever approving a branch»), 6af1b816 (archive: «fix: a reviewed room gets its fix round - recommend the attempt with…»)).
