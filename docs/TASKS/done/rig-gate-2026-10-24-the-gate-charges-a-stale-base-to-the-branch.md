---
id: rig-gate-2026-10-24-the-gate-charges-a-stale-base-to-the-branch
project: free-llm
source: operator
severity: major
priority: P1
estimate_h: 4
depends_on: []
status: done
resolved_on: 2026-10-25
outcome: "a6cea710: rigcore/gate/landing.py builds the branch merged with its target in a scratch tree and the npm, php and e2e runs measure it (a conflict goes to the reconcile round); tests/test_the_gate_judges_the_branch_as_it_would_land_2026_10_24.py replays 413ca6a2 (known red on the merged tree, red on the stale one); f2190b3d puts its two waits on the registry."
evidence:
  - "2026-10-24, pie-js-document-source-by-reference-s1, rooms 413ca6a2 and c6cffa54: merge `blocked` - 'кімната сказала done, але прогін червоний: e2e увесь десктопний набір: 464 passed 12 failed'. /var/lib/rig/sk-raw/2585.txt on CT 109: 6 failures are the project's .freellm/e2e-known-red, the other 6 are [wrappers] 'the playground responds - run `npm run build` if this is a 404'."
  - "The branch task/components-pie-js-pie-js-document-source-by-re-413ca6a2 has 0 files under packages/playground; future has 13 (restored after the branch was cut). A newer room of the same stage (0a5d51b6), cut later, has them. So the branch was charged for what its old base lacked, and two rooms' work was blocked by it."
acceptance: "The merge gate's test runs (npm suite and the e2e gate) judge the branch as it would land: on the branch merged with the current merge target (a temporary merge commit or an automatic rebase when it is clean; a conflict goes the existing conflict path), so a failure that the current base no longer has is not charged to the branch. Tests with a fixture where the base gained a file the old branch lacks. The red runs of 413ca6a2/c6cffa54 would have been green-or-known-red under the rule."
generated_by: operator
proposed_on: 2026-10-24
---

# The gate charges a stale base to the branch

A branch is tested as it is, on the base it was cut from. When the base has moved on - here the playground package was restored
on `future` after the branch was cut - the branch fails tests for something it never touched, and the room's work is blocked
as "said done, but the run is red". Judge the branch as it would land: merged with the current target.
