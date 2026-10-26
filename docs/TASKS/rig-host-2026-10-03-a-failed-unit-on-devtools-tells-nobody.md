---
id: rig-host-2026-10-03-a-failed-unit-on-devtools-tells-nobody
project: free-llm-studio
source: independent-review
severity: moderate
depends_on: []
evidence:
  - "grep OnFailure= /etc/systemd/system on 2026-10-03: 23 unit files on 104, 7 on serv1, 0 on 109. 109 runs
    the bridge's helpers, rig-autodispatch, room-outcome-audit, canvas-watch, canvas-lane-follow and
    room-failures."
  - "Failed right now: rig-stale-holds on 109 and 104 (exits 1 by design when it reports anything: '4
    hold(s) checked: 1 fresh, 3 stale-reported'), rig-mirror-drift on 109 (173 tracked files
    uncommitted), model-autoroute-apply on 104 (failed since 09-27), and rig-backup-stale-check and
    rig-storage-guard on serv1."
  - "Journal lines over 3 days: goal-watch 59,267, rig-autodispatch 39,285, provider-request-carry
    39,516, model-health 21,759, mostly unchanged-state passes."
  - "Units in devtools-stacks/ that list-timers shows on no host: oh-conversation-monitor,
    oh-pending-flush, oh-sandbox-reap, mega-revert-watch, shared-perms-guard (to verify with
    systemctl list-unit-files before deleting)."
acceptance: "(1) Every rig unit on 109 has OnFailure= pointing at the same notifier 104 uses, proven
  by a forced failure of a test unit producing one notice; (2) report-only jobs (rig-stale-holds,
  rig-mirror-drift) exit 0 when they only report, so `systemctl --failed` on 109, 104 and serv1 lists only
  real breakage, proven by an empty --failed list after the change, or one whose every entry has a filed
  task; (3) units in the repo that are installed on no host are moved to attic/ with a note."
generated_by: independent-review
proposed_on: 2026-10-03
priority: P1
estimate_h: 3
triage: "2026-10-19: s1 and s2 on installed (merge c470d996 (archive: «Merge branch 'fix/failed-unit-tells' into ship/batchA»), tests/test_rig_failed_units.py): rig-failed-units hook on every service of rig-ship's tables, 10-minute sweep, rig-stale-holds and rig-mirror-drift exit 0 after a report; systemctl --failed read empty on 109, serv1, 105 and 104 on 2026-10-19. Open: acceptance 3 (move the units installed on no host to attic/ with a reason; rig-ship NOT_LIVE only skips them) and the live proof of a forced failure of a transient unit producing one notice per host (tests prove it against shims only; awaiting live proof)"
---

# A failed unit on devtools tells nobody

## Why

109 holds the orchestrator's helpers and has no failure hook at all. Meanwhile two report jobs keep themselves permanently red, so a failed state carries no meaning anywhere. A watcher that dies on 109 is found only by noticing that nothing is happening.

## Stages

- **s1: OnFailure on 109.**
  - A drop-in `rig-onfailure.conf` for every `rig-*`, `canvas-*`, `room-*` and `sk-*` unit, using the same template unit as 104.
  - Prove it with one forced failure.
- **s2: exit codes.**
  - rig-stale-holds and rig-mirror-drift exit 0 after a successful report, and non-zero only when they could not check.
  - Clear the current failed states.
- **s3: dead units.** Verify with `systemctl list-unit-files` on all three hosts, then move the absent ones to `attic/` with a one-line reason each.

## Out of scope

- Journal volume. Worth a later pass: log only on change in goal-watch and rig-autodispatch.


## Progress (2026-10-03, not finished: stays in proposed)

- **s1 OnFailure on 109: delivered as an install script, not installed.** `rig/.a-failed-unit-on-devtools-tells-nobody.py`
  writes the `rig-notify@.service` template where the host has none (109 has the `rig-notify` channel but not the
  gateway's `rig-unit-failed`, so the template is a short sh formatter: unit, Result, last six journal lines with
  key-shaped text redacted) and a `rig-onfailure.conf` drop-in for every rig-, canvas-, room-, sk-, goal-, site-,
  model- and oh- service that has no OnFailure=. A dry run against the real `/etc/systemd/system` of 109 lists 19
  changes (template + 18 drop-ins). `--prove` forces one failure of a transient unit and checks the notifier ran
  (sends one real notice). Dry-run selection is tested (`tests/test_a_failed_unit_on_devtools_tells_nobody.py`).
  Measured today: `systemctl --failed` on 109 is EMPTY (the failed units named in the evidence are on 104 and
  serv1, or have cleared).
- **s2 exit codes: rig-stale-holds done.** `main()` exits 0 after a report it made; `--strict` keeps exit 1. Test
  `test_main_exits_zero_after_reporting_a_stale_hold_and_nonzero_only_with_strict` fails on the old code.
  Installer for the live copies on 109 and 104: `rig/.rig-stale-holds-exits-zero-after-a-report.py` (anchored, backup,
  drift check against the repo copy; verified on 109 against the origin/main file: byte-equal). `rig-mirror-drift`
  is not in the repo (no file under devtools-stacks), so it is NOT done; `model-autoroute-apply` (104) and the
  serv1 units were not touched.
- **s3 dead units: not started** (needs `systemctl list-unit-files` on all three hosts first).
- Acceptance (1) needs the install plus `--prove`; (2) needs the two units cleared and `--failed` empty on all
  three hosts; (3) is open.

## Progress (2026-10-18, branch fix/failed-unit-tells)

Measured read-only before the change (`systemctl --failed`, OnFailure= holders, 4 days of PID 1 journal):

| host | failed now | OnFailure= | failures in 4 days |
|---|---|---|---|
| CT 109 | none | 19 units, 18 rig services without | rig-mirror-drift x11 (exit 1 by design), rig-autodispatch x8, sb8-vartest x3, room-superseded-close x1 |
| LXC 104 | model-autoroute-apply (since 10-18 05:58; told: 3 notices on record) | 21 units | litellm x74 (stop timeouts), rig-stale-holds x7 (no hook: nobody told), model-repair x1, model-autoroute-apply x1 |
| serv1 | none | 8 units (own `50-notify-on-failure.conf` on three) | none |
| VM 105 | none | none (no template either, 14 rig units) | mega-revert-watch x1 |

What changed (replaces `rig/.a-failed-unit-on-devtools-tells-nobody.py`, which only covered 109 and is deleted):

- `devtools-stacks/host-scripts/rig-failed-units` (`tell`, `sweep`, `coverage`, `wire`) on all four hosts; `rig-notify@.service` is one
  template everywhere (also new on serv1 and 105) and runs `tell`.
- The hook is laid by rig-ship from its own tables (`ONFAILURE_SHARED`): `<unit>.service.d/10-rig-onfailure.conf` for every `.service`
  of every host. `oh-provision` does the same for every unit the mirror ships (no name-prefix list).
- `rig-failed-units.timer` sweeps `systemctl --failed` every 10 minutes and reports, in one notice, units failed for over 3 minutes that
  `tell` never saw; `wire` covers units no repo file describes.
- `rig-mirror-drift` exits 0 after it reported (`--strict` keeps 1), like `rig-stale-holds`.
- Still open: acceptance (3), the attic move of units installed nowhere (rig-ship's `NOT_LIVE` already skips them with a reason); and
  the live proof (a forced failure of a transient unit on a host after the install) - the tests prove it against shims only.

## Audit 2026-10-26 (PARTLY)

Met: acceptance 1 in code and tests (rig-failed-units hook, tests/test_rig_failed_units.py) and acceptance 2 measured 2026-10-26: `systemctl --failed` is empty on serv1, CT 109 and CT 104. Remains: acceptance 3 (units installed on no host moved to attic/ with a reason; rig-ship NOT_LIVE only skips them) and the forced-failure proof of one notice per host.
