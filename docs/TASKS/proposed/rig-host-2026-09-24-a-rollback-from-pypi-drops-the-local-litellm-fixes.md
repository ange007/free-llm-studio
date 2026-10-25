---
id: rig-host-2026-09-24-a-rollback-from-pypi-drops-the-local-litellm-fixes
project: free-llm-studio
source: reading
severity: minor
evidence:
  - "2026-10-25 evening, rig-update litellm --dry-run on serv1 (installed 1.99.0, latest 1.106.4): the gateway database has NO prisma migration ledger and its live schema differs from 1.99.0's schema.prisma (LiteLLM_ProxyWorkerHeartbeat, LiteLLM_DailyGuardrailUsageUnits and columns of the ShadowEval tables). So even a same-version --reinstall writes the ledger (baseline step) and creates tables (migrate deploy), and a forced failure restores the database from the dump. The live proof was NOT run: it is a database change, and the owner had agreed to a restart only. Do it as the first step of the next real LiteLLM upgrade, in an idle window."
  - "Read from `devtools-stacks/host-scripts/rig-update` (`c_rollback`, 2026-09-24): the rollback first
    puts back the hard-linked tool environment from the backup, and that copy still carries the local
    fixes. If that copy does not give back the expected version, it `uv tool install`s the old version
    from PyPI and runs `prisma generate`. It never runs the `--post-install` scripts, so a rollback on that
    path brings back a pristine 1.99.0, and with it `'Prisma' object has no attribute '_Prisma__engine'`
    (docs/TASKS/done/rig-model-2026-09-14-prisma-engine-death-crash-loops-the-gateway-every-2-3-minutes.md)."
  - "Today the host side only logs a warning when that happens (`[!!] the rollback reinstalled ... WITHOUT
    the local fixes: run ... then litellm-reload --force`), added with litellm-local-fixes. Never run: the
    throwaway proof of 2026-09-24 did not exercise a rollback."
acceptance: "`rig-update litellm <v> --post-install <script> --force-fail verify` on a throwaway whose
  hard-linked backup is made unusable (so the PyPI path is taken) ends with the old version running AND
  `litellm-local-fixes --check` rc 0 inside it, without a person running anything."
generated_by: reading
proposed_on: 2026-09-24
priority: P2
estimate_h: 2
triage: "rig-update:1959 only warns after rollback; no post-install inside rollback (2026-10-13)"
---

# A rollback that reinstalls from PyPI drops the local LiteLLM fixes

This is rare: the rollback's first choice, the `cp -al` backup, keeps the fixes. The fallback is the one
that loses them, and it only runs when something has already gone wrong. The fix is to push and run the
same `--post-install` scripts inside the rollback, before its `systemctl start`. That means the agent's
rollback has to either receive the scripts' content in its payload, or be split so the host can run them
between the reinstall and the start.

## Status 2026-10-25 (code done, the live proof of the acceptance is not)

`rig-update` (litellm): the `--post-install` scripts are pushed into the gateway once, before the backup (a push that fails
refuses, nothing changed), as `/tmp/rig-update-post-<i>-<name>`, and removed in the `finally`. One agent function, `post_install`,
runs them for both: the upgrade calls it as the `post_install` agent command before migrate/restart, the rollback (`c_rollback`)
after the tool environment is back (hard-linked copy or PyPI reinstall) and before `systemctl start`. On the hard-linked path the
scripts are a no-op (litellm-local-fixes writes through os.replace, so the backup's inodes are never touched). Scripts that fail
make the rollback `ok: false` with `[!!] the local fixes could not be put back: litellm <v> starts without them` in its steps
and in the owner's notice ("THE ROLLBACK DID NOT VERIFY"); the proxy is still started. The old `[!!] ... WITHOUT the local
fixes: run ...` warning that asked a person to do it is gone. Tests: tests/test_rig_update_litellm_rollback.py (the agent's
real `c_rollback` with host calls stubbed: PyPI path order install -> post-install -> start; hard-link path; failing script).

Left for the acceptance: the throwaway run `rig-update litellm <v> --post-install <script> --force-fail verify` with the
hard-linked backup made unusable, then `litellm-local-fixes --check` rc 0 inside it. It needs a throwaway gateway guest and was
not run here (no host may be changed by this pass).
