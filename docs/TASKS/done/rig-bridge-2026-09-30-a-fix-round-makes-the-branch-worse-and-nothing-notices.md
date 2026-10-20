---
id: rig-bridge-2026-09-30-a-fix-round-makes-the-branch-worse-and-nothing-notices
project: free-llm
source: owner
severity: important
evidence:
  - "Owner, 2026-09-30: 'what do we do with the loops and the worsening on every cycle? Would clean cycles with a
    context compressed by a smart model make sense? And the model clearly has to switch between runs (or at least
    every 2 runs).'"
  - "Room 8d7a5ef7 (vicus-prod-47): 5 review rounds, the worker was gpt-oss-20b on the reasoning lane every
    round. The '2/2 on the stronger reasoning level' escalation was the same lane with the same models. Each
    round brought NEW defects: round 2 deleted test files, round 3 used a non-existent enum case, round 4
    introduced an absent library and deleted unrelated enums. Failed tests went 0 -> 6 -> 7 -> 12 and every
    round continued from the worse commit. The room's own outcome said 'no modifications were needed, 305
    passed'."
  - "Stronger free lanes exist and were never tried: nemotron-ultra-nim (nemotron-3-ultra-550b), oss-groq
    (gpt-oss-120b), gemini; smart-reserve and OpenCode are the paid reserve."
acceptance: "Split into stages; each stage is a finished working slice, in this order.
  s1 (rules, no LLM): after every fix round, compare the measured run and the diff with the best earlier round.
  Worse = more failed tests, or new deleted test files, or files outside the task's scope. A worse round is
  reset to the best round's commit (checkpoint tag, never a force-push of anything else) and the round counts as
  failed. The room card shows 'round N was worse: reset to round M'.
  s2 (rules): before review, a deleted or emptied test file, or a new dependency not in the lock file, is a
  blocker found by the rig itself; the worker gets it without spending a review round.
  s3 (rotation): the worker model changes every 2 failed rounds along a ladder per lane (free first, ordered by
  the per-deployment outcome data, then the paid reserve as the last step), and a model never gets the same task
  after it failed it twice. The first rung is chosen by task difficulty (files and lines in scope, project, the per-deployment outcome rate for similar tasks), not always the cheapest: the idea behind OpenRouter jev-router, done in-house on our own data; low confidence -> a safe default rung. The ladder and each switch are recorded in the goal record and in room-failures.
  s4 (clean rounds): a new round starts in a fresh room from the best checkpoint, briefed by a handover note
  written in one completion on a strong gateway lane (a model_name with its own fallback chain, never a pinned model, so limits and cooldowns move it to the next deployment) (task, what was tried, which review findings are still open, a
  'do not' list such as 'do not delete tests', 'do not touch files X'), at most ~2k tokens. It reuses the
  existing handover (heir continues the task branch, confirmed before the predecessor stops).
  Stop rule for all: no improvement in 2 consecutive rounds, or 4 rounds total -> stop, mark the task 'wants a
  split or a person' with the best checkpoint kept. Each stage is proven by tests with a fixture like 8d7a5ef7."
generated_by: owner
proposed_on: 2026-09-30
---

# A fix round makes the branch worse and nothing notices

Today every fix round continues from where the last one stopped, with the same model and a context that
keeps growing. A weak model that broke something in round 2 keeps building on the break. Stages s1 and s2 are
cheap rules that stop the damage. Stages s3 and s4 change who works the next round and with what context.

## Outcome (s1, s2 installed; s3 and s4 written and tested on LXC 109, install pending; all four stages done)

### s4 (clean rounds) - repo side done, install pending
- Trigger (`rigcore.handover.clean_round_reason`): a fix round is clean when the room's event count
  (`handover.event_total`, the ceiling handover's own measure, now shared by `maybe_auto_handover`) is at least
  `CLEAN_ROUND_EVENTS` (default `HANDOVER_EVENTS // 2` = 600), or when `lanes.rotate_worker` just answered
  `switched` (a new model does not inherit the old transcript, whatever the room's size). `CLEAN_ROUNDS_OFF=1`
  disables it. Called from `reviewer.auto_fix_round` and `escalate_implementer` through the hook
  `common.hooks.request_clean_round` (the reviewer is one level below handover); nothing registered, a refused
  handover or any exception means the findings go to the same room exactly as before - a clean round never
  blocks the round.
- Heir: the ceiling handover's steps 1-4 are now `handover._hand_over` (moved out of `maybe_auto_handover`,
  behaviour unchanged; its tests pass): heir created with `keep_native_branch`, confirmed by the canvas before
  the predecessor stops, worktree released and verified, heir on the task branch. New optional inputs: `carry`
  (goal-record fields for the heir: objective, branch, `auto_fix_rounds`, ladder, `round_snapshots`,
  `round_regressions`, review history, `clean_rounds`), `heir_lane` (switched to and verified before the heir
  starts: the s3 target lane, else the lane the room was on) and `notice`. The heir gets its own
  `refs/rig/best/<heir>` at the same commit (`gate.rounds.copy_checkpoint`). The branch head is the best or
  latest not-worse round, since a worse round is already reset by s1 before review.
- Note (`rigcore/common/handover_note.py`, pure): ONE completion on `strong` (`lanes.strong_rung`: `strong`,
  else the legacy `reasoning` lane; a lane name with its own fallback chain, never a pinned model),
  `max_tokens` 700. Facts are never the model's: task, open findings (plus a failing validate) and the round
  history are copied from the goal record; the model only returns JSON `tried` and `do_not` lines. A line that
  names a file not on the branch (`gate.rounds.paths_on_branch`, one `git ls-tree` round trip) is dropped; if
  the branch cannot be read every line naming a file is dropped. Three standing do-not lines (tests, scope,
  lock file) are always present. Hard cap 2000 tokens (8000 characters, section budgets, branch line always
  kept). Completion failure or unusable JSON gives the rule note: task + open findings + `round_regressions`
  + round measurements + standing do-nots.
- Record: `clean_rounds` [{at, reason context|lane_switch, from, to, events, note model|rules, note_tokens,
  dropped, note_lane, checkpoint, worker_lane}] on both the predecessor's and the heir's goal record; the card
  gets one note. `room-failures` record v4 carries `clean_rounds` (fingerprint and digest excerpt too). The
  change to `room-failures` rides in the s3 patch script (`rig/.a-failed-round-moves-the-worker-along-a-ladder.py`,
  not yet installed, so one install covers both), which now produces the v4 file.
- Tests: `tests/test_clean_rounds.py` (21, tier 1, LXC 109 slot `clean-rounds`), fixture shaped like 8d7a5ef7.
  Tier 1 there: pytest PASS (1641 passed, 4 skipped), node 28 passed.
- Limits: the note's quality is not measured on live rooms; the first live clean round should be read
  (`clean_rounds` in the goal record, the heir's first message). The heir's review counters carry over but
  its `review_head`/verdict start empty, so the next review runs fresh. Not ported to free-llm-core.

### s3 (rotation) - repo side done, install pending
- Ladder rules: `rigcore/common/ladder.py` (pure, HOST_SAFE). Stateful part: `rigcore.lanes.rotate_worker`
  (uses `switch_and_verify`), called by `reviewer.auto_fix_round` and `escalate_implementer` instead of
  `escalation_lane()`. Rule: `rounds + 1` rounds have failed (the room's first attempt counts); the lane changes
  every 2 failed rounds along own lane -> `strong` -> `plan-paid` (last); failures are credited to the lane
  the room was on; a lane with 2 failures on the task is never chosen again; nothing usable left ->
  no round is sent (`exhausted`). Without `strong` on the gateway the old `reasoning` lane fills its rung.
  With `AUTO_FIX_ROUNDS_MAX` 2 plus the one escalated round, a room reaches `strong` at its 2nd failure and
  `plan-paid` only if the budget is raised.
- Goal record: `model_ladder` {own, lanes, why}, `model_failures`, `model_attributed`, `model_switches`
  [{at, failed_rounds, from, to, model_after, why}]. `room-failures` records `model_ladder` and
  `model_switches` (record v3) and shows the lane hops in the digest excerpt.
- First rung: review-server `first_rung_lane()` (rule in `ladder.first_rung`): `strong` when the task file
  declares `size|scope|difficulty` large/big/xl/huge/hard/high, names 4 or more source files, or states 800 or
  more lines; no signal = default lane. Only when the gateway lists `strong`; `FIRST_RUNG_OFF=1` disables it;
  the action log line `first rung` says what was chosen and why.
- Gateway: `tiers.strong` in providers.yaml (request_tokens 70000, agentic, min_quality 70, free only,
  `exclude_providers: [cloudflare, opencode-go]`, `admit: [nemotron-3-ultra-550b-a55b]`), model-plan keys
  `exclude_providers`/`admit`, `strong` in AGENT_TIERS and model-refusals TIERS, `strong` in `CANVAS_LANES`.
  Dry planning on 104 (scratch copy, live policy + these hunks): qwen3.8-27b:free, glm-5.3 (nim),
  nemotron-3-ultra:free, nemotron-3-super (nim), nemotron-3-super:free, kimi-k3 (nim); gpt-oss-120b is out
  by its own 7000 request cap, cloudflare and opencode-go out by policy. Ultra is index-weak (agentic 20.7),
  so it can only sit in the tail.
- Install: patch script `rig/.a-failed-round-moves-the-worker-along-a-ladder.py` (+ `rigcore` install); tests
  `tests/test_worker_ladder.py`. Not ported to free-llm-core yet.

- Module: `devtools-stacks/rig-core/rigcore/gate/rounds.py` (no LLM). Wiring: `goal-watch.py` calls
  `b.round_regression_check(cid)` right after the room's own test run, and `b.pre_review_gate(cid)` right
  before `b.start_reviewer`; `bridge.py` re-exports the module and `moves.json` names its functions.
- s1: each new branch head is recorded in `round_snapshots` (failed tests, files over the base, deleted
  tests). A round is worse when it has more failed tests than the best earlier round, newly deleted or
  emptied test files, or files outside scope (best round's files + paths named in the task text and open
  findings; lock files never count). A worse round is reset (`git reset --hard`) to the best round's commit
  inside the room's own worktree, only if the worktree stands on the room's branch and the best commit is an
  ancestor; nothing is pushed. Checkpoint ref `refs/rig/best/<cid>` follows the best commit. The event is
  appended to `round_regressions`; the room gets a message (costs one `auto_fix_rounds` while budget lasts);
  the card gets `round_regression` and a note "коло N гірше: повернуто до кола M".
- s2: deleted or emptied test files (always a blocker) and a package added to composer.json / package.json
  that no lock file of the branch names (composer.lock, package-lock.json, pnpm-lock.yaml, yarn.lock) go to
  the worker once per head and show on the card as `prereview`; no reviewer is started.
- Limits: only the first project of a multi-project task is judged; the 8d7a5ef7 goal record had already
  been retired, so the test fixture (`tests/fixtures/round_regression_8d7a5ef7.json`) is rebuilt from the
  measurements in this file; the buttons that call `start_reviewer` directly (panel, Telegram) are not gated,
  only the overseer's ending pass.
- Tests: `tests/test_gate_rounds.py` (11), tier 1 on LXC 109 slot `fix-rounds`.
