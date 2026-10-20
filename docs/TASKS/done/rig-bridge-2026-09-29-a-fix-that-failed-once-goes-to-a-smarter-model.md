---
id: rig-bridge-2026-09-29-a-fix-that-failed-once-goes-to-a-smarter-model
project: free-llm
source: owner
severity: important
evidence:
  - "Owner, 2026-09-29: 'split them, and choose smarter models purely for the fixes - if the first round
    still did not solve everything, hand it explicitly to a smarter model (including paid ones, of
    course)'."
  - "Stuck rooms on 2026-09-29 all ran on nvidia_nim/openai/gpt-oss-20b. pie-js-12 took 5 review rounds,
    3 auto-fix rounds and an escalation. pie-js-17 left a tsc error (`continuous` on the wrong type) with
    tests green. pie-js-15 finished 'partial', with preview types not exported. vicus-settings-59 left 4
    dotted-key calls unfixed."
  - "Today the implementer escalation (review-that-converges, item 5) fires only after all automatic fix
    rounds are spent with a red run. That is too late, and it never fires for 'changes' on a green run."
acceptance: "the first automatic fix round runs on the room's lane; if the next review still asks for changes
  (or validate/tests are red), every further fix round runs on a stronger lane chosen from the gateway's
  quality index (reasoning -> plan-paid when the room's budget allows, recorded per round with the model),
  switched with switch_and_verify, and the card says which model fixed what; proven by tests and by one
  live room whose second fix round ran on the stronger lane."
generated_by: owner
proposed_on: 2026-09-29
---

# A fix that failed once goes to a smarter model

The companion rule is to split large tasks into stages (pie-js-15, 12, 17 on 2026-09-29), and to have
the rig do the split itself after two partial attempts. That belongs in rig-autodispatch or the
room-outcome audit, and is filed here as the second half of this task.

## Closed 2026-10-11

Fixed by 96573fa3 (archive) ('a fix round that fails once escalates to a smarter lane') and 52a961ac (archive: «feat: a failed fix round moves the worker along own lane, strong…») (a failed fix round moves the worker along its own lane, strong, plan-paid, s3); the ladder is rigcore/common/ladder.py and later 3690fd84 (archive: «fix: the rig bugs that kept reviews from ever approving a branch») counts only review rounds toward it.
