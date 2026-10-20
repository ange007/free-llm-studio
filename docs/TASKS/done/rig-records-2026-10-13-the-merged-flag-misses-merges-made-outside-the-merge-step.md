---
status: open
project: free-llm
area: records / merge
filed: 2026-10-13
source: docs/research/2026-10-13-independent-improvement-audit.md, "Follow-up measurements"
priority: P1
estimate_h: 3
triage: "Done by 91794cf3 (archive: «fix: one function decides merged from git, the stored flag is its…»), 14d9b70c (archive: «fix: merged_in_git needs a dated, room-specific proof, and the…») (2026-10-13), dfffd9bd (archive: «fix: mergetruth helper name collided with panel.providers»): see Triage close 2026-10-18 below (2026-10-18)"
status: done
---

# The merged flag misses merges made outside the merge step

The goal-record `merged` flag counted 2 of 9 whole tasks as merged, but git shows 5 of 9. Merges made by a person, by an operator integration branch, or by a later stage do not set it, so every merge-rate metric, including the audit's split comparison, is wrong.

Wanted: one function that decides "merged" from git: the branch head, or the task's commits, reachable from the base branch. Every report and every gate uses it, and the stored flag becomes a cache of it.

Acceptance:
- A test with a branch merged by hand is counted as merged.
- Re-run the split comparison from the audit doc through the function; it matches the git count.

## Triage close (2026-10-18)

Closed against the installed line on 2026-10-18 after checking every acceptance item against the code and its test.

Delivered by 91794cf3 (archive: «fix: one function decides merged from git, the stored flag is its…»), 14d9b70c (archive: «fix: merged_in_git needs a dated, room-specific proof, and the…») (2026-10-13), dfffd9bd (archive: «fix: mergetruth helper name collided with panel.providers»).

rigcore/common/mergetruth.py merged_in_git and is_merged; the stored flag is a cache of git. Test: tests/test_the_merged_flag_is_a_cache_of_git.py (a branch merged by hand counts as merged; the split comparison through the function matches git). The readers' migration (about 30 sites) is tracked in proposed/rig-records-2026-10-13-readers-of-merged-move-to-the-git-truth.

## Follow-up (2026-10-18, fix/merged-from-git)

The function existed but only the report-only nightly check used it. Now: it also finds cherry-pick, rebase and squash merges (patch id), keeps its answer per head (`mergetruth.merged_cached`), goal-watch writes `merged_git` each pass (`rigcore.merge.seen`), and panel rows, the dispatcher's room rows, `parked.ready_unmerged`, admission, goal-watch and `model-outcomes` read it through `mergetruth.is_merged`. Measured on CT 109: 3 of 102 records and 2 of 86 panel rows had the flag wrong, none the other way. Test: tests/test_merged_from_git_all_routes_2026_10_18.py. The remaining readers: proposed/rig-records-2026-10-13-readers-of-merged-move-to-the-git-truth.
