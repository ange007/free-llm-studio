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
files: devtools-stacks/rig-core/rigcore/split.py, devtools-stacks/rig-core/rigcore/gateway.py, devtools-stacks/rig-core/rigcore/dispatcher/picking.py, devtools-stacks/rig-core/rigcore/panel/taskfile.py, tests/test_splitter_works_without_the_owner_2026_10_31.py
generated_by: agent
proposed_on: 2026-10-27
status: done
---

# The lead splitter ends most splits with a person

The splitter's rules are right; the model's plans miss them in the same four mendable ways, and a timed-out lead lane holds a project's next
task for 6 h. Mend by rule what a rule can mend (`repair_plan` already does it for slugs and some checks) before parking the task for a person.
Filed by hand: the panel's door refused every write on 2026-10-27 because the canonical free-llm-studio tree on CT 109 was dirty.

## Out of scope

The validator's rules themselves; the lead lane's routing.

## Outcome (2026-10-31, branch `splitter-works`)

Measured again 2026-10-27..31 (CT 109 journal, `split result:`; gateway spend log on LXC 104, caller `rig-autodispatch-split`): 42 calls,
19 split, 19 `unavailable - the lead lane did not answer` (16 timed out at exactly the split's 300 s, 2 "answered with nothing (3 tries)",
1 "the call's deadline is spent"), 4 refused by form ("steps must be 1-6 short lines" x2, "one stage is not a split" x2); 6 owner `split`
cards open.

Why the lead lane did not answer:
- its head, kimi-k3.1-pro (opencode-go), refused every request that carried `temperature: 0` - HTTP 400 "invalid temperature: only 1 is
  allowed for this model" (probe from LXC 104; `rig_failed_links` shows it on 129 requests on 10-27, 16-64 a day since). The row's
  `drop_params: true` does not drop it. Without a temperature the same model answered two real split prompts in 59 s and 95 s with a
  1.2-2.4 k-token JSON plan;
- so every call fell to free reasoning fallbacks that often think until `max_tokens` (minimax-m3.1-flash 86/162 split answers at the 12000
  cap, p50 60 s; Qwen3.8-27B 22/29, p50 206-241 s), and an empty answer cut by the limit was asked twice more on the same lane;
- 11 of the 16 timeouts had a link that hung for its row's 300 s timeout (step-5-preview, glm-5.3-flash, gemini-3.8-flash), equal to the
  split's whole deadline: the fallback's answer arrived after the splitter hung up (e.g. 10-29 15:30 split, its answer row at 15:35:57).

Done (studio): no `temperature` in the rig's single completions; a per-link `timeout` of half the attempt's wait (`split.link_timeout`);
an empty `length` answer comes back at once as cut off; a one-stage plan runs the task whole (`run_whole` by the splitter) or, after an ended
ladder, becomes the stage's next brief; steps merged and cut by rule with the full text kept (`normal_steps`; the owner asked to keep content,
so not "the first six"); a check's redirect, output trimmer, `;` and `grep -q` rewritten (`runnable_check`); a new spec the check runs but the
stage did not list becomes its new file; what is still refused says what a person decides. The non-last-stage whole check and the
burned-branch file were already mended (`_repair_stage`: own spec, an absent file a step names). Tests:
`tests/test_splitter_works_without_the_owner_2026_10_31.py` (the acceptance's file name was not used: one file covers this change).
Not done here (core): the gateway still lets a parameter its head refuses fail the head - filed as
`docs/TASKS/proposed/free-llm-core-2026-10-31-a-head-that-refuses-temperature-fails-every-call.md`, and the walk goes on after the caller
hung up - `docs/TASKS/proposed/free-llm-core-2026-10-31-the-chain-walks-on-after-the-caller-hung-up.md`.

Expected after install: the split reaches the lead head (59-95 s an answer) and, when a link hangs, the next one inside the 300 s; of the 23
failures measured, 19 lead-lane ones and the 4 form ones no longer end with a person - the expected success rate is about 90% (the rest:
plans whose content the rules refuse, e.g. a file that does not exist), against 45% measured.
