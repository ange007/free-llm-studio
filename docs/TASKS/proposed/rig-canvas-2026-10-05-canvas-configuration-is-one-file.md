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

## Progress (2026-11-10)

**s0, the inventory (live, CT 109, read-only runs on 2026-11-10).** What each script sets and where its data lives now:

| script | sets on the canvas | its data | live check |
|---|---|---|---|
| canvas-llm-profiles | one LLM profile per gateway lane | derived from the gateway's lanes (not data to keep) | - |
| canvas-mcp-servers | the 4 MCP servers (serverkit, websearch, context7, conversation) | **canvas.json `mcp_servers`** (moved today) + rig.conf URLs | `--check`: 4 ok, 10 servers configured (6 by somebody else) |
| canvas-agent-profiles | the GUI agent profiles default/backend/frontend/lite (tools, MCP refs, condenser +25k) | **canvas.json `agent_profiles`, `full_prefix_extra_tokens`, `system_suffix_file`** (moved today) | no check mode (writes) |
| canvas-worker-profiles | the 6 worker/role profiles and their narrowed serverkit-* MCP entries | worker-tool-profiles.json (already a data file; canvas.json names it) | `--check`: 6 serverkit-* ok; **all 6 profiles would change `disabled_skills`** (drift: skills left on 01-workspace, agents, claude) |
| oh-suffix-patch.py / oh-skills-snapshot-patch.py | the settings' system-message suffix / skills snapshot | system-suffix.md, worker-suffix.md (canvas.json names them) | - |
| oh-hooks-apply | the pre_tool_use guard in each project's .openhands/hooks.json, sub-agent hooks | canvas-workspace/hooks.json | - |
| oh-topology-skill, oh-workspace-skill, oh-workspace-scan.py, oh-skills-lint | rendered skills | templates in oh-skills/ | - |
| oh-apply-config | runs the above in order | - | - |
| rig_origin.py | upstream worktree start-point workaround (stays, upstream bug) | - | - |
| rig-stack-env, oh-provision | stack .env files, a fresh host | rig.conf | - |
| canvas-verify | nothing (compare only) | a legacy backend that is gone | **26 of 27 "discrepancies", every legacy value null: a dead check, to delete at s2** |
| oh-conversation-monitor, oh-pending-flush, oh-sandbox-reap | - | - | no timer on 109 (only canvas-* and oh-context-meter timers are live) |

**Done today:** `devtools-stacks/etc-openhands/canvas.json` owns the canvas settings that were constants in code (agent profiles, the
condenser allowance, the MCP server table, the suffix and worker-profile file names); rig-ship installs it at /etc/openhands/canvas.json
(`ETC_OPENHANDS`, deploy_parity row), oh-provision copies it with every etc-openhands file. `canvas-agent-profiles` and
`canvas-mcp-servers` read it and their constants are deleted; `tests/test_room_floor_condenser_window.py` holds its
`full_prefix_extra_tokens` equal to `rigcore.dispatch.FULL_PREFIX_EXTRA_TOKENS`. JSON, not YAML: the readers are stdlib-only on 109.

**Left:** s1 `canvas-apply --check` (one diff of live against canvas.json + worker-tool-profiles.json, replacing canvas-verify); the
worker profiles' `disabled_skills` drift above (decide: apply, or keep the live sets in the file); s2 delete canvas-verify, the three
timer-less units and `rigcore/common/backend.py`; s3 upstream labels; the bridge's `rigcore.dispatch.TOOL_PROFILES` still keeps its own
room sets (the trims are already in worker-tool-profiles.json `rooms`).

## Progress (2026-11-10, second pass)

**Done:** `canvas-apply` (`devtools-stacks/host-scripts/canvas-apply`, shipped to CT 109 /usr/local/bin): `--check` is the read-only diff of the live
canvas against canvas.json (MCP servers, agent profiles incl. the condenser allowance, worker profiles, and the files canvas.json names), exit 1
when any differ; without the flag it runs the same three writers in the order their references need. `canvas-agent-profiles` gained its own
`--check` (nulls the canvas drops from a stored profile, such as `critic_api_key`, are not a difference). Live check on CT 109: 0 differences, 0
failures; the worker profiles' `disabled_skills` drift of the morning is gone (all 6 unchanged, 116/119 skills disabled). `canvas-worker-profiles`
reads its profile file and suffix file names from canvas.json (`worker_profiles_file`, `worker_suffix_file`), the shipped paths as fallback.
Deleted: `canvas-verify`, `oh-pending-flush`, `oh-sandbox-reap`, `oh-conversation-monitor` with their six units, their rig-ship rows, manifest rows
and ratchet entries (tests/test_canvas_apply.py proves nothing live names them). Not done on purpose: `rig-notify` and
`rig/state-backup-apphost.py` still carry `"oh-conversation-monitor": "rooms"` in a caller-category table, because four state-backup installers pin
rig-notify's md5 (a rebuild of them, `rig/state-backup/build.sh`, drops it), and one description string in `rigcore/panel/settings.py` (`notify_rooms`) names it (a text-only rigcore install would restart the bridge; drop it with the next real rigcore change); `canvas-verify` is still on CT 109 as /usr/local/bin/canvas-verify until removed by hand.

**Left:** s2 `oh-provision` and `oh-apply-config` call `canvas-apply` in place of steps 3b / 4e / 4e1 (and the rebuild drill uses it); the LLM
profiles, hooks, suffix patches and rendered skills are not in `canvas-apply` yet (they have no `--check`); `common/backend.py` and its 9 callers;
s3 upstream labels; `rigcore.dispatch.TOOL_PROFILES` (the bridge's room tool sets) is a code constant read by many tests and is the one that is not
moved: it needs its own change with `rigcore/install`; acceptance (4) 3,500 lines leaving the tree and (5) the rebuild drill are open.

## Progress (2026-11-10, third pass)

**Done:** `oh-apply-config` calls `canvas-apply` at its step 4e in place of the old 3b (`canvas-mcp-servers`), 4e (`canvas-agent-profiles`) and 4e1
(`canvas-worker-profiles`) lines, so a provisioning run and the daily check share one front door and one order (MCP servers, agent profiles, worker
profiles); `oh-provision` runs `oh-apply-config`, so it reaches it too. `canvas-llm-profiles --check` (each lane's profile exists, carries the lane's model and
the gateway's address, holds a key; the key is never read back) and `oh-hooks-apply --check` (the unchanged `ensure_*` functions run against a `filestore` whose
writers are no-ops, so the check cannot drift from the write) exist, and `canvas-apply --check` runs them first and last. A write run of `canvas-apply` still
runs the three config writers only: the LLM profiles (`oh-apply-config` step 3) and the hooks (4c) keep their own steps, so nothing is written twice.

**Left:** the suffix patches (`oh-suffix-patch.py`, `oh-skills-snapshot-patch.py`) and the rendered skills (`oh-topology-skill`, `oh-workspace-skill`) have no `--check`
(they patch live settings in place; a check is a second copy of each patch's anchor logic, not a mechanical addition); `rigcore/common/backend.py` and its 9 callers
(not a mechanical move: the callers read the backend switch's answer, so each needs its own look); s3 upstream labels; `rigcore.dispatch.TOOL_PROFILES`;
acceptance (4) and (5).

## Progress (2026-11-11)

**Done:** `oh-suffix-patch.py --check` (the comparison it already made, without the PATCH) and `oh-workspace-skill --check` (renders the template and the
on-demand section files, compares, writes nothing, skips the snapshot refresh) exist, and `canvas-apply --check` runs both after the hooks (`CHECKED`; a step
is found beside canvas-apply or in /usr/local/lib, a shell script runs under bash). No canvas restart is needed: both only read the settings and the files.

**Still left, with the reason:** `oh-skills-snapshot-patch.py` has no faithful check - the stored snapshot is the server's own rendering (front matter
dropped, on-demand sections as pointers): measured 2026-11-11 on CT 109, 28 of 31 stored skills equal their file body, `00-defaults` (5110 B against a
6174 B body), `01-workspace` (4247 / 5405) and `self-infrastructure` (6972 / 6976) do not, so a check would repeat the server's logic. `oh-topology-skill`
is in rig-ship's NOT_LIVE list and absent on CT 109 (`/usr/local/bin/oh-topology-skill`: no such file), so `oh-apply-config` step 4b1b is a silent no-op
there (`|| true`); shipping it is its own change. `rigcore/common/backend.py` and its callers: 19 modules, not mechanical (as before).
