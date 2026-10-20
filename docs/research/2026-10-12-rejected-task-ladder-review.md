# Review: the ladder of a rejected task (`6a77cb0b..c8f40aec` (archive: «Close the task: a baked file is checked inside the container»; «fix: one is_stage; the first fix round test follows the ladder»)), 2026-10-12

Independent review with no prior context. Code read at `c8f40aec` (archive: «fix: one is_stage; the first fix round test follows the ladder»). Read-only checks on LXC 109: goal records in
`/opt/stacks/oh-telegram/data/run-snapshots`, the goal-watch journal, the gateway's `/model/info`, and the new `parked.ladder_end`/`state_of`
run against the live records (from a /tmp copy, removed afterwards). Sizing was measured on the 20 open task files of kontrl, vicus,
libs/* and free-llm. No tests were run.

## Verdict: install with changes

The pure rules (`ladder.next_step`, `pick_lane`, `credit_failures`, `build_ladder`) are right and small. The normal path
(code rejected → strong round → strong rejected → `split`) works: with `FAILED_ROUNDS_PER_SWITCH = 1` it takes two reviews and one fix
round, inside `AUTO_FIX_ROUNDS_MAX = 2` (live value 2). Three paths still skip `split` or never reach it. The pf-04 gap is not covered: its
cause is a different one from the one the note gives. The strong-rung timeout changes nothing on today's gateway. The sizing rule would mark
most open tasks as large. Fix items 1-6 before install.

## Required changes

1. **The ladder must be decided on every counted rejection, not only while the fix budget lasts.** `reviewer.auto_fix_round` returns on
   `_fixbudget.spent(prow)` before `rotate_worker`, so the rejection of the last budgeted round never writes `ladder_state`. The task
   then gets the "2 rounds did not satisfy" owner card instead of `split`. This happens whenever the strong attempt is round 2: strong was
   unusable at R1 (see 2), or the `switch_failed` heir path ran. `parked.ladder_end` then reads the stale `strong` state, and the dispatcher
   opens a NEW room. A new room carries no `model_failures`, and `reached_lane` answers "" once both lanes have failed, so the new room
   starts on `code` again. The task re-runs the whole ladder, up to `MAX_REJECTED = 3` rooms. Fix: in `auto_fix_round` (and
   `escalate_implementer`), call the decision before the budget check. When the budget is spent, record `next_step` without switching
   (a `record_only` flag on `lanes.rotate_worker`) and call `end_ladder` for `split`/`park`. Also make `ladder.reached_lane` return a
   "split" sentinel when every lane on the record has failed, never "" (that means "first rung").
2. **"Strong is down" must wait, not send the round to the lane that just failed.** `rotate_worker` answers `stay, current` when
   `next_step` gives `lane ""`, and `auto_fix_round` then delivers the round on `code`. That contradicts `MODEL_FAIL_LIMIT = 1`, the
   note's §3 ("the round stays") and the escalation task's status ("keeps the round where it is"). It also spends budget round 1, which
   leads into item 1. Fix: `rotate_worker` returns a new status `wait` when `step["lane"] == ""` and `current` has already failed. Then
   `auto_fix_round` returns False with no owner text. `sweeps.stale_changes_candidates` already retries `review_rounds == 0` hourly, which
   is exactly the R1 case. Widen its filter to also take `ladder_state.lane == ""`. The test
   `test_a_small_room_whose_strong_lane_is_down_keeps_its_lane_and_its_room` asserts the wrong behaviour and must flip.
3. **pf-04 gap: a reviewer that cannot start is never retried** (`oh-telegram/goal-watch.py`, the ending loop around
   `b.start_reviewer`). Live evidence: at 09:20:05 the journal shows `рев'ю: 6fa7fc88: лейн code ...`. At 09:20:17 it shows
   `межа: кімната не стартує: лейни зайняті: 3 з 3` and then `рев'ювера не створив, питаю без нього`. The loop then asks about the merge and
   `settle`s head `f18db42f` (`settled_head`, `merge_asked: true` in the record). No later pass reviews it. `AUTO_FIX_ROUNDS_MAX` is not the
   cause: start_reviewer is not gated by the budget. Under the new ladder this stalls every strong attempt that finishes while the 3 lanes
   are full, which is common, and leaves it at `strong`. Fix: `start_reviewer` (or `review_refused`) must tell "no place now" apart from
   "refused by rule". On "no place", goal-watch `continue`s without asking about the merge and without settling.
4. **The end of the ladder is told again on every sweep.** `end_ladder` marks `ladder_state.told`. But `rotate_worker` rewrites
   `ladder_state` from `state_record` each time and drops `told`, and `auto_fix_round` leaves `review_rounds` at 0 after a split. So
   `sweep_stale_changes_verdicts` re-runs a task that was split on its first rejection every hour (own lane `strong` via `lane:` routing,
   or an outage switch onto strong), and posts a new card note each time. Fix: `stale_changes_candidates` skips rows whose
   `ladder_state.rung` is `split`/`park`. `rotate_worker` keeps `told` when the rung and the rejection count are unchanged. The test
   `test_the_end_of_the_ladder_is_told_once...` calls `end_ladder` twice but never `rotate_worker` in between, so it misses this.
5. **Sizing over-splits as written** (`split.size_signals`). On today's open tasks it marks 8 of 14 non-stage tasks large, 5 of them newly
   (kontrl-ts-16e 480, vicus-e2e-60 480, vicus-prod-47 480, pf-04 280, rig-model-04 1200). `_STEP_LINE` counts every numbered line in the
   body: evidence lists of commits (vicus-e2e-60 §"what landed") and nested sub-steps (kontrl-ts-16e "2. Для файла:"). Three clauses plus
   any second CamelCase identifier already reach 250. Fix: count the acceptance clauses, or the top-level numbered lines under a steps
   heading only, never the evidence. Then ship sizing in **shadow mode** (`estimate` logs the `size_reason` but does not set `large`) until
   about 20 dispatched tasks have both an estimate and a measured branch diff. Set the threshold from that, not from pf-04 alone (pf-04's
   261 lines were written by a strong room the review never read).
6. **Install-time handling of tasks already mid-ladder** (checked live with the new code). No open task reads `split`/`park` today.
   - pf-04 reads `strong` and its strong head `f18db42f` was never reviewed. After install nothing reviews it (item 3), so start a reviewer
     on 6fa7fc88 by hand, or clear its `settled_head`.
   - kontrl e2e-61-s0 (66c898ba) is a stage on `reasoning` with `reasoning` failed. Its next rejection goes to strong, then park. That is
     correct.

## Optional

- **Strong-rung timeout (Q3).** The timeout does reach the room's client: `switch_profile`, `provision_room` and `canvas_agent_settings` all
  send `timeout` in the `switch_llm`/create body, and the heir path goes through `switch_and_verify`. But the gateway's `model_info.adapt`
  has **no `p95`, only `p90`**, and the slowest strong head is 142.8 s. That gives 1.5 × 142.8 = 214, clamped to 270, the same value as
  today, so the owner's "longer timeout" is a no-op. The real risk is the gateway chain: strong links have per-call timeouts of 120-240 s,
  and two slow links already pass 270 s on the client. Suggested rule: `want = margin × max(slowest p90, longest link timeout)`, which is
  360 s today. Compute `lane_timeout` once per switch (`_rung_tag` and `sdk_llm_patience` call it separately and can straddle the 60 s
  cache). Round it to 30 s steps so `usage_id` does not change with every new measurement.
- `ladder.state_of` labels approved rooms `split` on the panel (7bdf6009 and f765cd20 are `review_ok`, and 7bdf6009 shows `split`). It
  also counts every review round, `ok` and void ones included, as a rejection. Return {} when `review_ok`, and count only `changes`
  entries of `review_rounds_history`.
- `is_stage` (`-s\d+(-|$)`) now also chooses park over split, so a task id like `x-s3-upload` would never be split. Anchor it to the
  splitter's real naming (`<parent>-s<N>-<slug>` with the parent file present).
- `first_rung` now overrides the agent profile's own lane (pf-04's profile was `plan`) for every task room. That matches the owner's intent.
  Say so in the note.

## Policy fit: last-chance / pay-as-you-go (Q2)

Keep the removal from the automatic ladder. The owner's binding 2026-10-12 order is code → strong → split → park, and it is the newer
decision. Putting a money rung between strong and split would contradict it. The 2026-10-11 rules (metered providers only in `last-chance`
within `usd_day`; the purse stays in `last-chance` after its ration) say where money may be spent, not that rooms must reach it
automatically. The purse also still reaches rooms as the `strong` lane's tail (`strong_last`). Two follow-ups:
(a) Ask the owner one question: should a STAGE whose ladder ended get ONE `last-chance` attempt within `usd_day` before it is parked? That is
the only place a "last hope" rung fits the new order. Until the owner answers, `last-chance` has no automatic consumer: `usd_day` and the
panel's "last chance" queue are unused by rooms.
(b) Factual errors left behind: `review-server` `agent_lanes` ("only the ladder's last rung spends it") and `room_key_action` ("the
pay-as-you-go lane is the ladder's") describe a path that no longer exists. `dispatch.switch_profile`'s last-chance branch and
`rung_key_for` are now reachable only through `provision_room(lane="last-chance")`. Either name that explicit switch in the docstrings, or
delete the branch (owner's "a replacement deletes what it replaces").

## Tests (Q6)

Nothing important is weakened. The deleted tests cover deleted functions (`free_rungs_failed`, `rung_label`, `last_rung`). Gaps that should
be closed with the changes above:
- the ladder against the fix budget: strong in round 2, then rejected, must end in `split`;
- `rotate_worker` followed by `end_ladder`, twice, must tell the end once;
- the reviewer start refused for "no place" must be retried;
- a `rung_timeout` fixture in today's live shape (`p90` only, link `timeout` 240), instead of the `p95` fixtures that never occur;
- sizing against a real task file with an evidence list.

The hygiene test lost its `"switch_failed" not in history` assertion; that is minor.

## Factual errors in the design note

- §2 pf-04: the strong round was not left unjudged because of `AUTO_FIX_ROUNDS_MAX`. Its reviewer could not start (lanes 3 of 3), and
  goal-watch asked about the merge and settled the head (item 3).
- §3 "lane "" - the round stays": the round is sent on the current, already-failed lane (item 2).
- §4 "p95 ... which `model-plan --adapt` writes": it writes `p90` only. "A lane with p95 = 300 s gets 450 s" never happens on today's
  data, where the result is 270.
- §6 "foundation-i18n-15 (`strong` failed) reads `split`": `parked.ladder_end` reads "" because its newest reviewed room 7bdf6009 was
  approved (`review_ok: true`). Only the panel's per-room view says `split`.
