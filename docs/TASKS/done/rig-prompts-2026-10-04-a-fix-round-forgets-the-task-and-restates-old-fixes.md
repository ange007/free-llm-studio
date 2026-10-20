---
id: rig-prompts-2026-10-04-a-fix-round-forgets-the-task-and-restates-old-fixes
project: free-llm
source: independent-review
severity: major
depends_on: []
evidence:
  - "bridge.py:5291-5320 (take_reviews): every fix round sets objective = previous objective + '---' +
    review_changes_requested + the fix text + review_order_instruction, saves it, and re-sets it as the canvas
    goal (set_goal, 30 iterations). Nothing ever removes an earlier block."
  - "review-server's panel dispatch never writes the brief into the goal record, so the previous objective of a
    panel room is empty. All 54 goal records on 109 whose objective holds review-fix text start with '---'
    (no task text before it); 4 of 54 contain the task id at all."
  - "Stacked blocks per record: median 4, p90 7, max 8; objective length median 2,856 chars, p90 8,201, max
    22,821. Heir d994f9b3 (poster-gen-01) carries the identical hygiene block four times."
  - "The same field feeds three more texts: the hand-over heir's first message (handover.py:512-520,
    objective + handover_previous_grown), the clean-round note (handover_note.render_note '## Задача' and
    build_prompt 'TASK:', handover.py:849-875), and unclosed_items_note (goal-watch.py:819). So a clean round on
    a strong lane writes its note from review boilerplate, and the heir never sees the task file, FILES or
    DONE WHEN."
  - "review_fix_instruction ('Fix it point by point and say when it's done') and review_order_instruction ('first
    a reply to each point ..., then a run, then a report') give two different orders in one message."
acceptance: "(1) After the change, every fix-round goal and every clean-round or hand-over first message starts
  with `TASK <id>`, names the task file and DONE WHEN, and holds only the current round's findings (a tier-1 test
  renders round 3 of a record with two earlier rounds and finds neither earlier block); (2) on 109, over the next
  10 fix rounds, objective length is at most 3,000 chars and 0 records start with '---'; (3) the
  rejection-then-ok rate after the change is reported against the baseline 5 of 81."
generated_by: independent-review
proposed_on: 2026-10-04
---

# A fix round forgets the task and restates old fixes

## Why

A room in its third fix round is told four rounds of demands at once, some already fixed, and never what the task is. A weak model cannot tell the open demands from the closed ones. The clean round, built to give a fresh model a short, true note, copies the same stack as its "task".

## Stages (one slice)

- **Record the task at dispatch.** `review-server` writes `task`, `taskfile`, `check`/`acceptance` and `files` into the goal record when it sends the brief. Store the facts the brief was rendered from, not the brief text.
- **Replace, never append.** `take_reviews` builds the goal from those facts plus this round only (`docs/research/2026-10-04-model-instructions-by-role.md` R9). One order line: fix, run DONE WHEN, then call the outcome tool. Keep the earlier rounds in `review_rounds_history`, where they already are.
- **One source for every successor text.** `handover_note.build_prompt`, `render_note`, `maybe_auto_handover` and `unclosed_items_note` take the same task block (R10), not `objective`.
- **Migration.** Records whose objective starts with `---` get their task block from the `task` tag or the branch (`backfill_task_from_branch`).

## Out of scope

- The wording of the hygiene and pre-review lines: `rig-prompts-2026-10-04-fix-texts-order-git-writes-the-hook-refuses`.
- Which profile the heir runs on: `rig-prompts-2026-10-04-bridge-made-rooms-skip-the-worker-and-reviewer-profiles`.
- The token cost of a fix round: `rig-canvas-2026-09-29-a-room-resends-sixteen-million-tokens-per-fix-round`.

## Outcome (2026-10-04): built and tested, not installed

Moved to `done/` on the owner's instruction ("fix everything properly"); acceptance (1) is met by tests, (2) and
(3) count fix rounds after the install below and are still open.

**What changed.**
- `rigcore/common/prompts.py` (new, HOST_SAFE): one renderer for the task block (`TASK <id>: <title>. Task file:
  <path>.` / DONE WHEN as ServerKit calls / `FILES:` / `Plan file: docs/plans/PLAN-<task>.md.`), the fix-round
  goal (R9: block, `Round n of m. Fix these, nothing else:`, this round's numbered items, one order line), and
  the fix lines for hygiene, pre-review and a refused `done`.
- `rigcore/gate/check.py` `task_facts`/`room_facts`/`task_block_for`: the task file is read once from the
  working branch (the same reader as the check gate) and kept on the record as `task_facts`. No review-server
  write into the bridge's records was needed: the panel room's `task` tag is enough, and a record with no
  task (old fix rounds) finds it through its `task/<project>-<task>-<cid8>` branch (migration).
- `reviewer.fix_round_objective` + `bridge.take_reviews`: the goal is replaced each round, never appended;
  `objective`, `task_block`, `fix_goals` and (once) the chat room's own `task_text` are saved. `review_text` is
  now numbered items only; `review_fix_note` is one line per open finding, no reviewer prose.
- Successor texts start from the task block: `maybe_auto_handover` (heir), `build_clean_note`/`render_note`/
  `build_prompt` (clean round, English now: R10), `clean_round`'s carried `objective`, `unclosed_items_note`
  in bridge.py and goal-watch.py (`records.task_objective`, which cuts stacked blocks off old records). A
  heir's DONE WHEN names `@WORKTREE@`, which `start_conversation` fills with the heir's own key.
- The fix goal counts as the cycle's model-facing message (`room.mark_spoken`).

**Size.** The fix goal for a 3-round record in the test: about 700 chars, task first, round 3 only (was: 4
stacked rounds median, max 22,821 chars, no task).

**Tests** (tier 1 on 109, slot `prompts`, 2,068 passed / 18 skipped; tier 2 32 passed):
`tests/test_a_fix_round_states_the_task_and_this_round_only.py` (8): round 3 holds neither earlier round and
starts with `TASK vicus-prod-47`, rounds replace each other, migration through the branch, a chat task keeps its
own text, panel line comments are numbered, the round blocks a same-cycle hint, successor texts and the
unclosed-items goal use the block, the heir slot is filled. On the pre-fix code (`e659e6e` (archive: «docs: model instructions by role - inventory, contradictions with…») + these tests):
8 of 8 fail.

**Install, in this order** (on 109, from a checkout of the merged branch):
1. `devtools-stacks/rig-core/install --ref <the merge sha on origin/main>` (rigcore first: bridge.py calls
   `fix_round_objective`, `minors_fix_note`, `build_fix_note`, `mark_spoken`, `spoke_recently`, `is_panel_room`,
   `task_objective`; review-server's import of `rigcore.common.prompts` is guarded).
2. `python3 rig/.rig-prompts-2026-10-04-devtools.py` (check: 11 files, every line `[ ? ]`, rc 0; checked
   against the live files on 2026-10-04, no drift), then the same with `--apply`. It patches bridge.py (in
   place), goal-watch.py, review-server, canvas-worker-profiles, serverkit-mcp/server.py, the skill template,
   worker-suffix.md, worker-tool-profiles.json and the three hooks.
3. `/usr/local/bin/canvas-worker-profiles --check`, then without `--check`: writes `reviewer` and `resolver`
   (new) and the three worker profiles (new tools, new suffix); every profile must print `materializes`.
4. `/usr/local/bin/oh-workspace-skill` (renders the 46-rule skill).
5. `docker restart oh-telegram` and check `docker logs --since 2m oh-telegram`; `systemctl restart goal-watch
   review-server`; `cd /opt/stacks/serverkit-mcp && docker compose up -d --build` with no room in a ServerKit
   call (the `run_npm_script` description lists `typecheck`).
6. Parity: `md5sum` of every file the script names against the repo; `rig-ops deploy_parity`.

**To close:** over the next 10 fix rounds, `objective` length <= 3,000 chars and no record starting with `---`
(`jq -r .objective run-snapshots/*.goal.json`), and rejection-then-ok against the 5 of 81 baseline.
