---
name: rig-room-analysis
description: Analyse free-llm rooms (OpenHands canvas conversations working a task) - where each stands, why it did or did not finish, what it spent its steps on, and what to do with it (merge, send findings back, continue, requeue, delete). Use when asked about the state of rooms, reviews, stuck or failed tasks, or "why are rooms not finishing".
---

# Room analysis

## 1. The fleet view
`rooms()` (rig-ops) or `GET /api/dash/rooms` on 109. For each room, read these fields:
- `status`: running / idle / paused / stuck / finished / error.
- `verdict`, `merge_ok`, `merge_why`: `merge_why` is the gate's own sentence, and the fastest answer to
  "why does it not merge".
- `fail_code` / `fail_detail`, for example `MaxIterationsReached`.
- `calls`, `prompt_tokens`, `duration_s`, `updated`.
- `review_of` (it is a reviewer) and `parent`.

Group them yourself by project and task. One task can have several rooms: attempts, a reviewer room,
fix rounds.

## 2. `merge_why` taxonomy, and the action for each

| merge_why says | meaning | action |
|---|---|---|
| (merge_ok true) | green run, reviewer ok, merge-tree clean | merge (`room_action merge`) - main tree must be clean or CR-only dirty |
| "рев'ю просило правки (кіл: N)" | reviewer verdict `changes` | the automatic fix loop sends findings back (max 2 rounds); after that `fix` from the card, or `overrule` if the findings are wrong |
| "рев'ю завершилось без вердикту" | reviewer said nothing | press `reviewer` to run it again; check the reviewer room ended in `error` |
| "зеленого прогону не зафіксовано" | the gate never measured | see why in goal `test_unmeasured`; library without test script now falls back to build/syntax |
| "останній прогін червоний" | tests failed | `fix`; read `test_fail_excerpt` in the goal record |
| "не зібралось" (preview) | the demo build failed on this head | a defect in the branch, not transient - send it back |

## 3. One room in depth
`room(cid)` gives the row, the goal record, the card, the tree health and the last events. By hand, the
events are in `/root/.openhands-canvas/agent-canvas/conversations/<cid without dashes>/events/` on 109.
Read them in mtime order and classify:
- **Tool mix.** Count `view`/`cat` against edits against test runs. In a 2026-09-27 sample, 13.5–52% of
  actions were re-reading files already read.
- **Loops.** The same command 3+ times with the same error.
- **Environment failures.** "Bus error (core dumped)", a missing directory, "not a git repository".
  These are not the model's fault; stop the room and fix the environment (`rig-triage`).
- **Refusals.** An empty or refusing model answer, repeated on the same model (seen on auth/payment code).
- **Context.** A single huge tool observation spiking the prompt past the window.

Also check the tree itself: `git -C <worktree> rev-parse HEAD` must work and `.git` must be a file. If
it is not, the work may be uncommitted and lost to git. Tar the tree (without node_modules) before
touching it.

## 4. Actions and their consequences
- `continue`: for MaxIterationsReached. A new run gets a fresh step budget; it cannot add exactly +N.
  Useless if the environment is broken.
- `requeue`: the room goes, the task goes back to the queue, and the project is released.
- `abandon` / `delete`: the room goes, and the branch stays.
- `merge` / `park` / `fix` / `overrule` go through `/api/decide`. Poll `/api/decide/result` until its
  `result.id` changes.
- Deleting a room or discarding a branch loses work. Check the branch (`git rev-list --count
  <target>..<branch>`) and ask the owner when unsure.

## 5. Report
Give a per-room line: task, state, the one reason it waits, the recommended action. Then the fleet-level
causes, ranked by rooms lost, with numbers. Every systemic cause becomes a task file.
