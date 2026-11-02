---
id: rig-panel-2026-11-02-the-rigs-own-drafts-have-no-door-on-the-panel
project: free-llm-studio
status: proposed
priority: P2
severity: moderate
source: owner-report
estimate_h: 4
evidence:
  - "Owner, 2026-11-02: on /proposed the queue and reject buttons do nothing and many drafts are stale (205 of 381 drafts are free-llm-studio's)."
  - "/opt/data/projects/free-llm-studio on CT 109 stands on no branch (HEAD 9158648c, rig-ship): split.commit_files refuses every panel move there; since fix/proposals-page the page shows those rows with no move (taskedit.held)."
  - "docs/research/triage-2026-10-13/*.md hold verdicts (obsolete, merge, done) on dozens of these drafts; none was applied: e.g. free-llm-self-repair-00-can-a-room-fix-this-rig, proposed 2026-09-12, verdict obsolete, still in proposed/."
  - "Measured 2026-11-02 over the 205: age 30+ days 52; no proposed_on 66 (age read from git since the fix); 30 drafts whose every depends_on is closed."
acceptance: "The owner decides a rig draft from /proposed (queue, reject with a reason) and the decision lands as one commit on the rig repository's working branch (origin main via the rig-ops proposal_decide path or an equivalent door), shown on the page at once and in the installed tree after the next rig-ship; tests/tier2/test_proposed_api.py gains a test that a decision on a held project's draft makes that commit and leaves the held checkout untouched."
---

# The rig's own drafts have no door on the panel

A question for the owner first: should the panel decide the rig's own drafts at all, or should the operator triage them with the `rig-proposals`
skill (applying the 2026-10-13 verdicts first, evidence 3) and the page only show them? Until then they are shown with no move and a sentence why.

If the panel should decide them: the door cannot commit in the held tree (evidence 2). It must commit on the rig repository's branch without
touching the checkout (the path rig-ops `proposal_decide` takes on origin main), and the page must read the decision from the same place, or the
card comes back until the next ship - the two-sources-of-truth failure this page just had.
