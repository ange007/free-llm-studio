---
id: rig-split-2026-10-31-stage-paths-must-exist-and-tests-sit-where-the-runner-collects
project: free-llm-studio
status: proposed
priority: P1
evidence:
  - "pie-js stages named packages/element/src/pie-editor/pie-editor.ts and .../pie-editor/editor.ts (absent; the element is packages/element/src/pie-editor.ts): dark-theme s2 burned 263 actions before the scout called it a contradiction"
  - "pie-js-multi-page s8, s8-s1, s8-s2 passed the door with test/e2e/multi-page.test.ts (no such dir; playwright testDir packages/element/e2e)"
  - "split-person parks: snapping x5 and efi-code-structure-helpers x4 (invented path, uncollected spec, answer cut off); pie-js-remove-source-text-assertion-tests acceptance named the rig's docs/OPERATOR.md, room d80efeac ended blocked"
  - "Partly in branch splitter-works (2026-10-31): step-length normalization and 'one stage means whole'."
acceptance: "(1) taskready refuses a files: entry that is not new_files and does not exist, and a new e2e spec outside the playwright testDir/testMatch; (2) the splitter's prompt gets git ls-files of the directories the task names; (3) taskready refuses an acceptance or files that name another project's repository"
---

# A stage's paths exist, and its tests sit where the runner collects
