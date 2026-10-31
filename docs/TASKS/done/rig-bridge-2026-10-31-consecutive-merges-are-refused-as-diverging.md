---
id: rig-bridge-2026-10-31-consecutive-merges-are-refused-as-diverging
project: free-llm-studio
source: owner
severity: major
depends_on: []
evidence:
  - "Owner, 2026-10-31: rooms do not react to actions (fix, merge ...), automerge does not work; the cards came back in the same state a couple
    of minutes later with no error visible."
  - "CT 109 reviews/ced26954-....decision.result (2026-10-31 19:23:35): state refused, 'components/vue-block-builder: не злилось (hint: Diverging
    branches can't be fast-forwarded, you need to either: git merge --no-ff ... or git rebase'. Bridge log 19:23:29 'merge: components/
    vue-block-builder ff-only не пройшов: hint: Diverging branches ...'; 9b1e9f43 had merged into the same project at 19:21:34."
  - "The same refusal on 2026-10-28 for 1b7a15f6 (21:43:08), 5737d2a7 (21:46:32), 7d25cc45 (21:50:23), f389ff8c (22:03:39)."
  - "Source: the old `_run_ff` in merge/finish.py (line 938 on installed 2f702197): `cd <root> && git merge --ff-only <final_sha>` of a
    `--no-ff` merge commit built on the base head read at the START of the merge (line 662, `git -C <canon> rev-parse <base>`)."
  - "vue-block-builder master reflog: 4f65fc2 19:21:19 (9b1e9f43's merge), 7295edb 19:23:11 'task: vbb-render-pinia-...-improvements proposed by
    the review of vbb-render-pinia-...' (review-server, panel.improvefile -> split.commit_files) - between ced26954's build (~19:23:00) and its
    fast-forward (19:23:29). vue-edit-form-inputs on 10-28: 3da27b9 'task: ...-improvements proposed' at 22:03:13, f389ff8c refused at 22:03:39."
  - "The bridge's tree lease does not exclude review-server: inside the studio-bridge container `config.projects_root()` is /mnt/mega and the
    lease file is /mnt/mega/.rig-leases/components.json (container-private); review-server's is /opt/data/projects/.rig-leases/<unit>.json."
acceptance: "Two branches cut from the same base merge one after the other, each as ONE squashed commit (one parent, subject the task id, the
  task file's move inside it, the branch head kept as refs/rig/merged/<task>/<cid8>); a base that another writer moves between the build and
  the advance (before the check, or at git's fast-forward itself) is built on again, never refused. tests/test_merge_is_one_squashed_commit_2026_10_31.py
  on CT 109 (real git)."
generated_by: operator
proposed_on: 2026-10-31
done_on: 2026-10-31
---

# Consecutive merges into one project are refused as "Diverging branches"

## Fix (owner decision (a), 2026-10-27: one squashed commit per task)
- `rigcore.merge.squash` builds the commit: a scratch worktree at the base's head as it is now, `git merge --squash <branch>`, a conflict only in
  generated paths takes the base's copy (any other is refused naming the files, the resolver / the reconcile round asked as before), the task
  file's move to `done/` staged into the same commit (`finish._task_close_move_commands(..., into=...)`), one commit: subject the task id, body
  the rooms, the branch at its head, its archive ref, the gate, and `file: <task> merged, task moved to done/`.
- `finish.advance_base` is the one advance (the merge and the resolver's patch): CAS on the ref when the base is not checked out, else
  `git merge --ff-only` after checking the base is still the build's head. A moved base answers `BASE_MOVED` and `_land_squash` builds again,
  up to `MERGE_ATTEMPTS` = 3. The old `--no-ff` build, the separate task-move commit and the two copies of the ff code are gone.
- The branch head is archived as `refs/rig/merged/<task>/<cid8>` before the branch is deleted; mirror-sync carries `refs/rig/merged`.
- Readers that looked at the close commit's subject read the body too (`panel.throughput`); `mergetruth`'s probe greps the whole message already.
- The canonical tree is the base's truth and the mirror follows it (mirror-sync): the merge does not build "from the mirror".

## Not done here
- The bridge's tree lease is container-private: `docs/TASKS/proposed/rig-bridge-2026-10-31-the-bridges-tree-lease-is-a-file-only-it-sees.md`.

## After shipping (operator)
Re-press merge for the refused owner merges (ced26954 vue-block-builder, and any of 1b7a15f6 / 5737d2a7 / 7d25cc45 / f389ff8c still open):
their branches were kept as they were; the cards now say the refusal in red until then.
