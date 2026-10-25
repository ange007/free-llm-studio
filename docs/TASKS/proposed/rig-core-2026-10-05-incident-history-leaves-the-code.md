---
id: rig-core-2026-10-05-incident-history-leaves-the-code
project: free-llm-studio
source: independent-review
severity: moderate
depends_on: []
evidence:
  - "docs/research/2026-10-05-structural-review.md §3.3: of ~117,800 lines of non-test code in the planned
    layout (origin/rig-core-split d78ca22 (archive: «fix: the autoroute removal leaves rig-notify to the critical-notices…»)), 25,745 are comment or docstring lines and ~14,430 (12.3%) sit in
    blocks that tell a dated story (date, task id, room id, 'measured', 'today', 'WHY THIS EXISTS')."
  - "rigcore/common/config.py: 313 of 513 lines are comments; one ~40-line block explains why the i18n helper
    is named tr and which Ukrainian strings were found on the live host on 09-15."
  - "rig/ holds 814 top-level scripts (139,628 lines); 257 of them (56,606 lines) patch bridge.py,
    review-server or goal-watch.py, which the split turns into 13-22-line entries, so their anchors can no
    longer match."
  - "litellm/ carries four one-off experiment scripts: .rig-model-2026-09-15-router-chain-race-check.py,
    .rig-model-63-concurrency-chain-cheap.py, .rig-model-63-concurrency-flash3.py, .guard-test.py (818 lines)."
acceptance: "(1) A tier-1 test fails on any comment or docstring block in devtools-stacks/** longer than 12
  lines, or holding a calendar date or an 8-hex room id, except in a file listed in an allow-list with a
  reason; (2) the history-block count from the review's method (a script committed under rig/, not
  .scratch) drops from ~14.4k to under 3k lines, with total lines down by at least 10k; (3) every removed
  narrative is still reachable: each shortened block keeps one 'why' line naming its task id or commit;
  (4) the spent rig/ patch scripts and the litellm one-off experiments are deleted (git history keeps
  them), after a grep shows no test, tool or doc imports or runs any of them; (5) no behaviour change:
  tier 1-3 pass in a 109 slot with the same counts as before, and md5 parity tooling is updated for the
  changed files in one install."
generated_by: independent-review
proposed_on: 2026-10-05
priority: P2
estimate_h: 10
triage: "No lint test for long or dated comment blocks in tests/. Stage s4 (delete spent patch scripts in rig/) is cheap. The premise \"bridge and review-server became thin entries\" is only half true (10k and 8k lines). (2026-10-13)"
---

# Incident history leaves the code

## Why

About one line in eight of the rig's code is a dated story about how the line came to be. Weak models and humans both have to read past it to find the contract. The task files and commits already hold these stories. In code, the story should shrink to what the function guarantees plus one "why" line with the task id.

`rig/` also keeps 257 patch scripts (56.6k lines) whose anchors were in files that are now thin entries. They cannot run again.

## Stages

- **s1: the lint and the allow-list.** Add the tier-1 check first, with every current offender allow-listed, so the count can only go down.
- **s2: rigcore** (5,014 history lines). One module group per commit: `common`, `gate`, `review`, `merge`, `panel`, `telegram`, `supervise`. Comment-only diffs; the reviewer checks that no code line changed (`git diff -w --stat` plus an AST-equality check per file).
- **s3: litellm/ and host-scripts/** (8,200 history lines), the same way. Keep the scripts' usage text.
- **s4: spent scripts.** Delete the 257 monolith patch scripts and the 4 litellm experiments after the grep in acceptance (4). Write a one-paragraph `rig/README` rule: a patch script whose target has no anchor any more is deleted in the commit that removes the anchor.

## Out of scope

- Rewording comments that state a contract, even when they are long. The point is narrative, not brevity.
- Porting to free-llm-core: note it in each commit, per the repo split rule.
