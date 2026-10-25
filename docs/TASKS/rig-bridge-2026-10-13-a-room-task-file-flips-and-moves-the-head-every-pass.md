---
status: open
project: free-llm-studio
area: goal-watch
filed: 2026-10-13
severity: major
---

# A room's task file flips between two places and moves the branch head on every pass

## Measured (2026-10-13, CT 109, found while measuring the goal-watch pass)

- In the vicus rooms `94209042` and `1e1a45d4` every pass makes a bridge commit ("робота агента: TASK...", 1-2 files) that
  reverses the previous one: `docs/TASKS/done/vicus-e2e-60-...md` is deleted and re-added, and the stage file
  `docs/TASKS/vicus-e2e-60-...-s1-verify-e2e-baseline.md` rewritten back and forth (`git log` in
  `/mnt/mega/.worktrees/94209042-.../vicus`: 3a272a5, c412b19, fbe6b05, bbc346c, 1b4fc01, a942c06, 396817f, bb015c8, one
  every 12 to 15 minutes, each a mirror of the one before; the tree shows a staged delete of the `done/` file).
- Each new head makes every head-keyed measurement miss: in 24 h the room ran its test gate 30 times and its task check 30
  times, each on a different head (`check_history`: twelve different heads in twelve passes). All red or green exactly as
  before. The same shape shows in the @foundation and pie-js rooms (55, 55 and 56 measurements in 24 h).
- It also keeps `settled_head` from holding, so the room is walked fully on every pass.

## Wanted

- Find who moves the file back and forth (two writers with different ideas of where a finished stage belongs: the room's
  agent, the bridge's task-file mover, or MEGA syncing the worktree under `/mnt/mega`) and make one of them stop.
- A commit that only restores the previous commit's tree must not be made (compare the tree to the branch head's tree before
  committing).

## Acceptance

- Over 24 h a room whose work did not change keeps one head: its `check_history` and `test_history` grow by one entry per
  real change, not one per pass.
