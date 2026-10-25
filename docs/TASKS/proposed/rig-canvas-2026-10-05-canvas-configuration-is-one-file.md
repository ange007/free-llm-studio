---
id: rig-canvas-2026-10-05-canvas-configuration-is-one-file
project: free-llm-studio
source: independent-review
severity: moderate
depends_on: []
evidence:
  - "docs/research/2026-10-05-structural-review.md §1.1 C: 16 scripts (5,467 lines with skills tooling)
    configure one OpenHands instance: canvas-agent-profiles, canvas-worker-profiles, canvas-llm-profiles,
    canvas-mcp-servers, oh-apply-config, oh-hooks-apply, oh-suffix-patch.py, oh-skills-snapshot-patch.py,
    oh-topology-skill, oh-workspace-skill, oh-workspace-scan.py, oh-skills-lint, rig_origin.py,
    rig-stack-env, oh-provision, canvas-verify."
  - "canvas-verify's purpose is 'compare every setting we tuned on the legacy backend with what Canvas
    actually has' - a finished migration; canvas-agent-profiles gives the GUI 'the same per-topic tool sets
    the Telegram bridge has'."
  - "rigcore/common/backend.py keeps a backend switch with one entry, called from 9 rigcore modules."
  - "oh-conversation-monitor, oh-pending-flush, oh-sandbox-reap (460 lines) are on no timer on 109 or 104
    (live systemctl list-timers 2026-10-05)."
  - "Helpers copied between these scripts: req x5 (0.63-1.0), env_value x10, _this_host_address x4,
    canvas() x2."
acceptance: "(1) One declarative file (canvas.yaml, in the repo, with no secrets) names the LLM profiles per
  lane, the MCP servers, the agent and worker profiles (tools, condenser, skills), the hooks and the
  system-message suffix; (2) one idempotent `canvas-apply` makes the live canvas match it through the
  agent-server API and prints a diff in --check mode (that replaces canvas-verify); a second run changes
  nothing; (3) the scripts it replaces, canvas-verify, the three units with no timer and common/backend.py
  with its callers are deleted in the same install; scripts that work around an upstream bug stay but name
  the upstream issue in one line; (4) at least 3,500 lines leave the tree; (5) the devtools rebuild drill
  (docs/research/2026-10-05-rebuild-drill-devtools.md) passes with canvas-apply in place of the old
  sequence, and one stage room on a 109 slot runs with the applied profiles."
generated_by: independent-review
proposed_on: 2026-10-05
priority: P2
estimate_h: 16
triage: "no canvas.yaml or canvas-apply; the 16 config scripts still in host-scripts (2026-10-13)"
---

# Canvas configuration is one file

## Why

Every setting of the canvas grew its own script as it was discovered. The result is 16 scripts with copied HTTP helpers, a migration checker for a backend that is gone, and a one-entry backend switch that 9 modules still consult. One declarative file plus one apply is the usual shape for configuration as code. It also gives the rebuild drill a single step.

## Stages

- **s0: inventory.** Run every current script in `--check` or dry-run on 109, and record what each one sets. That list is the schema of `canvas.yaml`.
- **s1: `canvas-apply --check`.** Read-only diff of live against the file. Run it daily for a week next to the old scripts; the diff must be empty.
- **s2: switch.** `oh-provision` and the rebuild drill call `canvas-apply`. Delete the replaced scripts, `canvas-verify`, the three dead units and the backend switch.
- **s3: upstream labels.** `oh-pending-flush`, `oh-skills-snapshot-patch.py`, `oh-suffix-patch.py` and `rig_origin.py` each get one line naming the upstream issue they work around, or are deleted if the deployed SDK fixed it.

## Out of scope

- The in-room hooks themselves (`canvas-workspace/`); only how they are registered.
