---
id: rig-merge-2026-10-25-a-reconcile-merge-the-rig-cannot-start-leaves-the-room-without-a-round
project: free-llm-studio
source: review
severity: minor
depends_on: []
evidence:
  - "Since b02640b1 (2026-10-25) the rig starts the base merge in a room's tree before a reconcile round (`gate.refresh.reconcile_branch`). When the merge reports `failed` or `skipped` (for example a tree not standing on its branch), no round goes out and the sweep asks again later. Nothing ends that wait, while the panel card still says 'the rig hands the room a reconcile round'."
  - "`git.git_commit_task`: when `git_secrets_in_staged` fires, its plain `git reset` runs on a tree whose merge the rig opened. That drops MERGE_HEAD, so the next commit is an ordinary commit carrying the base's changes, and the branch still conflicts on merge-tree."
acceptance: "A reconcile merge that cannot start for N passes (a setting) becomes the owner's card with the reason from `reconcile_branch`, and the card's text matches what happens. The secrets refusal during an open merge keeps MERGE_HEAD (`git reset -q -- <the secret paths>` or `git restore --staged`, not a whole reset), with a test on a real repository."
generated_by: operator
proposed_on: 2026-10-25
priority: P3
estimate_h: 2
---

# A reconcile merge the rig cannot start leaves the room without a round

Two edges of the reconcile change that a live room has not hit yet:
- a merge that never starts waits forever under a card that promises a round;
- a secrets refusal during an open merge silently throws the merge state away.
