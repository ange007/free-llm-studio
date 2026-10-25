---
id: rig-host-2026-09-29-five-scripts-read-the-panel-token-file-by-hand
project: free-llm-studio
source: measurement
severity: moderate
evidence:
  - "rig/panelauth.py is the single designated owner of the panel token: its docstring says it is 'spliced into review-server, verbatim, by install.py', and its panel_token() (creates the file 0600 if missing, caches in memory) is the code that ends up at devtools-stacks/host-scripts/review-server:8446."
  - "Three other places reimplement a read-only version of the same file independently: devtools-stacks/host-scripts/rig-stale-holds:454 (_panel_token(path=PANEL_TOKEN_FILE)), devtools-stacks/host-scripts/rig-autodispatch:382 (panel_token()), and rig/mcp/rig_ops.py:262 (_panel_token_script(), which even ships a small script as a string to read the file remotely rather than importing anything)."
  - "The architecture skill (.claude/skills/rig-architecture/SKILL.md) names the panel token as 'never print it' — a security-relevant value with four independent readers is more places for a leak or a stale-path bug to hide than one."
acceptance: "rig-stale-holds, rig-autodispatch and rig_ops.py all read the panel token through one shared read-only helper (either a shared module they can all import, or, if the three run in genuinely unreachable environments from each other per the architecture skill's per-host layout, one narrowed and exactly-duplicated read function with a comment pointing at rig/panelauth.py as the source of truth) instead of three independent reimplementations; each of the three still successfully authenticates a real panel API call after the change."
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 2
triage: "rig-stale-holds:109 reads the token path itself; no panelauth import in the three scripts (2026-10-13)"
---

# Five scripts read the panel-token file by hand

## Why
`rig/panelauth.py` already exists specifically to be the one place that knows the panel token's file
path, permissions and caching behaviour — its own comment explains it was split into its own file so an
escape inside `install.py`'s literal "does not survive being unescaped twice." Three other scripts
(`rig-stale-holds`, `rig-autodispatch`, `rig/mcp/rig_ops.py`) did not reuse it; each reimplements the read
independently. A change to the token's location, permission bits, or format (all defined once in
`panelauth.py`) is not guaranteed to reach any of the three.

## What changes
Check first whether `rig-stale-holds`, `rig-autodispatch` and `rig_ops.py` run in an environment that can
actually import `rig/panelauth.py` (they may run on different hosts/containers than `review-server`,
per the architecture skill's per-host layout — this was not verified in this pass). If they can:
consolidate to one shared read-only import. If they cannot (genuinely separate deployment units), narrow
each of the three to the exact same few lines as `panelauth.py`'s read path, with a comment naming
`rig/panelauth.py` as the source of truth, so a future change to that file is a five-minute grep-and-fix
instead of a silent miss.

## Out of scope
- Changing the token's storage format, rotation policy, or the write path — this is a read-side
  consolidation only.
- `rig_ops.py`'s broader shell-wrapper duplication is filed separately
  (`rig-repo-2026-09-29-rig-ops-defines-the-same-shell-wrapper-eight-times`).

## Depends on
None.
