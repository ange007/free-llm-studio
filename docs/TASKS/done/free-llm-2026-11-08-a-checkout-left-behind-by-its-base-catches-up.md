---
id: free-llm-2026-11-08-a-checkout-left-behind-by-its-base-catches-up
severity: critical
priority: P0
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "basebranch.catch_up, asked by dispatcher.eligibility.canon_dirty_hold before it holds: a canonical tree on its declared base, with no merge/revert/cherry-pick/rebase in progress, no sparse checkout, no assume-unchanged or skip-worktree entry and a working tree equal to its index, whose index stands for an older first-parent commit of HEAD (exact tree, or a few files already as HEAD has them among many staged), and whose (HEAD, index) stood unchanged waits.CATCH_UP_SETTLE_S (600 s; kept per project in canon-catch-up.json beside the goal records), is switched with git read-tree -m -u <index tree> HEAD after a last re-read that also opens and hashes every file the switch rewrites (a cached NFS stat can hide an edit), and only when no untracked or ignored path stands where HEAD writes; a gap between passes longer than the settle time restarts the clock and a clean index forgets the record; one log line names both commits. A person staged work, a one-file revert or a staged removal stays and holds as canon_dirty. Reworked twice after independent Opus reviews: the first version (reset --hard) could overwrite untracked files and assume-unchanged edits; the second left an NFS stale-stat window; the final verdict was SAFE with changes, all made. tests/test_a_stale_checkout_catches_up_2026_11_08.py: 11 tests on real repositories; with every test of basebranch, eligibility, budgets, waits and the ratchets 436 passed on CT 109 (3 failures also red on a clean future: rig-tests-2026-11-21-three-tests-red-after-the-panel-route-move)."
source: measurement
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/dispatcher/eligibility.py, devtools-stacks/rig-core/rigcore/common/basebranch.py, tests/test_a_stale_checkout_catches_up_2026_11_08.py
check: rig/slot-test <slot> tests/test_a_stale_checkout_catches_up_2026_11_08.py
evidence:
  - "2026-11-07..08 pie-js: an agent advanced `future` by ref while the canonical checkout stood on it. The checkout kept the files of 2c5ed2a2 (03:28) while HEAD moved 63 commits on; `git status` showed ~200 staged changes that undo the batch; `canon_dirty_hold` held pie-js for ~21 h and readers of the tree's files read the old task files. It happened again at 00:41 (0f135401 -> 02436acd). Both times the index tree equalled a commit in HEAD's own history (plus one file identical to HEAD's), so `git reset --hard HEAD` lost nothing."
acceptance: "tests/test_a_stale_checkout_catches_up_2026_11_08.py: when the canonical checkout stands on its declared base, its working tree equals its index, and the index tree equals the tree of a commit in HEAD's first-parent history (or differs from it only by files whose content equals HEAD's), the dispatcher's pass resets the checkout to HEAD and logs one line naming both commits; any other staged difference (a person's work) still holds the project as `canon_dirty` and is never touched; fails before the change and passes after it."
---

# A checkout left behind by its base catches up

When the base branch moves by ref under the canonical checkout, the checkout keeps old files and looks like a staged revert of everything new.
If what it holds is only an older commit of the same branch, bring it up to date; anything else stays a person's to decide.
