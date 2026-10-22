---
id: rig-model-2026-09-29-three-gateway-scripts-bypass-rigconf-for-the-projects-root
project: free-llm
source: measurement
severity: moderate
evidence:
  - "devtools-stacks/host-scripts/rigconf.py's own docstring: 'Ten scheduled scripts carried /mnt/mega as a literal ... on a colleague's rig each of them walks an empty directory and reports success: backups of nothing, a shared-code map with no projects, a skill linter that finds no skills. Nothing fails loudly, which is what makes it worth fixing rather than documenting.' rigconf.get(name, fallback) layers env var -> /etc/rig.conf -> literal fallback specifically to end this bug class."
  - "devtools-stacks/litellm/model-context-bench:54 — PROJECTS = \"/mnt/mega\" with no fallback chain at all."
  - "devtools-stacks/litellm/rig-inventory-local:25-26 — SHARED = [\"/mnt/mega/free-llm/devtools-stacks\", \"/opt/data/cloud/mega/Domains/free-llm/devtools-stacks\"], a literal two-path list rather than one rigconf.get() call."
  - "devtools-stacks/litellm/model-budget:27 — METER = \"/mnt/mega/free-llm/measurements/context-meter.tsv\"."
  - "devtools-stacks/host-scripts/project-map:435-441 — projects_root() hand-parses /etc/rig.conf line by line for PROJECTS_ROOT=, duplicating rigconf.get()'s own logic (already imported and used elsewhere in the file's own directory) instead of importing it."
acceptance: "model-context-bench, rig-inventory-local and model-budget each resolve their path through rigconf.get(\"PROJECTS_ROOT\", \"/mnt/mega\") (matching the pattern already used in shared-map-gen, oh-hooks-apply and shared-checkout-write-watch); project-map's projects_root() imports rigconf.get instead of re-parsing /etc/rig.conf; all four scripts still run to completion with their existing output unchanged on the current rig (where PROJECTS_ROOT is in fact /mnt/mega)."
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 1
triage: "model-context-bench:55 `PROJECTS=\"/mnt/mega\"`; model-budget:34, rig-inventory-local:25 hardcode; 3 of 4 remain (2026-10-13)"
---

# Three gateway scripts bypass rigconf for the projects root

## Why
`rigconf.py` exists precisely because ten scripts once carried `/mnt/mega` as a bare literal, and that
class of bug is dangerous exactly because it fails silently (a wrong root walks an empty directory and
reports success rather than erroring). That fix was not applied everywhere: three scripts in
`devtools-stacks/litellm/` and one in `host-scripts/` still carry the literal, or reimplement the config
read rigconf.py already does. On a second rig (the stated goal of `rigconf.py`'s own docstring and of
`SETUP-NEW-RIG.md`), these four would silently no-op or read the wrong tree.

## What changes
- `model-context-bench`, `rig-inventory-local`, `model-budget`: replace the literal path assignment with
  `rigconf.get("PROJECTS_ROOT", "/mnt/mega")` (same fallback value, so behaviour on this rig is
  unchanged).
- `project-map`: replace the hand-rolled `/etc/rig.conf` parse in `projects_root()` with an import of
  `rigconf.get`.

## Out of scope
- Any other hardcoded address or path found during this audit that was not confirmed to bypass an
  existing fallback convention (see the audit's §3 note on the 57-file `192.168.1.x` grep, most of which
  turned out to be comments, not runtime values).
- The `CANVAS_URL`/`CANVAS_BASE_URL` naming and port inconsistency noted in the audit — a separate,
  not-yet-scoped question about which port is actually live.

## Depends on
None. Purely mechanical, matches an established and already-used pattern in the same directories.

## Done (2026-10-22, audit F11)
Re-measured at `2e83230e6`: `model-context-bench` and `model-budget` no longer carry the literal (their pinned core copies, `core/litellm/`, read it from rig.conf);
`project-map` `projects_root()` calls `rigconf.get` (the hand parse is gone); `rig-inventory-local` (both copies, `litellm/` and `host-scripts/`, identical) now reads
`PROJECTS_ROOT`, `APP_HOST_PROJECTS_ROOT` and `KIT_DIR` through a guarded `rigconf` import, with this rig's paths as the fallback. What other scripts still repeat
the `"/mnt/mega"` default is filed in `docs/TASKS/proposed/rig-host-2026-10-22-canvas-and-projects-root-literals-kept-by-hosts-without-rigcore.md`.
