---
id: rig-repo-2026-09-29-the-task-backlogs-own-severity-field-has-drifted
project: free-llm-studio
source: measurement
severity: minor
evidence:
  - "docs/TASKS/proposed/ holds 169 files. The documented severity taxonomy is {minor, moderate, important, major} (the convention this very audit's task files also follow). grep -h '^severity:' docs/TASKS/proposed/*.md shows 11 files (6.5%) outside that set: severity: critical (7 files), severity: low (2), severity: medium (1), severity: info (1)."
  - "One file's proposed_on value is quoted as a YAML string (proposed_on: \"2026-09-29\") where all 168 other files leave the date bare (proposed_on: 2026-09-29) — both parse identically under yaml.safe_load, but it is an inconsistency a future automated pass over this field (e.g. sorting or filtering by date) could trip on if it assumes one representation."
  - "Area distribution: rig-model 51, rig-panel 30, rig-bridge 22, rig-host 19, rig-canvas 15, rig-apphost 8, rig-overseer 7, rig-repo 3, rig-core 2, plus one-off prefixes (room-delegation-*, free-llm-self-repair-*, pie-js-*, TRIAGE-2026-09-14.md) — rig-model and rig-panel together are 48% of the backlog."
acceptance: "grep -h '^severity:' docs/TASKS/proposed/*.md contains only the four documented values (minor, moderate, important, major); every proposed_on value is a bare (unquoted) date; every file in docs/TASKS/proposed/*.md still loads cleanly under python -c 'import yaml; yaml.safe_load(open(f).read().split(chr(45)*3)[1])' after the normalization, run over all 169 files with zero errors."
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 1.5
triage: "proposed/ now: critical 6, high 4, low 3, normal 4, info 1 (18 off-schema) of 267 (2026-10-13)"
---

# The task backlog's own severity field has drifted from its own schema

## Why
The proposed-task backlog is itself part of the maintainability of this rig — it is read by a person
triaging work, and (per the `rig-proposals` skill) by agents deciding what to promote. A field that is
supposed to be one of four values but has drifted to eight makes any future automated sort, filter, or
count over `severity` silently wrong for 6.5% of the backlog rather than loudly rejected. This is the
same "fails silently" shape the audit found repeatedly in code (§3, §7 of
`docs/research/2026-09-29-rig-maintainability-audit.md`), just in the task-file data instead of a script.

## What changes
- Remap the 11 out-of-schema `severity` values to the nearest of the four documented ones: `critical` ->
  `major` (7 files), `medium` -> `moderate` (1 file), `low` -> `minor` (2 files), `info` -> `minor` (1
  file) — a judgement call per file, not a mechanical find-replace, since the right target severity
  should be re-read against the file's own evidence, not assumed from the label alone.
- Un-quote the one `proposed_on: "2026-09-29"` value to match the other 168 files.
- Optionally (not required for acceptance): a cheap check in whatever validates new proposals (the
  `rig-proposals` skill's own tooling, if any exists, or a small script) that flags a `severity` outside
  the four values before a new file is accepted, so this does not need a second sweep later.

## Out of scope
- Any change to the *content* (evidence, acceptance) of the 11 files being relabeled — only the
  `severity` and the one `proposed_on` field are touched.
- Consolidating the overlapping `rig-panel` loading-slowness files noted in the audit's §8 — a content
  question, not a schema one, and explicitly left to whoever next triages that area.
- Rebalancing the area distribution — noted as a fact, not a problem requiring action by itself.

## Depends on
None.
