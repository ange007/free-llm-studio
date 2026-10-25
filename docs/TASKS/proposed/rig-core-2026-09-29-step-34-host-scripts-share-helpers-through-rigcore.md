---
id: rig-core-2026-09-29-step-34-host-scripts-share-helpers-through-rigcore
project: free-llm-studio
source: measurement
severity: moderate
depends_on:
- rig-core-2026-09-29-step-00-a-package-the-bridge-and-the-host-can-both-import
evidence:
- 'docs/research/2026-09-29-rig-maintainability-audit.md: rig_notify() retyped in 4 timers, the panel token read
  in 5-6 scripts, the UTC ''Z'' parse in 8 files, a byte-identical canvas api() helper in 2 timers.'
- 'Name-identical helpers across host scripts: _install_user_agent (review-server, room-outcome-audit, canvas-lane-follow),
  panel_headers and say (room-outcome-audit, canvas-lane-follow), canvas_session_key (review-server, canvas-lane-follow),
  _path_overlaps (review-server, rig-autodispatch); infra_fault.py is a fourth loose module in /usr/local/lib/free-llm.'
acceptance: rig_notify, panel_token, panel_headers, parse_iso_z, _install_user_agent and canvas_session_key live
  once in rigcore.common.host and infra_fault in rigcore.infra_fault (with /usr/local/lib/free-llm/infra_fault.py
  a one-line re-export), rig-autodispatch, room-outcome-audit, canvas-lane-follow, model-watch-notify and rig-stale-holds
  import them, the audit's four task files are closed against this step, and `rig/run-tests` tiers 1-3 are green
  with each script's next timer run exiting 0 on 109.
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 4
triage: "Copied helpers (`rig_notify`, panel token read, UTC Z parse) were measured 09-29; not re-grepped today. (2026-10-13)"
---

# Step 34: Host scripts share helpers through rigcore

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

This folds the audit's host-side extractions into the package instead of adding more loose modules (design section 6). One helper family per commit.
