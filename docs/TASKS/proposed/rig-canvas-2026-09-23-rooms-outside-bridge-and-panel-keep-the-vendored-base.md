---
id: rig-canvas-2026-09-23-rooms-outside-bridge-and-panel-keep-the-vendored-base
project: free-llm-studio
source: measurement
severity: minor
evidence:
  - "Measured 2026-09-23: nine pie-js rooms tagged source=pilot (pilot-color-A/C, pilot-exif-B/C,
    pilot-rdp-C, pilot-filename-B, ...) were created straight through POST /api/conversations with
    worktree:true and kept branch openhands/<uuid> - neither the bridge's worktree_rebase_to_local nor the
    panel's repoint_to_working_branch ran, so each sits on what the vendored _get_worktree_start_point
    (agent-server 1.49.3) chose: origin/HEAD, else main, else master. For pie-js that is main 7b84692,
    not future."
  - "components/JQueryFormStyler-Modern: the working-branch rule yields fix/crlf-drift-dev (what the
    canonical tree stands on, f62102d, same commit as dev); the vendored resolver yields origin/release
    (f3880e6, 2019-04-12). Nothing in the repository says whether dev or fix/crlf-drift-dev is the line to
    integrate on - a one-line .freellm/branch from the owner settles it."
acceptance: "Either every room-creating caller puts its fresh tree on the working branch (one shared
  helper the pilot harness calls too), or the pilot harness is documented as measuring on the vendored
  base on purpose; and JQueryFormStyler-Modern carries a .freellm/branch the owner chose."
generated_by: measurement
proposed_on: 2026-09-23
priority: P2
estimate_h: 1.5
triage: "BASE_RULE_SH in rigcore/git.py ~594 used only by bridge and panel; pilot-created rooms not checked (2026-10-13)"
---

# Rooms created outside the bridge and the panel keep the vendored base

The working-branch rule is applied by the two callers the rig owns. A room made directly through the
canvas API still starts wherever the canvas's own resolver puts it.
