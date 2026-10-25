---
id: rig-dispatch-2026-10-25-a-mendable-plan-fault-sends-the-split-to-a-person
project: free-llm
source: operator
severity: major
status: done
resolved_on: 2026-10-25
outcome: "repair_plan mends an absent file a step creates, slugs and npm run script -- spec; an npm allowlist refusal is rig_gap naming the script; a rule refusal gets two redos; the prompt lists the check forms; fixture tests pass on CT 109 (five tasks not re-planned yet)"
depends_on: []
evidence:
  - "CT 109, 2026-10-25: five tasks carry `blocked_on: wants a split by a person` (panel: «розбито не надійно»): pie-js-export-scale-transparency-filename, pie-js-filter-and-retouch-expansion, pie-js-object-masks-and-circle-crop-export, vbb-dx-docs-drift-readme-projectmap-examples, vbb-editor-save-depends-on-host-showtoast."
  - "Their refusals are of three kinds. (1) A stage's file `does not exist` while its directory does (packages/core/src/mask.ts, packages/plugin-retouch/src/index.ts, src/__tests__/unit/editor/EditorSave.spec.ts): the model meant a new file and left it out of new_files. (2) The check names an npm script outside checkplan.NPM_SCRIPTS (`test:e2e`, `docs:check`) or passes npm arguments (`npm run test:e2e -- spec`). That is the runner's own limit, said in words the model cannot act on. (3) Slugs too long or repeated, more than 6 steps: mechanical."
  - "split.run_split gives a rule refusal ONE redo (attempt 3 is only for unreadable answers), then marks the parent for a person. repair_plan mends some faults before a redo, but none of the three kinds above."
  - "A plan refused only for the runner's limits is not classed `rig_gap` (that class is only for sk-run verbs a project kind lacks), so the panel says the PLAN is unreliable when the rig is the one that cannot run it."
acceptance: "repair_plan mends (1) a named file that is absent but whose directory exists and that a step writes, by moving it to new_files; (3) slugs, by shortening and de-duplicating them; and (2) `npm run <script> -- <spec>` into the runner's direct form for that spec when the script is a vitest/playwright one, read from package.json. A refusal that remains only because of the runner's allowlist is `rig_gap` with the script named, not `person`. A rule refusal gets two redos, each with the remaining problems. The prompt lists the runner's allowed check forms. Fixture tests cover each mend and the gap class. Re-planning the five tasks above (clear their blocked_on through the panel's split action) gives stages or a named rig gap, and no `person` for a mendable fault."
generated_by: operator
proposed_on: 2026-10-25
priority: P2
estimate_h: 3
---

# A mendable plan fault sends the split to a person

The panel's «розбито не надійно» is `blocked_on: wants a split by a person`. The splitter (`rigcore.split`) asks the `lead` lane for a
plan, checks it against the rules (`validate_plan`), and on any remaining fault parks the task for a person. The rules are right to refuse
these plans: a check that cannot run, or a file that does not exist, would break the room later. The problem is that most of today's faults
are ones the rig can mend itself, or are the runner's own limit rather than a fault in the plan, and the model gets only one redo before the
owner is asked.

What to change:
- Mend before asking again: absent file → `new_files` when a step writes it; slugs; `npm run X -- spec` → the direct runner form.
- Class runner limits as `rig_gap`.
- Give a rule refusal two redos.
- Tell the model the allowed check forms up front.

# What changed

- `split.repair_plan` (`_repair_stage`, `_fix_slugs`): an absent file whose directory exists and that a step names moves to `new_files`; slugs are cut to 40 characters and de-duplicated; `checkplan.direct_check` writes `npm run <script> -- <spec>` as `npx vitest run` / `npx playwright test` when the package.json script is a plain runner command (read only).
- `checkplan.npm_limit` / `measure.npm_gap`: a refusal that is only the runner's npm limit is `rig_gap` (`verb: npm <script>`), held by `gap_open`, which asks the line again.
- `split.REDOS = 2`: a rule refusal is asked again twice, each time with what is still wrong; the other lane stays for unreadable answers.
- `split.NPM_FORMS` / `SPEC_FORMS` (from `NPM_SCRIPTS`) are in the split and scout prompts.
- Not done here: re-planning the five tasks (the operator does it after shipping).
