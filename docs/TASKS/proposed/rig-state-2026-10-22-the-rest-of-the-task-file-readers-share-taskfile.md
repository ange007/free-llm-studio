---
id: rig-state-2026-10-22-the-rest-of-the-task-file-readers-share-taskfile
project: free-llm-studio
source: measurement
severity: minor
evidence:
  - "Audit F7 (docs/research/2026-10-22-decisions-without-one-owner-audit.md) left four steps after `taskfile.place_of / task_place / depends_ids` landed (2026-10-22): `acceptance()` is read from the front matter only in `dispatcher/eligibility.py`, `gate/check.py` and `split.py`, but `review/brief.py:acceptance_of` also reads the `## Acceptance` section - such a task is reviewable and never dispatched."
  - "The branch-to-task id rule has five copies and `panel/taskrelations.resolve_task_file` matches by prefix; `finish.py` closes stages with a one-level `grep '^parent:'` where `taskfile.open_stages_of` is transitive; 'all boxes ticked' is computed five times over different text windows; `BACKLOG.md` and `TRIAGE-*.md` count as tasks in five listers."
  - "Audit F3 left the readers of `test_green is False` (`common/refusal.py`, `review/escalate.py`, `common/cause.py`, `handover.py`) and `AH/proj-test:156,198` (it reports the sha it actually tested, nothing reads it; `test_head` is the ref read BEFORE a run of up to 1500 s) and the four rules for 'tests actually ran' (`gate/tests.py:225`, `_npm_suite`, `_php_suite` / `gate/check.py`, `verdict_for_each_package`) as they were."
acceptance: "`taskfile` owns `acceptance(text)`, the branch-to-task id rule and `is_task_file(name)` and every lister and gate named in the evidence reads them; `proj-test`'s own reported sha is recorded as `test_head` and a run whose sha differs from the ref it was started on is refused; one 'tests ran' parser returns `counts.reported` for apps, packages and checks; each is a test in tests/."
---

# The rest of the task-file readers, and the last readers of a run, go through their owners

What 2026-10-22 moved (`common/runverdict.py` for a run's head, `common/taskfile.py` for a task's place and `depends_on`) is the part that was changing merges and dispatch. The rest of the audit's F3/F7 steps stay as separate small changes, each with its own test; do them one at a time, smallest first (the id rule, then `acceptance()`, then `is_task_file`).
