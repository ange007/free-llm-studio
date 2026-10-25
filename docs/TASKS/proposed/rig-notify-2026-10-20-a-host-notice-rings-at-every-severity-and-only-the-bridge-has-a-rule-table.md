---
id: rig-notify-2026-10-20-a-host-notice-rings-at-every-severity-and-only-the-bridge-has-a-rule-table
project: free-llm-studio
source: measurement
severity: moderate
evidence:
- owner decision 2026-10-20: "Telegram rings only for what needs me - cards that need my decision and real failures; room progress goes
  silent". `fix/telegram-only-what-needs-the-owner` puts that in ONE table for what the bridge says (`rigcore.common.noticerules.RULES`,
  read by `notify.notice_gate`) and in `rig-notify --silent` for its one new caller (`rig-health-daily --morning`).
- `devtools-stacks/litellm/rig-notify` `_send_one` still posts every other notice with a sound: `/var/lib/rig-notify/notices.jsonl`
  (CT 109, 2026-10-14 .. 10-19, 6 days, 387 events): 202 `sent` (severity warning 178, urgent 22, critical 1, info 1), 185 `muted` by
  the panel's switches; sent by source: rig-autodispatch 86, room-outcome-audit 43, review-server 28, shared-checkout-write-watch 27,
  rig-overseer 5, pytest 5, merge-crosscheck 4, canvas-watch 2.
- `pytest` appears as the source of 5 `sent` rows, all "paused rooms released" (kind `released:ea78bf37 on pie-js`, from the
  hypervisor and 109): not a test, a caller mis-read from the process tree (`rig-notify caller()`); pass `--source` there.
- notices about a room or a task that go through the bridge's spool already follow the table (silent unless `critical`/`urgent`);
  the notices said straight from 104, 105, serv1 and 109's own scripts do not.
acceptance: the rig-notify senders that are not a failure of a unit or a guard (`rig-overseer`, `released_pauses`, `merge-unrecorded`,
  `committed_no_writeup`, `no_key`, `refused`, `stale-*`, `scout-assumed-*`) pass `--silent` or are given a `kind` the sender maps to
  silent by data (a small table beside `SOURCE_CATEGORY`, not an `if source ==`); `unit-failed:*` from a unit that really failed and
  every `critical` notice still ring. The same rule appears once in docs/OPERATOR.md ("Telegram rings only for what needs the owner").
  Measured after a day: the share of `sent` rows that rang is the share of failures, not all of them.
generated_by: operator
proposed_on: 2026-10-20
priority: P3
estimate_h: 2
---
