---
id: rig-host-2026-09-24-a-rollback-from-pypi-drops-the-local-litellm-fixes
project: free-llm
source: reading
severity: minor
evidence:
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
