---
id: rig-panel-2026-09-29-the-panel-server-carries-its-whole-front-end-as-python-strings
project: free-llm
source: measurement
severity: important
evidence:
  - "host-scripts/review-server at origin/main: 15,339 lines, 906 KB. The API handlers and the HTML/CSS/JS of every page live as Python string literals in one file, next to the merge and close logic (move_task_file_committed, close_task_by_hand)."
  - "2026-09-28/29: four agents patched it the same day (notices, summaries, UX fixes, card validate lines). Each install restarts the whole panel service, and front-end fixes had to be done as surgery on Python strings."
  - "render_outcome_section() is duplicated between review-server and bridge.py."
acceptance: "review-server becomes a small package: API modules per area (reviews, tasks, dash, notices, providers, settings); shared rig logic imported from the rig-core modules (rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app); pages served as static files under devtools-stacks/review-panel/, which already holds panel.css and dash.css. A page-only change needs no Python edit and no service restart. Tier 1-3 tests and rig/panel-smoke green after each move; moves preserve behaviour, one area per commit."
generated_by: measurement
proposed_on: 2026-09-29
---

# The panel server carries its whole front end as python strings

Owner, 2026-09-29: which other files should be optimised and split. Found while sizing bridge.py (rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app). Start once that one is under way, and move one piece per commit.

## Closed 2026-10-13 (triage): done

Evidence: 0 html in review-server; pages/*.html served from files (review-server:3904)
