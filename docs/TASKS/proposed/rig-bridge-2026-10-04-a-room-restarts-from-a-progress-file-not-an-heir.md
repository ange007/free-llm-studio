---
id: rig-bridge-2026-10-04-a-room-restarts-from-a-progress-file-not-an-heir
project: free-llm-studio
source: research
severity: high
evidence:
  - "WRN 2026-10-04: 4 of 13 rooms had a broken or missing worktree under a live room (own git init, dangling .git pointer, empty dir); heir rooms 4e0d1e92, 262ab040, d26bb8f8 inherited carried-over history and produced no new commit; a fix round was sent into a tree with no checkout (000fce89)."
  - "rigcore/handover.py is 980 lines (_hand_over, _burn, _drop_heir, abandon_heir, _restore_claims, resume_hopeless, CARRY_KEYS); OR section 8 lists 'hand over plan-less rooms at the ceiling' as an open task because they never hand over."
  - "OR section 3 item 4: commit_progress_recover stopped 10 rooms at rung 3 for not committing, while a hook forbids the agent to commit; the bridge commits only at an ending."
  - "Anthropic, Effective harnesses for long-running agents: each session starts fresh, reads claude-progress.txt and git log, does ONE feature, commits clean code; state lives in files and git, not in the conversation."
  - "Ralph loop (ghuntley/how-to-ralph-wiggum): one task per fresh context, no compaction; the plan is regenerated when the run gets stuck. A single plan file shared by many agents caused merge conflicts, so keep one progress file per room."
  - "SMS 2026-10-05: stage-sized rooms of 12-60 calls finished with green checks, so a room rarely has to live long enough to need a hand-over."
depends_on:
  - rig-review-2026-10-04-converge-by-fresh-attempts-selected-by-the-check (shares the 'start a room from a base' call; may be done first or together)
acceptance: "(1) At every room ending and at the call ceiling the bridge checkpoint-commits the room's dirty tree on its own branch and writes <task>.progress.md next to the goal record: plan items done and open, the last check: output, and git log --oneline of base..HEAD; the no-commit-guard ladder (commit_progress_recover rungs 1-3) no longer asks the room to commit or stops it for not committing. (2) The next room for the same unit is dispatched by the same function that dispatches a stage, with base = the branch tip (after the checkpoint) and a brief of the stage file plus the progress file only; it carries no conversation history, no CARRY_KEYS dictionary, and takes its own fresh worktree from the checkpoint commit. (3) A room that has no PLAN*.md is handled by the same path at the ceiling. (4) Code removed: handover._hand_over, _burn, _drop_heir, abandon_heir, _restore_claims, resume_hopeless and CARRY_KEYS, plus the plan-lane auto-switch in handover.py; handover.py shrinks by at least 400 lines, or the task states which of those could not be removed and why. (5) Proof in a 109/105 slot, not locally: a room stopped at an artificially low ceiling is continued by a new room that starts from the checkpoint, reads the progress file, and reaches the stage's check: green with no checkout failure; the panel shows the two rooms as one unit's attempts."
generated_by: rig-research
proposed_on: 2026-10-04
priority: P2
estimate_h: 12
triage: "handover.py (980 lines) still the heir path; no progress.md anywhere; depends on rig-review-2026-10-04-converge-by-fresh-attempts-selected-by-the-check (2026-10-13)"
---

# A room restarts from a progress file, not from an heir

Source: `docs/research/2026-10-04-orchestration-projects-survey.md`, idea 3.

An heir is a continuation of a conversation: it carries claims, counters, a half-restored worktree and a lot of history.
Every one of those is a place where the hand-over fails, and WRN measured them failing. The long-running-agent patterns that
work (Anthropic's harness, the Ralph loop) do the opposite: they throw the conversation away and restart from files and git.
The rig now has stage-sized units with a `check:`, which is exactly what such a restart needs.

## Notes

- This is a replacement, not an addition. The acceptance criteria require the heir code to be deleted, not kept as a fallback.
- The checkpoint commit also removes the contradiction in OR section 3 item 4 (the guard demands a commit that a hook
  forbids): the bridge commits, the room never has to.
- One progress file per room. Do not let two parallel rooms edit a shared plan file.
