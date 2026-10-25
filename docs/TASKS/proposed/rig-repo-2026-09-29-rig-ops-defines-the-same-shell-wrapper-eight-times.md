---
id: rig-repo-2026-09-29-rig-ops-defines-the-same-shell-wrapper-eight-times
project: free-llm-studio
source: measurement
severity: minor
evidence:
  - "rig/mcp/rig_ops.py (1,147 lines) defines a local def sh(cmd, timeout=N): ... subprocess.run(...) closure eight separate times, each nested inside a different MCP tool function, at lines 325, 350, 367, 377, 387, 490, 681 and 861. Only the timeout value differs between most of them (8, 8, 8, 8, 15, 10, 20, and a differently-shaped one at 861 with a host/script signature)."
  - "This is within a single file, not cross-file: rig_ops.py is the MCP server's own tool implementation, so every one of its ~40 top-level tool functions re-derives its own subprocess plumbing instead of sharing one."
acceptance: "rig_ops.py has one module-level _sh(cmd, timeout=8) (or equivalent), with timeout passed per call site as an argument; the eight in-file closures are removed; rig-ops MCP tools that were exercised before the change (rig_status, rooms, logs, gateway_errors, deploy_parity, run_patch) return identical output on the same inputs after the change."
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 1.5
triage: "`rig/mcp/rig_ops.py` still has local `def sh(` at lines 332, 357, 374, 384, 394, 497, 688 (2026-10-13)"
---

# rig_ops.py defines the same shell wrapper eight times

## Why
`rig/mcp/rig_ops.py` is the implementation behind the `rig-ops` MCP server the architecture skill
recommends as the preferred way to reach the rig's hosts. Its own internal structure has the same
duplication problem this audit found across files, but inside one file: eight of its tool functions each
open with their own private `sh()` closure that does the same `subprocess.run` wrapping, differing only
in the timeout argument. This makes the file read as harder to trust than it is — a reviewer has to
check eight near-identical blocks are actually identical rather than one.

## What changes
Replace the eight local closures with one module-level `_sh(cmd, timeout=8)`, called with an explicit
timeout argument at each of the eight sites (preserving each site's original timeout value). Purely
mechanical, single file, no behaviour change.

## Out of scope
- `_git_local`, `run_remote`, `run_remote_json` and the other distinct helpers in the same file are
  already correctly separate (they do different things: local vs. remote, JSON vs. text) — not part of
  this consolidation.
- Any change to `rig_ops.py`'s tool surface or MCP schema.

## Depends on
None.
