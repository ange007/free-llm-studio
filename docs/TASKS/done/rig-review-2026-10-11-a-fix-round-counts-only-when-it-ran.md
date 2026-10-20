---
id: rig-review-2026-10-11-a-fix-round-counts-only-when-it-ran
project: free-llm
source: measurement
severity: important
depends_on: []
evidence:
  - "docs/research/2026-10-11-why-rooms-do-not-merge.md section 1 and P3. review/reviewer.py auto_fix_round bumps the round budget (_fixbudget.bump) as soon as the hand-off is sent."
  - "Clean-round heirs e32cb818 and ac432687 were created paused, their one command was blocked by the safe-code-changes hook, and they
    sat paused 10-13 h holding the project slot. bd92c10d ran 300 calls on the strong lane and committed nothing. The next review then
    repeated the same findings and the rounds ran out."
  - "The safe-code-changes pre-tool hook also blocks the first terminal call of reviewer rooms (8ee2626b: git branch --show-current),
    although the reviewer profile carries no skills to read."
acceptance: "(1) A round is charged only when its heir ran and moved the branch head; a heir that has not started is resumed or
  released and its round refunded; (2) findings repeated against an unchanged head are not counted as a repeat; (3) reviewer rooms and
  read-only first commands are exempt from safe-code-changes; (4) no paused heir holds a project slot for more than an hour. Tests for
  each; measured: heirs with no commit and under 5 calls = 0 over 24 h."
generated_by: operator
---

# A fix round counts only when it ran

See P3 in `docs/research/2026-10-11-why-rooms-do-not-merge.md`.

## Done 2026-10-11

What changed:
- `reviewer._round_entry`: every `fix_rounds_history` entry carries the branch `head` it was sent at, its time and its `heir`.
  `reviewer.settle_fix_round` (called by `land_review_round` for every non-void round): a review that judges the head the last round
  was sent at means no commit came of it; the round is given back (`fixbudget.refund`, at most twice a task, carried to heirs) and the
  author moves up a rung (`repeat_escalations`). `land_review_round`: findings repeated against an unchanged head are not counted as
  repeats (no `repeat_of`, no escalation from them).
- `review.sweeps.check_unstarted_fix_rounds` (every 5 min from `maybe_sweep_stale_changes_verdicts`): an heir that is paused or idle,
  with no more than 4 calls and an unmoved head, is resumed once 15 min after its round was sent; still idle 15 min later it is
  deleted, its predecessor is taken back (`handed_over` cleared) and its round is not charged (only the heir's record counted it);
  the stale-verdict sweep then sends the round again.
- `skill-on-tool.py`: the `safe-code-changes` rules are not handed to a reviewer's own tree (`.worktrees/rev-*`) or to a command that
  only reads (`read_only_command`: `git branch --show-current`, `git status`, `ls`, `cat`, ...); the skill is not spent by them.
- `places.hold_hours`: an heir (record has `inherit_of`) holds a place while paused or idle for at most `HEIR_HOLD_H` = 1 h; admission,
  rig-autodispatch and review-server all read it.

Not covered: a reviewer that works in the task's own tree (not `rev-*`) is exempt only for read-only commands - the hook payload has
no profile.

Tests: `tests/test_fix_round_counts_only_when_it_ran.py`.

Measure over 24 h: heirs with no commit and under 5 calls = 0; `fix_rounds_history` entries with `no_commit` and not `refunded` are
only those past the two-refund cap; no paused heir holds a place longer than an hour.
