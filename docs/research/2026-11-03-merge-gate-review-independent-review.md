# Merge gate and review loop: independent review (2026-11-03, Opus, read-only)

Line: bisect-cards = installed 61d24469. Data: CT 109 goal records (run-snapshots, live + .gone, 427 task rooms with a round or created in 14 d),
merges.jsonl, automerge-breaker.json, canonical git trees /mnt/mega/components/*, LXC 104 spend by `user_api_key_alias`. Window 2026-10-20..11-03.
Scripts (read-only, run on CT 109 with `python3 -I -`): .scratch/gr_main.py, gr_two.py, gr_three.py, gr_five.py; output gr_*_out.json beside them.

## 1. Map: who decides "may merge" and "is green"
| # | Question | Owner (file:function) | Disagrees with |
|---|---|---|---|
| G1 | may merge (all doors) | merge/policy.py:456 `merge_gate` -> :676 `merge_verdict` (carry) -> :695 `merge_allowed`; re-asked at merge/finish.py:751 | - (the intended one decider) |
| G2 | may auto-merge | policy.py:173 `automerge_conditions` (G1 + strict verdict + hygiene again + merge-tree + overlap again + diff caps + key scan + preview) | repeats G1's hygiene/overlap |
| G3 | owner may merge | policy.py:708 `owner_merge_allowed` (OWNER_DECIDES: weak_approval, outside) | - |
| G4 | gate as a cached answer | policy.py:735 `publish_merge_gate` writes merge_ok/why/code only on events; :932 `REMEASURABLE_REFUSALS` re-asks only NO_RUN/overlap/junk words | stale BLOCKED stays (3.5) |
| G5 | gate as the inbox reads it | common/cause.py:122 `gate_of` -> common/refusal.py:56 `refusal_gate` -> :24 `REFUSAL_TABLE` (regexes over the Ukrainian `merge_why`) | G1's `merge_code`; "done, але" -> red even when the run is green |
| G6 | waits for merge | common/parked.py:542 `waits_for_merge` (check red outranks merge_ok; else merge_ok; else test_green+review_ok+merge_asked) | G1 (no suite head, no review head) |
| R1 | green: suite | gate/tests.py:444 `run_still_valid` -> common/runverdict.py:74 `suite_verdict` (landing tree, gate/landing.py) | R4, R5 |
| R2 | green: task check | gate/check.py:466 `check_gate` -> runverdict.py:80 | - |
| R3 | "red only where base is red" | gate/tests.py:360 `base_red_line`, onbase.py:196, gate/basered.py `is_base_red` | breaker R7 (different store read) |
| R4 | done is backed | outcome.py:217 `done_claim_problem` / :225 `gate_green`: check OR suite (one, not both); :135 `run_problem` reads test_green with no head | G1 needs check AND suite at head |
| R5 | review may start | review/start.py:109 `review_refused` + gate/check.py:510 `red_at_head`: task check only, suite ignored; goal-watch.py:934-957 | G1 (suite) |
| R6 | approval counts | policy.py:421 `review_approval_stale`, merge/heirok.py `approval_refusal`, common/reviewstrength.py:213 `weak_refusal` (+ :183 SAME_FIRST vs SAME_FRESH) | review/independence.py:659 `first_review_pick` judges the lane head, :590 `judged_pick` the model that answered |
| R7 | merge did no harm | merge/breaker.py:298 `breaker_after_merge` -> onbase.py:122 `failures_on_base` (suite only) | gate now also runs library typecheck (gate/builds.py) |
| R8 | a round is worse | gate/rounds.py:145 `worse_reasons`/:126 `outside_task` over a TWO-DOT `best..branch` diff (:225) | git.py:767 `diff_range` (three-dot, "THE one place") |
Also: room_outcome_blocks (policy.py:284) gives code BLOCKED for "done over a red run" - the same fact the gate later names RED (policy.py:572).

## 2. Measured, 14 days
- Merges 138 (ledger): auto 85, panel 53; overruled 2. Since 2026-11-01 (efi, vbb to auto-merge) 43/43 auto. pie-js 51, efi 58, vbb 29.
- Rooms with a published gate 297; merged 160 (136 rig, 24 seen only by git). 238 tasks, 136 merged; rooms per merged task 1.68.
- Unmerged rooms by last code: needs_review 76 (72 "changes, no approval" = lineage moved to an heir), blocked 49 (29 "done but suite red" with the
  check green; 12 "no acceptance quote"), weak_approval 9, other 12 (validate FAIL 11), red 4, no_run 3, ok-but-unmerged 4 (3 superseded).
- Review rounds per merged task (all its rooms): mean 2.62, median 2 (1:52, 2:30, 3:21, 4:13, 5:7, 6+:13); 356 rounds for 136 merges.
- Verdict sequences of the 138 merged rooms (`review_round_log`): ok 75, ok-ok 42, ok-ok-ok 14, ok-ok-ok-ok 2, any `changes` 5 -> 76 extra `ok` rounds
  that changed no verdict (~35 % of the merged rooms' rounds).
- All 587 rounds: ok/strong 241, ok/weak 178, changes/strong 99, changes/weak 52, no_verdict 13. Weak clauses: same_model_first 114, below_author 103,
  unknown 13, floor 1. After a weak ok the next round agreed (ok) 131 of 155 (85 %), said changes 24.
- same_model_first: 103/103 history rows name a different model as asked (gemini/deepseek/stepfun) with reviewer_rating == author_rating 69.2: the reviewer
  room was answered by the author's model through the lane chain. Reviewer records confirm: d574f82c asked gemini-3.6-flash, served Qwen3.8-27B 16/17;
  c0fe7783 asked deepseek-v4.1-flash, Qwen 28/35; 4c8ee41f Qwen 11/11 (.scratch/revalias.txt).
- Delay a weak ok adds: weak ok -> next round median 51 min (same_model_first, n 94), 46 min (below_author, n 61). First round -> auto-merge: median
  63 min without a weak ok on the path (n 48), 158 min with one (n 37). Panel merges: 872 / 1413 min.
- Last ok/green -> merge: auto median 48 min (p75 66; 30 min is AUTOMERGE_DELAY_MINUTES), panel 822 min (p75 3040).
- Reviewer spend (aliases `room-<cid8>-<task>` not a task room): 136 merged tasks 4 710 calls / 96 M tokens = 35 calls, 0.71 M per merged task (author
  rooms 150 calls, 4.75 M). Unmerged tasks: 4 958 calls / 130 M. ~21 calls, 0.49 M per agent round. Static rounds (bridge key) not counted.
- Rounds on a head whose last suite run was red: 90 of 587 (15 %): ok 56 (51 in rooms never merged), changes 34.
- Round guard resets 192 (59 rooms): only junk/generated/other tasks' files 105 (node_modules 53, examples/pie-*.js 31, docs/TASKS 35, .freellm 10),
  real source 44, failing/deleted tests 43; 22 resets undid a base MERGE commit the rig made (refresh/reconcile, `rev-list --merges best..from` > 0).
  Lines discarded per reset: median 168, p75 538. Approvals dropped 59 rooms (20 with a reset, 14 a rig patch commit, 9 a base refresh).
- Wrong merges: 0 reverts. Base breaks the gate passed: efi build:lib 2026-11-01 (operator repair ed1ccba 11-02 19:56), vbb TS2305 that held 47
  tasks (OPERATOR "library's own gate", fixed today by gate/builds). Breaker: 1 trip (11-03 12:20, a timing benchmark, reset 12 min later) - false.

## 3. Root causes, ranked by cost
1. The reviewer room runs on a lane CHAIN, its word is judged by the model that answered (judged_pick, independence.py:590), the pick by the lane
   head (first_review_pick :659). The chain falls to the author's model or a lower link -> 217 weak rounds (37 %), 178 weak ok -> 178 second reviews
   (~3.7 k calls, ~87 M tokens, ~50 min each), 85 % of them repeat "ok". +95 min to every auto-merge on that path. The machinery built around it
   (answered_under_ask, reask_second, lands_short, REASK_MAX, SAME_FIRST vs SAME_FRESH, second_review pending/asked/done, the owner's weak card) is
   cost, not a decision. Rule conflict: a fresh reviewer room on the author's model is STRONG when chosen (SAME_FRESH) and WEAK when fallen into (SAME_FIRST).
2. The round guard judges scope on a two-dot diff and treats junk as a scope breach (gate/rounds.py:225, :126, :145): 105/192 resets were for files
   that are build/test junk, generated bundles or other tasks' files, 22 undid the rig's own base merge (no rig writer adds a round snapshot:
   gate/refresh.py, review/patchapply.py, merge/conflicts.py). Each throws away a round (median 168 lines), drops the approval and re-runs review.
   Interaction with lifecycle A (live 20:45): a refresh/reconcile now merges the base's docs/TASKS into the branch -> the next guard pass sees
   other tasks' files -> resets the merge -> the conflict returns -> RECONCILE_ROUNDS 3 -> `base_moves` owner card. Expect this to grow.
3. Several definitions of green: review starts on the task check alone (R5) while the gate needs check AND suite (G1); done is backed by check OR suite
   (R4); the inbox reads the gate's SENTENCE (G5). -> 90 rounds (15 %) on red suites, 56 approvals that could never merge; 29 rooms coded BLOCKED for
   what is RED; a published refusal is not recomputed when its inputs change (G4): 030d9a39 and 0061c36f (vbb) are green at head, strongly approved,
   task open on master, and still say "blocked: no acceptance quote" (030d9a39's quote problem is now empty; since 10-31), shown to the inbox as red.
4. (smaller) The breaker measures the suite only, the gate now also typecheck: the two base breaks of the window were outside what R7 watches; its one
   trip was a timing test.

## 4. Target design (fewest rules)
- ONE pure decider `gate.verdict(row, head) -> code + facts` over the record and the branch head, computed on read (cache keyed by `cardkey`, never a
  stale sentence). Order: outcome -> check+suite AT head (R1-R3) -> review (R6) -> scope/hygiene/validate/consumers/pin -> carry. Readers: merge_gate,
  review_refused/red_at_head, outcome.done_claim_problem, cause.gate_of, parked.waits_for_merge, automerge_conditions (adds only its own extras).
  Delete: REFUSAL_TABLE/refusal_text_gate, REMEASURABLE_REFUSALS words, outcome.gate_green's own rule, BLOCKED-for-red, the duplicate hygiene/overlap in G2.
- Review starts only on a head the verdict calls green (or red only where the base is red); red_heads_need_review stays as the stuck-room escape.
- A reviewer room is pinned to readers at the bar minus the author (`readers_at_bar(need, exclude=author)` as its chain) so asked == answered; then ONE
  strength rule (rating vs bar). Delete SAME_FIRST, answered_under_ask, reask_second, lands_short, REASK_MAX, review_unanswered.
- Round guard: scope over `diff_range` (three-dot base...head vs base...best); junk/generated by the hygiene predicates goes to the hygiene untrack, never
  a reset; docs/TASKS and docs/plans are never scope; every rig commit records a snapshot (it is not a round).
- Breaker measures exactly the gate's suite set (unit + library typecheck), same "red only where base red".

## 5. Steps
| # | Change | Metric today -> target | Proof before install (replay) | Rollback |
|---|---|---|---|---|
| 1 | Round guard: three-dot scope, junk/generated/docs not scope, rig commits snapshot | resets for non-scope files 105/192 -> 0; undone rig merges 22 -> 0 | the 192 recorded `round_regressions` (from/to in git) through new `worse_reasons`: 105+22 pass, the 43 test resets still reset | setting `rounds.scope_three_dot` off |
| 2 | Recompute the gate on read; gate_of/refusal read `merge_code`, not words; BLOCKED only for a non-done outcome | stale refusals on green+approved heads 2 -> 0; BLOCKED-for-red 29 -> RED | the 49 blocked + 297 published records: old vs new code, every diff listed | flag `gate.on_read` off |
| 3 | Review only on a green head (suite at head in `red_at_head`) | rounds on red suites 90/587 -> <10; approvals that cannot merge 56 -> ~0 | test_history vs round `at` of all 587 rounds | revert one predicate |
| 4 | Reviewer chain = readers at the bar minus the author (needs the model-selection owner of lane chains) | weak rounds 217 -> <20; second reviews 178 -> <20; auto first-round->merge 158 -> ~65 min | recorded picks + reviewer `served_models` (revalias.txt) through the new chain filter: no author/under-bar link left | setting `review.pinned_chain` off |
| 5 | Delete the weak-second-review machinery once 4 holds 7 days | ~400 lines, 1 owner card kind | tests of reviewstrength rewritten to the one rule | git revert |
| 6 | Breaker measures the gate's suite set | missed base breaks 2 -> 0, false trips 1 -> 0 | replay 11-01 efi and vbb TS2305 heads in a slot | `breaker.suites` = unit |

## 6. Could not measure
- Reviewer spend is by alias: reviewer records are deleted after retire (86 kept), so "other" rooms (455) may include resolvers; static rounds use the bridge
  key and are not in it. `review_rounds_history` keeps 5 rounds and no head, so "round on a red suite" and "after a weak ok" use timestamps, not heads.
- Whether the 24 `changes` after a weak ok found real defects (the head may have moved between). Whether the 29 suite-red done rooms were red only
  where the base is red (test_vs_base not recorded on a red run). Bridge logs start at the 20:45 restart: breaker history before is the state file only.
- 24 merges seen only by git (hand/heir) have no ledger line, so no lag. Consumer checks run in shadow: their verdicts were not judged here.
