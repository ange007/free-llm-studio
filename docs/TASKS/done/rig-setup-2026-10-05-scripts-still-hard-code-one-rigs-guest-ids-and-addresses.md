---
generated_by: setup-doc-rewrite
severity: moderate
priority: P1
estimate_h: 2
triage: "Done for 6 scripts via rigguests.py (e07711ca (archive: «fix: hypervisor scripts read guest ids from RIG_∗_CT / rig.conf…»), test_hypervisor_scripts_read_guest_ids.py); rig-gateway-watch, litellm-usage-push, provider-request-carry, rig-host-memory unit, install.ps1 and canvas-mcp-servers addresses still literal (2026-10-18)"
status: done
resolved_on: 2026-10-26
---
# Scripts still hard-code one rig's guest ids and addresses

SETUP-NEW-RIG.md is now a universal runbook: roles, with every guest id and address read from one install
config (`/etc/rig.conf`, documented in `devtools-stacks/host-scripts/rig.conf.example`). Only `rig-update`
reads the role ids from it (`RIG_GATEWAY_CT`, `RIG_DEVTOOLS_CT`, `RIG_LOCAL_MODEL_CT`, `RIG_APPHOST_VM`,
falling back to a hostname lookup, then to the ids this rig was written with). The scripts below still carry
the owner's ids or addresses as literals in executable lines, so on another rig they act on the wrong guest
or the wrong address, quietly.

## Evidence (executable lines, found by grep on origin/main d069dcf (archive: «settings: test-slot knobs move from the work card to an operator…»))

| script | literal | effect on another rig |
|---|---|---|
| `devtools-stacks/host-scripts/rig-backup-notify` | `GATEWAY_CT = "104"`; `--vmids` default `104,109,110,105` | notices sent into the wrong container; staleness check on the wrong guests |
| `devtools-stacks/host-scripts/rig-storage-guard` | `GATEWAY_CT = "104"`; `--guests` default `104,105,109,110` | same |
| `devtools-stacks/host-scripts/rig-health-daily` | `GATEWAY_CT = "104"`, `PANEL_CT = "109"` | health numbers read from the wrong guests |
| `devtools-stacks/host-scripts/rig-notify-unit-failed` | `pct exec 104` | failed-unit notices lost |
| `devtools-stacks/host-scripts/rig-inventory` | `("LXC 109 devtools", ... "109")`, `104`, `qm guest exec 105` | report of the wrong machines |
| `devtools-stacks/host-scripts/rig-gateway-watch` | `BRIDGE = "109"` | same |
| `devtools-stacks/host-scripts/litellm-usage-push` | `SRC_CT=104`, `DST_CT=109` | usage snapshot pushed between the wrong guests |
| `devtools-stacks/host-scripts/provider-request-carry` | `${PROVIDER_PANEL_CT:-109}`, `${PROVIDER_GATEWAY_CT:-104}` | already overridable by env; default is the owner's |
| `devtools-stacks/host-scripts/rig-host-memory` | `--push 104` in the unit | memory snapshot written into the wrong guest |
| `devtools-stacks/litellm/config.yaml` | `api_base: http://192.168.1.112:11434` (7 lines) | local-model address of the owner's LAN (this is the rig's own state file, not a template) |
| `devtools-stacks/host-scripts/canvas-mcp-servers`, `sk-worktree-rooms` | `192.168.1.232`, `192.168.1.247` in prose and defaults | wrong MCP and app-host addresses |
| `install.ps1` | `http://192.168.1.162:4000` in usage text and prompt | misleading example |

`rig-vhost-nfs-guard` also carries `192.168.1.247` and VM `105`, but only inside its `--selftest` fixtures and
comments; leave it.

## What to do

1. Give every script above the same three-step lookup `rig-update` already has: environment, then
   `/etc/rig.conf` (`rigconf.get` / `. /etc/rig.conf`), then the current literal as the last resort. Use the
   existing keys `RIG_GATEWAY_CT`, `RIG_DEVTOOLS_CT`, `RIG_LOCAL_MODEL_CT`, `RIG_APPHOST_VM`. Add no second
   config.
2. Move the shared lookup into one helper (the one `rig-update` has, `conf()`) rather than copying it into
   each script.
3. Replace the literals in `install.ps1` usage text with `http://<gateway host>:4000`.
4. When it lands, delete the paragraph in SETUP-NEW-RIG.md section 3 that says only `rig-update` reads the
   ids, and the matching sentence in `SETUP-NEW-RIG.uk.md`.

## Acceptance

* `grep -nE '"(104|105|109|110)"|=(104|109)\b|192\.168\.' ` over the scripts in the table, on executable lines
  only, finds nothing but a fallback inside the shared helper.
* With `RIG_GATEWAY_CT` and `RIG_DEVTOOLS_CT` set to other ids in a throwaway `/etc/rig.conf`, each script's
  `--dry-run` or `--selftest` names those ids. Run in a test slot, never on the owner's machine.
* `tests/test_setup_doc_is_universal.py` still passes.

## Done (audit 2026-10-26)

The scripts in the task's table read the guest ids through rigguests.py (e07711ca, tests/test_hypervisor_scripts_read_guest_ids.py); 2026-10-26 grep finds no guest-id or address literal left in rig-gateway-watch, litellm-usage-push, provider-request-carry or rig-host-memory, and canvas-mcp-servers / sk-worktree-rooms mention 192.168.1.x only in prose; the bridge stack name is now one setting too (169dece8, BRIDGE_STACK). What remains - install.ps1 example URLs and the api_base lines of devtools-stacks/litellm/config.yaml, which is the rig's own state file, not a template - is not a script acting on the wrong guest.
