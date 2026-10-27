---
id: rig-dispatch-2026-10-27-the-lead-splitter-ends-most-splits-with-a-person
project: free-llm-studio
source: measurement
severity: major
estimate_h: 4
depends_on: []
evidence:
  - "CT 109 `task-parks.json`, 2026-10-27: 15 active `split_person` parks written 03:47-12:05 (pie-js 7, vue-edit-form-inputs 8); the refusals that repeat: 'the check's test X is not one of the stage's own files' (6 parks), 'its check is the whole task's check; only the LAST stage carries it' (4), 'steps must be 1-6 short lines' (4), a named file that does not exist on the base but only on the burned branch (3: adjust-kernels.ts, PageStrip.svelte, render.ts), 'the answer was cut off before the JSON ended' (2)"
  - "`journalctl -u rig-autodispatch` on CT 109, 2026-10-27 07:10-12:23: 'split unavailable - the lead lane did not answer: timed out' for efi-input-number-clamps-while-typing and efi-a11y-control-attributes, each retried only after 6 h; vue-edit-form-inputs dispatched nothing in that window ('every eligible task was just split, is waiting for its split, or needs a person')"
  - "the operator cut 12 tasks by hand the same day (6 of them under these parks) through the same validator (rig/operator-split): every refusal above was mendable by rule - put the stage's own new spec into new_files, give a non-last stage its own spec, cut steps to six, name a burned-branch file as new"
acceptance: "tests/test_split_repairs_the_common_refusals_2026_10_27.py shows `split.repair_plan` mends, without asking the model again, a plan whose stage checks a spec missing from its files (adds it to new_files when it does not exist), whose non-last stage carries the whole check (derives its own spec), whose steps exceed six (keeps the first six), and whose files name a path that exists only on the burned branch (moves it to new_files); it fails before and passes after."
files: devtools-stacks/rig-core/rigcore/split.py, tests/test_split_repairs_the_common_refusals_2026_10_27.py
generated_by: agent
proposed_on: 2026-10-27
---

# The lead splitter ends most splits with a person

The splitter's rules are right; the model's plans miss them in the same four mendable ways, and a timed-out lead lane holds a project's next
task for 6 h. Mend by rule what a rule can mend (`repair_plan` already does it for slugs and some checks) before parking the task for a person.
Filed by hand: the panel's door refused every write on 2026-10-27 because the canonical free-llm-studio tree on CT 109 was dirty.

## Out of scope

The validator's rules themselves; the lead lane's routing.
