# Merge gate and review loop: second-level review (2026-11-03 21:15 UTC, Fable, read-only)

Checked against bisect-cards code, the reviewer's .scratch/gr_*.py and outputs, CT 109 goal records / merges.jsonl / base-failures.json /
automerge-breaker.json / canonical trees, LXC 104 spend, the bridge's docker log (journalctl -u studio-bridge is EMPTY: the bridge is a docker
stack, `docker logs studio-bridge`). My scripts: .scratch/sr_live{1..5}.py (read-only, `pct exec 109 -- python3 -I -`).

## 1. Urgent, live now (neither is lifecycle A)
U1. **Breaker false trip, efi, 21:14 UTC today** (after the review was written). Trip: cid 37243fdb, failure `pack-smoke.spec.ts > the tarball >
    holds the build and the three documents`. The store's own entry for the base BEFORE the merge (da509fb3) is now red with the same id
    (`remeasured: True, was: green`, written 1 s after the verdict); efi base heads in the last 22 h: 9 red / 7 green on exactly this one test,
    alternating. A non-deterministic test, not a merge. Cost now: 0 efi rooms merge-ready (29 unmerged), the next ready one becomes an owner card
    for a rig/env cause. Owner: `automerge_reset` efi; rule fix is step 1 below.
U2. **The round guard loops.** 80 of the 192 resets (14 d) repeat the same (round, best) pair in the same room; 10 rooms were reset 6-10 times:
    1d29941e 10x in 11 h TODAY for `docs/TASKS/room-notes-s3.md` (its own notes; `own_doc` only matches `<task>*.md`), 713eb073 10x in 2.5 h for
    real source, 4 rooms 6-10x for `node_modules`, 1270df07 10x in 46 min (10-23) for the rig's OWN refresh merge, undone and re-made each pass.
    Cause: `SIDE_CAP=2` bounds only the message (`_fixbudget.spent(row,"regression")` gates `deliver_review`), never the reset; the guard fires on
    every new head, rig commits included. Resets by day: 11-03 = 24, the most since 10-26. Fix is step 2.

## 2. The review's claims
| Claim | Verdict |
|---|---|
| Map G1-G6, R1-R8 (files, lines, disagreements) | confirmed (every def at the line named; REFUSAL_TABLE `done, але` -> RED; `цитати` not in REMEASURABLE_REFUSALS, policy.py:932/997) |
| Merges 138 = 85/53, overruled 2, 43/43 auto since 11-01, per project | confirmed |
| 297 gated, 160 merged (136 ledger), 238 tasks / 136 merged, 1.68 rooms/task | confirmed (gr_main logic sound) |
| "29 done but suite red, check green" | corrected: 31 by why-text; by head state 14 live (12 red at head, 2 branch gone) + ~20 superseded |
| Rounds/merged task 2.62 / 2, 356; 76 extra `ok` rounds | confirmed (42+28+6) |
| 587 rounds; weak 217; after a weak ok next is ok 131/155 (85 %) | confirmed; recount 133 ok / 24 changes / 6 no-verdict = 85 % |
| same_model_first 103/103 asked another model, rating == author's | confirmed (gr_two + revalias) |
| Delays: weak ok +51/46 min; 63 vs 158 min to auto-merge; 48 / 822 min after last ok | confirmed (timestamps, not heads - as admitted) |
| Reviewer spend 4 710 calls / 96 M per 136 merged tasks | confirmed arithmetic; LXC 104 agrees with the dump (58 063 calls / 1.81 G / 967 aliases vs 57 983 / 1.81 G / 964). "Reviewer" = aliases with no task record: an upper bound (resolvers, scouts, retired reviewers in it) |
| Rounds on a red suite 90/587 | confirmed (33+51+5+1), by timestamp |
| Resets 192 / 59 rooms; junk-or-other-tasks 105; real source 44; tests 43 | confirmed |
| "22 resets undid a base MERGE commit the rig made" | corrected: 22 had a base merge inside `to..from`, but 10 are ONE room's loop (1270df07, refresh merge re-made 10x); 12 are base merges a reconcile commit/room brought in. Only 4 refresh commits exist in 14 d, all 10-23/24, all survivors of that loop |
| "lines discarded per reset median 168, p75 538" | corrected: that counts junk. SOURCE lines lost: median 2, p75 208; 79 of 161 outside-resets lost 0 source lines |
| Approvals dropped 59 (20 reset / 14 patch / 9 refresh) | confirmed |
| 0 reverts; efi build:lib ed1ccba | confirmed by subject grep only; vbb TS2305 "47 tasks" unconfirmed (not examined) |
| Breaker: 1 trip 11-03 12:20, timing benchmark, false | unconfirmed: the store holds no such trip (only U1); the docker log before the 20:45 restart is gone |
| Stale refusals on green+approved heads: 2 (030d9a39, 0061c36f) | corrected: 1. 030d9a39 `outcome_quote_problem` is empty -> stale; 0061c36f still has the quote problem -> the refusal is current by the gate's own rule |
| Root cause 1 (chain falls to the author's model; SAME_FRESH vs SAME_FIRST conflict) | confirmed (reviewstrength.py:185-189, independence.py:659) |
| Root cause 2: two-dot round diff counts what a base merge brought | confirmed (rounds.py:224 `best..branch`; `best.files` is the three-dot base diff, so base files are never in it) |
| "Lifecycle A clashes with the guard, expect this to grow" | unconfirmed as growth: 0 resets since 20:45 (29 min; too short); the one `base:` line since is a `marked` reconcile with a SOURCE conflict (A not involved). Mechanism is real and pre-dates A (1270df07, clean merges, 10-23); A widens the set of refresh merges that land (task-file-only conflicts) and each brings other tasks' docs/TASKS -> a reset. A does not make the loop; the guard does (U2). Keep A; fix the guard |
| Step 1 "three-dot scope" | WRONG as named: `_reset_to` requires best to be an ancestor of head, so `best...head` == `best..head`. The right rule: outside = `outside_task(own(head))`, own = `$BASE...head` (scan_branch's `base_facts`, already computed), minus best's own files. Replay on the 161 outside-resets: 23 vanish, 91 leave only junk/own-notes, 47 keep real source - the junk/docs rule is needed too |
| Root cause 4 / step 6 (breaker suite set) | misdirected: the window's one real trip (U1) is a one-measurement-per-side flap, not a missed typecheck |
| Step 4 (reviewer chain = readers at bar minus author) | fits the model-selection plan only as S3's room_start fit set with `exclude=author`, `min=bar` - after S2 (one route per canonical model); S3 is inert today ("every stamped request fit=0"), so no separate chain mechanism |

## 3. Missed
- U2 (silent reset loop) and the guard firing on rig-made heads (refresh, patch, hygiene commits) - the review's design says "every rig commit records
  a snapshot" but no step or metric carries it. `own_doc` misses the room's notes files (`docs/TASKS/room-notes-*.md`: 10 resets today).
- U1: the breaker reads ONE store entry per side; a flaky base test trips it and parks a project behind an owner card (owner rule: rig/env causes are no cards).
- `rounds.scope_three_dot`, `gate.on_read`, `review.pinned_chain`, `breaker.suites` settings do not exist; each step needs its switch named in the code it touches.

## 4. Revised steps (smallest risk first; every step replayed from recorded data before install)
| # | Change | Metric today -> target | Rollback | Replay test |
|---|---|---|---|---|
| 0 | owner: `automerge_reset` efi (U1) | efi held for a false trip -> 0 | - | - |
| 1 | breaker: a red `after` is re-measured once (`failures_on_base(..., fresh=True)`); trip only when the same new id repeats; `before` unknown stays no-trip | false trips 1 -> 0; owner cards from flaps -> 0 | one constant | today's efi store (da509fb3 green->red, 8e6ca874 red) through `breaker_new_failures` + the repeat rule -> no trip |
| 2 | guard: one reset per (room, reason set); a repeat is not reset, the snapshot stands, the outside list goes into the next review brief | repeat resets 80/192 -> 0; resets/day 24 -> < 5 | one constant | the 192 `round_regressions` events (1d29941e, 1270df07, 713eb073 fixtures) -> 80 not reset |
| 3 | guard scope: own-over-base minus best's own (`base_facts["changed"]` into `outside_task`); docs/TASKS, docs/plans, hygiene GENERATED_DIRS and example bundles never scope (hygiene owns them) | outside resets for base/junk/docs 114/161 -> 0; rig refresh merges undone 10 -> 0 | revert one function | 161 outside events with from/to still in git: `$BASE...from` minus `$BASE...to` through the new `worse_reasons`; the 43 test resets still reset |
| 4 | gate recomputed on read; `gate_of` reads `merge_code`; BLOCKED only for a non-done outcome (review's step 2) | stale refusals 1 -> 0; BLOCKED-for-red 31 -> RED | flag | the 49 blocked + 297 published records: old vs new code, diffs listed |
| 5 | review only on a head the verdict calls green (suite at head in `red_at_head`); `red_heads_need_review` stays | rounds on red suites 90/587 -> < 10 | one predicate | test_history vs round `at` of the 587 rounds |
| 6 | reviewer room = S3 fit set with `exclude=author`, `min=bar` (after model-selection S2, S3) | weak rounds 217 -> < 20; second reviews 178 -> < 20; 158 -> ~65 min | S3's switch | recorded picks + `served_models` (revalias.txt) through the filter: no author/under-bar link |
| 7 | delete SAME_FIRST / answered_under_ask / reask_second / lands_short / REASK_MAX after 6 holds 7 d | ~400 lines, 1 card kind | git revert | reviewstrength tests on the one rule |
| 8 | breaker measures the gate's suite set (unit + library typecheck) - only after 1 | missed base breaks 2 -> 0 | `unit` only | replay 11-01 efi build:lib head in a slot |
