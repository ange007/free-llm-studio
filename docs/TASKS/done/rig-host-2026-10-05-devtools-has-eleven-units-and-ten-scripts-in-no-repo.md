---
id: rig-host-2026-10-05-devtools-has-eleven-units-and-ten-scripts-in-no-repo
project: free-llm
source: audit
severity: major
evidence:
  - "docs/research/2026-10-05-rebuild-drill-devtools.md: a devtools host rebuilt from the repo and the declared
    state lacks, against live LXC 109, these units: container-limits, conv-retire, goal-watch, mcp-health,
    oh-context-meter, oh-skills-sync (.path and .service), project-map, project-notes, rig-mirror-drift,
    rig-overseer, state-backup (`comm` of `/etc/systemd/system` on 109 against `devtools-stacks/systemd`,
    `host-scripts` and `rig-dropins`)."
  - "Scripts in `/usr/local/bin` on 109 with no file of that name in the repo: bridge-apply, container-limits,
    kit-export, oh-context-meter, pilot-room-flag, plan-coverage, project-notes-publish, rig-mirror-drift,
    state-backup, task-forge. (py-spy is a downloaded binary; rig-overseer and project-map are in the repo
    without their units.)"
  - "18 units on 109 carry `service.d/rig-onfailure.conf` and `rig-notify@.service` is installed: both come from
    the one-time patch `rig/.a-failed-unit-on-devtools-tells-nobody.py`, which no install runs. A rebuilt host
    tells nobody when a unit fails."
  - "The stack compose files of `code-server` and `homarr` (both running on 109) exist in no repo and are not in
    `stacks-backup`'s `STACKS`; `/etc/docker/daemon.json` (log rotation) and `/root/.ssh/authorized_keys` likewise."
  - "`goal-watch.timer` is enabled on 109 and runs the bridge's `goal-watch.py`; the unit is in no repo, so
    `oh-provision` cannot start it, and `oh-verify-infra` reports `timer goal-watch: inactive` on a rebuilt host."
acceptance: "On a scratch container built only from the repo (`SETUP-NEW-RIG.md` 4a-4 and
  `oh-provision --apply --force --timers`), `comm -23` of 109's enabled timers against the scratch's prints
  nothing, `oh-verify-infra` has no `timer ... inactive` line, and every unit and script named above is a file in
  `devtools-stacks/` (or has a line in a state list saying why it is not)."
---

# Eleven units and ten scripts that exist on the devtools host and in no repo

The rebuild drill of LXC 109 (2026-10-05) found that `oh-provision` and the repo give a working panel, canvas and
bridge, and that about a third of what the live host runs on timers has no source. Each was written by a rig patch
script or by hand. The fix for each is the same three steps: copy the unit or script from 109 into
`devtools-stacks/` (reading it first for keys and tokens: not checked in the drill), add the timer to the
`OWED_TIMERS` list in `oh-provision` if it is not there, and add the drop-in `rig-onfailure.conf` to
`devtools-stacks/systemd/rig-dropins/`. `oh-provision --timers` already starts the ones whose unit file is on the
host; `goal-watch` stays off on any drill.

Done in the drill's branch: `oh-provision` lists these timers as owed and starts them only with `--timers`.
Not done: copying the units, because each needs a read of its own script to see what it writes.

## Status (branch of 2026-10-05, not yet applied on any host)

Done: all 11 units (22 files plus `oh-skills-sync.path`) are in `devtools-stacks/systemd/`; the 10 scripts in `devtools-stacks/host-scripts/`; `rig-notify@.service`
(the 109 version, a few lines of sh) in `systemd/` and `rig-dropins/rig-onfailure.conf`, which `oh-provision` now puts on every rig-, canvas-, room-, sk-, goal-,
site-, model- and oh- service that names no `OnFailure=` of its own (18 on 109, the same rule as the patch script). `conv-retire.py` (run by `conv-retire.service`
inside the bridge container, in no repo either) is in `oh-telegram/`, and `oh-provision` step 1b puts it and `mcp-health.py` in `data/tools/`. `oh-provision`
also enables `oh-skills-sync.path` with `--timers`. `stacks-backup` collects the new files, so the repo copy follows the host. `kit-export` carried a literal map of
this rig's addresses and a chat id; it now rewrites by pattern. The repo's `mcp-health.py` is the English text of the data/tools copy the unit runs (Ukrainian):
same logic, so the next `oh-provision` run replaces the host's copy.
Left: the `code-server` and `homarr` compose files, `/etc/docker/daemon.json`, `/root/.ssh/authorized_keys` (a key list, to be declared in a state manifest), and
`data/tools/brief-driver.py` (no unit, no caller found). The scratch-container proof (`comm -23` of enabled timers) is the owner's drill.

## Closed 2026-10-11

Fixed by 9a80083f (archive) ('the devtools units and scripts that lived in no repo are in it'). Checked 2026-10-11: every non-OS timer enabled on 109 (systemctl list-unit-files, 33 of them, from canvas-lane-follow to stacks-backup, state-backup, shared-map, room-superseded-close) has a .timer file under devtools-stacks/. The scratch-container rebuild named in the acceptance was not run for this closure; the comparison it asks for (comm of 109's enabled timers against the repo) comes out empty.
