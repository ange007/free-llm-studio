---
id: rig-panel-2026-11-02-a-not-ready-draft-offers-the-fix-its-check-asks-for
project: free-llm-studio
status: done
priority: P3
severity: moderate
source: owner-report
estimate_h: 5
resolved_on: 2026-11-02
evidence:
  - "Owner, 2026-11-02: 'what is the status \"not ready\" in the proposals?' - the card lists the readiness findings (rigcore.common.taskready) but offers only 'queue anyway' or opening the file"
  - "after the 2026-11-02 readiness fix the application projects hold 23 drafts with no_check and 11 with evidence_missing (docs/research triage note in the proposals-page report); most need one line: the test file and test name, or a path inside the project"
acceptance: "tests/test_not_ready_draft_fix_2026_11_02.py: for a draft whose only finding is no_check, the panel's 'suggest a fix' answer (POST /api/dash/task-fix-suggest, dry) returns an edited acceptance that names a test file of the project and passes taskready, without writing anything; applying it goes through the existing task-edit door; it fails before the change and passes after it."
---

# A not-ready draft offers the fix its check asks for

"Не готова" says what a room would lack (no check, evidence it cannot open, too big), but the owner can only queue it anyway or edit the
file by hand. Offer the fix: one button asks the lead lane for an edited acceptance/evidence that passes the same readiness check, shows
the diff, and applies it through the existing task-edit door on the owner's press.

## Out of scope

Changing the readiness rules; drafts of the rig's own tree (they have no door on the panel yet).

## Outcome (2026-11-02)

Built on `feat/task-fix-door`. `POST /api/dash/task-fix-suggest` (`rigcore.panel.taskfix`) asks the `lead` lane for an edited acceptance / evidence /
files / check, checks the answer again with `taskready` and returns the diff and the findings left; it writes nothing. The Proposals page and the task
page show «запропонувати виправлення» on a not-ready draft of a tree the panel commits in; «застосувати» sends the fields to `POST /api/dash/task-edit`,
which now writes `evidence`, `files` and `check` too and answers `ready`. The same work found why an edit took a minute or two: the scratch worktree of
`split.commit_files` (kontrl over NFS: 88 s checkout + 22 s removal, the commit 1 s); the commit is now built with a scratch index (0.3 s).
Tests: `tests/test_not_ready_draft_fix_2026_11_02.py`, `tests/tier3/test_proposed_page.py`.
