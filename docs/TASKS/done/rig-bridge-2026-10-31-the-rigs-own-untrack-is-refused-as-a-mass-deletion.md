---
id: rig-bridge-2026-10-31-the-rigs-own-untrack-is-refused-as-a-mass-deletion
project: free-llm-studio
source: measurement
severity: important
depends_on: []
evidence:
  - "Room cdec7488 / ac0af175 (components/pie-js, pie-js-untrack-example-bundles): the owner's merge on 2026-10-28 21:56:53 was refused by the
    hygiene gate 'у гілці сміття (1): масове видалення: 1'. The rig's commit had taken the 7 newly ignored bundles out of the index
    (`git.untrack_newly_ignored_cmd`, rig-bridge-2026-10-27-a-room-cannot-untrack-a-newly-ignored-file) and `gate.hygiene` counted that as a
    deletion outside the work: two rig rules contradicted each other."
  - "Owner decision (b), 2026-10-27: files outside the task are shown on the merge card and block only AUTO-merge, never the owner's own merge.
    The hygiene refusal was `mergecode.OTHER`, so the owner's press was refused by it too."
acceptance: "An index removal of a file whose matching ignore rule the branch added is not a mass deletion (the same predicate as the rig's
  commit); a real mass deletion still is; a hygiene refusal names its files and the owner's merge press accepts them for that head, never the
  automatic merge. tests/test_untracked_on_purpose_is_not_a_mass_deletion_2026_10_31.py (real git) and tests/test_a_refused_action_stays_on_its_card_2026_10_31.py on CT 109."
generated_by: operator
proposed_on: 2026-10-31
done_on: 2026-10-31
---

# The rig's own untrack is refused as a mass deletion; files outside the task block the owner's merge

## Fix
- `git.NEWLY_IGNORED_FN`: the shell functions `rig_newly_ignored` (paths whose matching ignore rule is a `.gitignore` line the merge-base
  lacks) and `rig_ref_ignores` (a branch's `.gitignore` blobs in a scratch dir). `untrack_newly_ignored_cmd` uses it on the room's tree;
  `gate.hygiene.hygiene_scan_project` uses it on the branch's deletions (`===NEWIGN===`), and such a path is `UNTRACKED_ON_PURPOSE`, never
  counted as deleted.
- `mergecode.OUTSIDE` (in `OWNER_DECIDES`): the merge gate's hygiene refusals carry it; `hygiene_gate`'s sentence names the files (up to 6);
  `policy.owner_merge_allowed` records `hygiene_accepted_head` on an owner's press (panel, Telegram), and `hygiene_gate` lets that head through.
  Auto-merge still stops on it and the task is the owner's card (`refusal.REFUSAL_TABLE`, "owner's call").

## After shipping (operator)
Re-press merge on cdec7488's card (pie-js-untrack-example-bundles): the gate is re-measured on the next pass (`hygiene_head`) and no longer
counts the bundles; if anything else outside the task remains, the card names it and the press merges it.
