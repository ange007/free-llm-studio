---
id: rig-host-2026-09-29-a-crashing-usage-generator-stops-every-room-without-a-word
project: free-llm
source: measurement
severity: important
evidence:
  - "2026-09-29 13:33-15:54 EEST: /usr/local/bin/model-usage-json on gateway 104 crashed on every run
    (TypeError float / dict at allowances(), line 415), after a25edbf (archive: «fix: a pin and a capacity cap both matched the wrong kimi-k3 by…») changed a model_capacity entry to a
    mapping. Fixed by 4332684 (archive: «fix: a model_capacity entry written as a mapping no longer crashes…») (core c3be827)."
  - "litellm-usage-push on serv1 runs the generator as `pct exec 104 -- ... model-usage-json >/dev/null
    2>&1` and then carries the old /etc/litellm/usage.json as if nothing happened. The unit reported
    'Deactivated successfully' every 15 min."
  - "rig-autodispatch refused every tick for 2 h 20 min: 'the usage snapshot is 139 min old (limit 60) -
    the day's spend is a guess, so no room starts on it'. The only sign was in its journal; no notice,
    and nothing on the panel."
acceptance: "litellm-usage-push fails its unit (non-zero exit, so rig-notify-unit-failed fires) and raises one
  warn notice with the generator's last stderr line when model-usage-json exits non-zero or leaves
  usage.json older than 30 min; the panel's rig-status strip (rig-panel-2026-09-29-why-nothing-is-dispatched-is-only-in-the-journal)
  shows the snapshot age; proven by a test with a failing stub generator and one live run."
generated_by: measurement
proposed_on: 2026-09-29
---

# A crashing usage generator stops every room without a word

The dispatcher was right to refuse on a stale snapshot. The failure is that the one component that
knew why, the generator, was silenced by its own caller.

## Outcome (rig, 2026-09-30) - VERIFIED

Fixed in `devtools-stacks/host-scripts/litellm-usage-push`: the generator call now captures stderr to a
temp log instead of discarding it, and two independent checks - the `pct exec ... model-usage-json` exit
code, and `usage_age_min()` reading the pulled snapshot's own `written` field (same pattern
`json_version()` already used for `version`) - each set a `GEN_PROBLEM` flag. Every other transport this
script carries (config.yaml, providers.yaml, guard.json, the model-watch report, notices, panel settings)
still runs regardless, since none of them depend on the generator; the script now exits 1 at the very end
when `GEN_PROBLEM=1`, so its own `OnFailure=` fires. `notify_gen_problem()` sends one
`rig-notify --severity warning --source litellm-usage-push --kind usage-generator-problem` naming the
generator's last stderr line and/or the snapshot's age (CT 104 first, this host's own rig-notify as a
fallback - same convention as `rig-backup-notify`'s `notify()`). `devtools-stacks/systemd/
litellm-usage-push.service` gained `OnFailure=rig-notify@%n.service` - it had none before, the same gap
that let this unit "succeed" every 15 minutes while quietly carrying a stale snapshot.

Tests: `tests/test_litellm_usage_push_reports_generator_failure.py` (5 tests, all against the real script
via a fake `pct` on PATH) - a healthy run notifies nothing and exits 0; a generator crash and an
independent stale-but-"successful" run each send exactly one warn notice and exit non-zero;
`test_pre_fix_script_hides_the_crash_and_exits_zero` proves the regression by running the identical
crash scenario against `HEAD`'s pre-fix script text (`conftest.git_show`) - exit 0, no notice, as the
task's own evidence measured live. `tests/test_patch_scripts.py` and `tests/test_patch_scripts_stay_small.py`
pass for the new `rig/.a-crashing-usage-generator-stops-every-room-without-a-word.py`.

Live: patch script installed on serv1 (`ssh root@192.168.1.152`), both anchors matched exactly once,
md5 after install `eab7f17f221e30a685e9e7edfb8bfb32` (litellm-usage-push) and
`3321b3fbbf903e01e6ca95cd5b9883bd` (litellm-usage-push.service) - equal to the repo copies. Re-running the
patch script prints "already patched" for both files (idempotent). `systemctl daemon-reload` ran;
`systemctl show litellm-usage-push.service -p OnFailure` now reads
`OnFailure=rig-notify@litellm-usage-push.service.service`, the identical expansion shape
`rig-host-memory.service` already carries (confirmed live) - not a new problem, the same working
convention.

Forced-failure live proof: renamed `/usr/local/bin/model-usage-json` on CT 104 aside, ran
`/usr/local/bin/litellm-usage-push` by hand on serv1 - exit code 1, stdout showed
`usage-snapshot generator failed on 104 - pushing whatever is already there (bash: line 1:
/usr/local/bin/model-usage-json: No such file or directory)`, and
`/var/lib/rig-notify/notices.jsonl` on CT 104 gained a `"kind": "usage-generator-problem"`,
`"severity": "warning"` row carrying that exact stderr line. Restored `model-usage-json` immediately
(md5 `59fa65913ef3778da782cce212830b83` unchanged before/after), then ran the script clean once more:
exit 0, snapshot refreshed, no notice.

The panel's own snapshot-age display (rig-panel-2026-09-29-why-nothing-is-dispatched-is-only-in-the-journal)
is a separate task, not touched here - out of scope, named in this task's own acceptance as another
task's id.
