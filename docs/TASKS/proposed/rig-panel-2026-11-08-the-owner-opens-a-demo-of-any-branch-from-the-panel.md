---
id: rig-panel-2026-11-08-the-owner-opens-a-demo-of-any-branch-from-the-panel
severity: critical
priority: P0
project: free-llm-studio
status: proposed
source: owner-report
estimate_h: 4
files: devtools-stacks/rig-core/rigcore/panel/pageactions.py, devtools-stacks/review-panel/pages/now.html, tests/test_panel_branch_demo_2026_11_08.py
check: rig/slot-test <slot> tests/test_panel_branch_demo_2026_11_08.py
evidence:
  - "devtools-stacks/app-host-scripts/sk-run-stacks.sh: preview_branch_sha resolves a branch name to its head; sk-run's preview verb serves it from a disposable tree (commit 171ae26c3, 2026-11-08)."
  - "devtools-stacks/serverkit-mcp/server.py serve_for: `ref` takes a branch name since 171ae26c3; minutes 1-240."
  - "VM 105 journal 2026-11-07 08:00: `remove-app pie-js-demo`, then pie-js-demo recreated as nginx serving the fabric spike's agent tree; the owner looked at the spike for a day; restored on 2026-11-08 as the base-following compose demo."
acceptance: "tests/test_panel_branch_demo_2026_11_08.py (new) fails before the change and passes after it: the branch_demo action forwards project, branch and minutes to serve_for, refuses bad minutes and branch names, and answers the URL and expiry; the branch list is newest first and at most 30; the rest of the panel tests stay green."
---

# The owner opens a demo of any branch of a project from the panel

The owner wants to see a branch running (a spike, a local agent's fix branch, a room's attempt) from the panel. The app host can do it since
171ae26c3 (`sk-run preview <project> <branch>`, MCP `serve_for(project, ref=<branch>)`); the panel has no door to it, and for lack of one an
agent replaced the project's own demo with its spike (evidence 3).

## What changes

1. `devtools-stacks/rig-core/rigcore/panel/pageactions.py`: a project action `branch_demo` with `{project, branch, minutes}` (minutes 10-240,
   default 60). It calls serverkit's `serve_for(project, ref=branch, minutes)` through `rigcore.serverkit.sk_call` and answers the URLs and
   the expiry from its output (`URL:` and `EXPIRES:` lines), or the refusal sentence.
2. `GET /api/dash/project-branches?project=`: the project's local branches with their head date, newest first, at most 30, read with git
   from the project's canonical tree (no host-specific code).
3. `devtools-stacks/review-panel/pages/now.html`, the project row with the return-to-base button: a button "demo of a branch" that opens a
   small picker of those branches and a minutes field, posts the action and shows the link when it is ready (the build takes minutes: show
   it pending and poll the action result as other long actions do). Strings through the panel's i18n (uk, ru, en).
4. `tests/test_panel_branch_demo_2026_11_08.py`: the action forwards branch and minutes to sk_call unchanged, refuses minutes out of range
   and a branch with `..` or a leading `-`, and returns the URL and expiry parsed from a canned sk-run answer; the branch list is newest
   first and capped at 30.

## How to verify

`rig/slot-test <slot> tests/test_panel_branch_demo_2026_11_08.py` fails before and passes after; then `rig/slot-test <slot> --tier3` on the
page you changed.

## Out of scope

sk-run and serverkit (they already take a branch); the project's permanent demo `<project>-demo` (never removed or replaced from this
button); room previews (they have their own card state).
