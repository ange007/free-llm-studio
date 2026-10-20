---
id: rig-bridge-2026-09-23-the-reviewer-is-told-to-diff-against-master
project: free-llm
source: measurement
severity: minor
evidence:
  - "bridge.py REVIEWER_BRIEF (read 2026-09-23 after a-room-is-cut-from-the-working-branch): 'The canonical
    directory /workspace/<project> stands on master', 'git diff master..%(branch)s', 'git log
    master..%(branch)s', 'check with git diff master..branch'. components/pie-js has no master (future is
    its working branch, main a week behind); vue-edit-form-inputs, vue-image-crop, libs/@foundation and
    free-llm have main. A reviewer of those rooms is handed a command that answers 'unknown revision'."
  - "The bridge's own measuring now uses the project's working branch (base_branch_cmd / base_branch_name),
    so the reviewer and the merge card disagree about what the branch is compared with. Same literal in
    the conflict-resolution messages ('Злито в master ...', 'натисни «злити в master»') and in goal-watch's
    'злито в master' lines."
acceptance: "REVIEWER_BRIEF and the merge/conflict messages name the branch base_branch_name() returns; a
  review of a pie-js room shows 'git diff future..<branch>' in its brief."
generated_by: measurement
proposed_on: 2026-09-23
---

# The reviewer is told to diff against master

The merge target became the project's working branch; the reviewer's brief and a few messages still
spell `master`.

## Closed 2026-09-23 - `rig/.a-room-ends-with-a-card-the-owner-can-open.py`

`REVIEWER_BRIEF` takes `%(base)s`, and `start_reviewer` fills it with `base_branch_name()` of the room's
first project (and adds a line naming each project's own target when they differ). The merge, /merge,
conflict-resolution, park and conflict-apply messages name `merge_target(projects)`; goal-watch's two
disabled "злито в master" lines too.

Measured on LXC 109 with the installed bridge.py: the brief rendered for components/pie-js and branch
`task/components-pie-js-pie-js-15-a-placed-object-is-902c23b8` says "merged into future", "(`future`,
say)", "stands on future", "`git diff future..task/components-pie-js-pie-js-15-a-placed-object-is-902c23b8`,
`git log future..…`", "already existed in future", and contains the word `master` 0 times. The re-sent
cards say `Ціль злиття: future` (pie-js 902c23b8, 0c6429f5) and `Ціль злиття: master` (vicus decbf9ea,
poster-gen pilot). No pie-js reviewer has been started since the install, so the brief has been read back
rendered, not from a live reviewer's conversation.
