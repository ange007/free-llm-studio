---
id: rig-panel-2026-11-02-a-changelog-page-reads-the-merged-tasks-from-git
project: free-llm-studio
status: done
priority: P2
severity: moderate
source: owner-report
estimate_h: 4
evidence:
  - "Owner, 2026-11-02: 'is there a changelog in the projects on the panel, to see what was done (maybe from git)?'"
  - "devtools-stacks/review-panel/pages/projects.html closedHtml/closedRowHtml: each project shows only its latest closed tasks (merged / closed by hand, date, sha, 'what was done'), with 'shown N of M'"
  - "merges are squashed one commit per task since f52d4937 (merge/squash.py), so a project's `git log main` is already one line per finished task"
resolved_on: 2026-11-02
acceptance: "A panel page /changelog (and GET /api/dash/changelog?project=&since=) lists, per project, the commits on its main branch newest first - date, task id, subject, sha linked to the task page, the task's 'what was done' summary when the record has one - filtered by project and date; tests/test_changelog_page_2026_11_02.py covers the API on a throwaway repo (two squashed task commits and one plain commit) and fails before the change."
---

# A changelog page reads the merged tasks from git

The owner wants to see what was done. Each project's page shows only its latest closed tasks (evidence 2), while git already holds one
commit per merged task (evidence 3). Read it from there.

## What changes

1. `rigcore/panel/changelog.py` (new): read `git log main` of the project's canonical tree (the panel already reads trees for task pages),
   map a commit to its task id (squash subject / trailer the merge writes), add the record's summary.
2. `review-server`: `GET /api/dash/changelog`, and the page `pages/changelog.html` with a project filter and a date range; a link from the
   projects page.
3. Text through the i18n catalogues (en, uk).

## Out of scope

Rewriting history; per-file diffs.
