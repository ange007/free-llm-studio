---
id: rig-host-2026-10-03-model-outcomes-is-stale-and-no-timer-runs-it
project: free-llm
source: measurement
severity: minor
evidence:
  - "109 `/var/lib/review-server/model-outcomes.json` last written 2026-10-01 12:32; `/usr/local/bin/model-outcomes` installed 2026-10-01 12:26 (md5 ac2e0ddb319e2ff776f939fa90054a44 = origin/main); `systemctl list-timers --all` on 109 lists no model-outcomes timer (room-failures.timer and room-failures-digest.timer exist)."
  - "The file's own docstring says `no timer installed` on owner instruction of 2026-09-29, while agents were being made to work; the table is the input the planner and panel work toward, and it was a day and a half old."
acceptance: "model-outcomes.service and model-outcomes.timer are in devtools-stacks/host-scripts, installed on 109, the timer is enabled and fires every 3 h, the service holds a flock so two runs never overlap (proved: a second `flock -n` on the lock while the first runs does not run the command), and the json is rewritten by a timer-started run."
generated_by: claude (host-fixes agent)
proposed_on: 2026-10-03
---

## What changed

- `devtools-stacks/host-scripts/model-outcomes.service`: oneshot, `ExecStart=/usr/bin/flock -n -E 0 /run/model-outcomes.lock /usr/local/bin/model-outcomes`, TimeoutStartSec=1200. `-E 0` makes an overlapping start a quiet no-op rather than a failed unit.
- `devtools-stacks/host-scripts/model-outcomes.timer`: `OnBootSec=15min`, `OnUnitActiveSec=3h`, same shape as room-failures.timer.

## Out of scope

The script itself, the panel table, and `model-plan`'s read of the score.

## Outcome

Units installed on 109 in /etc/systemd/system (service 8dbe7cfccd148fbb0c831e6b605f7f5e, timer c01b149d18a35896188671c02b739ed0, equal to the repo),
`systemctl enable --now model-outcomes.timer`; the timer fired at once (its boot offset was long past) and started
the service at 19:52:19 UTC. Overlap proved live: while that run held the lock, `flock -n -E 77 /run/model-outcomes.lock echo RAN` exited 77 without running.
That first run did NOT finish: it blocked in an NFS RPC (state D, wchan rpc_wait_bit_killable) because the share from VM 105
stopped answering (VM 105 `io-error`, local-lvm thin pool at 100%, see the report), so the json was not rewritten yet. Whether
it completes, and the new json's timestamp, are recorded in the final report; the acceptance's last clause is met only if that
report says so.
