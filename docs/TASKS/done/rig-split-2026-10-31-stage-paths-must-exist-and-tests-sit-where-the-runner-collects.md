---
id: rig-split-2026-10-31-stage-paths-must-exist-and-tests-sit-where-the-runner-collects
project: free-llm-studio
status: done
outcome: "taskready.path_findings is the one rule (files_missing, check_not_collected incl. e2e outside a Playwright testDir, other_repo for files:), asked by the door and by split.validate_plan; stage files carry new_files:; the splitter mends an absent file by its unique name; the planner gets git ls-files of the named directories. tests/test_taskready_stage_paths_2026_10_31.py. Not installed."
priority: P1
evidence:
  - "pie-js stages named a pie-editor directory file and an editor file inside it (both absent; the element is the single pie-editor source file one directory up in the element package): dark-theme s2 burned 263 actions before the scout called it a contradiction"
  - "pie-js-multi-page s8, s8-s1, s8-s2 passed the door with a multi-page test file under a test/e2e directory (no such directory exists; the playwright testDir is the element package's e2e directory)"
  - "split-person parks: snapping x5 and efi-code-structure-helpers x4 (invented path, uncollected spec, answer cut off); pie-js-remove-source-text-assertion-tests acceptance named the rig's own operator handbook, room d80efeac ended blocked"
  - "Partly in branch splitter-works (2026-10-31): step-length normalization and 'one stage means whole'."
acceptance: "tests/test_taskready_stage_paths_2026_10_31.py shows (1) taskready refuses a files: entry that is not new_files and does not exist, and a new e2e spec outside the playwright testDir/testMatch; (2) the splitter's prompt gets git ls-files of the directories the task names; (3) taskready refuses an acceptance or files that name another project's repository; it fails before and passes after, and the rest of that test file stays green."
check: "tests/test_taskready_stage_paths_2026_10_31.py"
files: tests/test_taskready_stage_paths_2026_10_31.py
---

# A stage's paths exist, and its tests sit where the runner collects
