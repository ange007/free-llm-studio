---
id: rig-panel-2026-10-04-stage-files-name-no-evidence-path-so-parallel-rooms-refuse
project: free-llm
source: measurement
severity: moderate
evidence:
  - "Dispatching pie-js-24-s15-s1-asset-table while one other room worked in components/pie-js (limit 2,
    parallel-safe) was refused: 'pie-js-24-s15-s1-asset-table names no evidence file path - an unknown overlap counts
    as one while ... already works in components/pie-js' (2026-10-04 03:13 UTC)."
  - "`task_evidence_paths()` reads only the `evidence:` field and the title. Stage files made by the splitter carry
    `files:` (and a `check:`), no `evidence:`, so every stage looks like an unknown overlap and a project's
    parallel limit never applies to stages."
acceptance: "`task_evidence_paths()` also reads the `files:` field; the stage above is dispatched next to a room that
  touches other files and refused next to one that touches packages/core/src/document.ts."
generated_by: owner
proposed_on: 2026-10-04
---

# Splitter stage files name their paths in `files:`, and the parallel guard does not read it

Evidence above (`review-server` `task_evidence_paths`).

## Closed 2026-10-13 (triage): done

Evidence: review-server task_evidence_paths -> taskfile.evidence_paths reads `files:` and inherits parent's (9eb6cf0c (archive: «fix: git writes stay refused when the guard cannot judge; split…»))
