---
id: rig-host-2026-10-05-six-audits-become-one-outcome-record-and-one-report
project: free-llm-studio
source: independent-review
severity: moderate
depends_on: []
evidence:
  - "docs/research/2026-10-05-structural-review.md §1.1 H and §3.1 item 5: six tools classify the same room
    outcomes, each with its own state: room-outcome-audit (1,708 lines), room-failures (1,074),
    model-outcomes (713), rig-overseer (1,099, 'read what the six watchdogs already wrote'),
    rig-health-daily (337), rig-health (306), plus rig-stale-holds (685)."
  - "room-failures already writes the classified per-room record: /var/lib/review-server/room-failures.jsonl
    (1.27 MB on 109, 2026-10-05)."
  - "Live timers on 109 for these: room-outcome-audit, room-failures, room-failures-digest, model-outcomes,
    rig-overseer, rig-stale-holds; on 104: rig-health, rig-stale-holds."
acceptance: "(1) One outcome record per ended room (the room-failures.jsonl schema, renamed if useful) is
  the only per-room outcome store; model-outcomes.json, room-audit.json and the overseer's state are no
  longer written; (2) one `rig-report` (daily, plus on demand) prints what the six tools printed that the
  owner used, from that record, the goal records and the gateway spend log, and sends it through rig-notify
  once a day; (3) room-outcome-audit's acting half (delete or re-dispatch a room that 'finished' and wrote
  nothing) runs as one duty inside the rig-core loop, not as its own timer, and only when the gate's
  check: verdict is absent; (4) the six scripts and their timers are removed in the same install, with
  total lines down by at least 4,000; (5) one week live: the daily report arrives every day, no room is
  deleted or re-dispatched by two paths, and the panel's model ranking reads the same numbers as before
  (+/- rounding) on the first day."
generated_by: independent-review
proposed_on: 2026-10-05
priority: P2
estimate_h: 14
triage: "no `rig-report`; six audit scripts remain (2026-10-13)"
---

# Six audits become one outcome record and one report

## Why

Every post-hoc question about a room ("why did it fail", "which model is good", "is the rig healthy", "is a hold stale") grew its own script, timer and state file. They read the same events and disagree at the edges. Folding them into one record and one report deletes about 4.5k lines on a read-only path. That is the lowest-risk large cut after the comment cleanup.

## Stages

- **s0: inventory.** For each of the six tools, list what it prints or sends and who reads it: the panel, Telegram, or another script. Anything nobody reads is not ported.
- **s1: the record.** Make the room-failures record carry the fields the others compute (served models, outcome class, check verdict, rounds, cost) and write it at the ending, from the supervisor.
- **s2: `rig-report`.** One script over the record plus the spend log, with sections: outcomes per model and lane, failures by class, stale holds, health. Owner-facing text goes through rig-notify.
- **s3: the acting half.** Move room-outcome-audit's "finished but wrote nothing" action into the loop as a duty. This waits for the step-18 single supervisor if that has not landed yet.
- **s4: delete.** Remove the scripts, the timers on 109 and 104, and their state files (after a backup), in one install.

## Out of scope

- The gateway's spend snapshot (`model-usage-json`, `litellm-usage-push`). These are the carrier, not an audit.
