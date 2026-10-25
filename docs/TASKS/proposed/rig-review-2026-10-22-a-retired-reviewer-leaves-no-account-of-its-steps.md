---
id: rig-review-2026-10-22-a-retired-reviewer-leaves-no-account-of-its-steps
project: free-llm-studio
source: measurement
severity: minor
depends_on: []
evidence:
  - "Measuring the reviewer rooms of the last 14 days on CT 109 (2026-10-22): the canvas holds 120 conversations and none of them is a reviewer (`tags.reviewof` is on no
    meta.json); `review.watch.retire_reviewer` deletes the conversation and its goal record once the verdict is in the task record. The 8 reviewer archives in
    `data/trajectories` are 6 of August and 2 of October (void rounds). What survives is the gateway's spend rows by room key alias (calls, models, time) - reachable only
    for the reviewer id the parent's `reviewcid` tag still names, i.e. the LAST reviewer of each task, and only through the management key."
  - "So the question 'what did the reviewer spend its steps on' - the one the 2026-10-22 packet change needs for its next measurement - cannot be answered for a reviewer
    that has been retired: no tool mix, no repeated reads, no step count by kind."
acceptance: "when a reviewer is retired, one line about it is kept on the reviewed task's record (`review_rounds_history` entry or `review_account`): steps by kind (reads of
  the diff or of changed files, other reads, test runs, the verdict call), total actions, events, the model that served it and whether a verdict came; a test retires a
  reviewer with a known event list and reads the line back; the measurement of the review packet (docs/OPERATOR.md, 'An agent reviewer reads one packet') can then be
  repeated from the task records alone."
generated_by: measurement
proposed_on: 2026-10-22
priority: P3
estimate_h: 2
---

# A retired reviewer leaves no account of its steps

`retire_reviewer` removes the conversation and the reviewer's goal record because "the verdict is already in the task record". The verdict is; how the reviewer got there is not.
`review.spent.reviewer_events` already reads the action and observation events of a live reviewer (for the step-limit end); one pass over the same list at retirement
could classify the terminal commands (`git diff`/`git show`, `cat`/`sed`/`grep`, a test run, the submit call) and keep the counts next to the round's history entry.
The review packet records its own size and whether the check had a result (`review_packet` on the reviewer's record) - copy that into the same line before the record goes.
