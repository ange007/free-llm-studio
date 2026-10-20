# Panel: what goes where (2026-09-29)

This builds on docs/research/2026-09-29-panel-ux-audit.md. That audit found the five-page structure
sound and its visual defects fixed (9ab5d04 (archive: «fix: the panel's nav works on a phone, rows no longer fire the wrong…»)). This document is about **data and division**: what the
owner has to know, and where the panel should say it. The input is what the operator had to dig out by
hand on 2026-09-28/29, because the panel did not show it.

## What had to be dug out by hand, and from where

| Question the owner asked | Where the answer really was | Should be on |
|---|---|---|
| "11 need me - where is auto-merge?" | `automerge_conditions()`, run as python inside the oh-telegram container | the task page / card: the merge checklist, live |
| "why didn't the other tasks get the green light?" | `review_findings` in run-snapshots/*.goal.json | the task page: review rounds with findings and the model per round |
| "why is nothing dispatched?" | `journalctl -u rig-autodispatch` (breaker, lane pause, pool "0 eligible, 13 held...") | a rig status strip plus a per-task "why not dispatched" line |
| "can I see the current demo?" | `docker ps` on VM 105, `sk-run up` output | an apps and demos page |
| vicus answered 502 for ~80 min | curl on 105 | an apps page with a live probe, plus a notice |
| "are the agents really working?" | ListAgents, file mtimes, `docker logs` | room rows with activity: last event age, calls, lane/model, gave-up flag |
| a note sent to a dead attempt | actions.log | the task page: attempts timeline, a single "latest" |
| spam in notices | notices.jsonl | notices triage (filed) |

## Proposed division

```
/                Потребує мене   only decisions that are the owner's (merge where auto-merge is off or
                                 refused, an overlap with the owner's files, a question to the owner, a task
                                 the rig has given up on). Each row has one line: why it is mine, what to do.
                 У роботі rig    collapsed: everything whose next actor is the rig (auto-fix round,
                                 escalation, review running, gate running, auto-merge countdown).
/task/<project>/<id>   NEW entity page, one per task
                 header          status, who acts next, branch, base, latest attempt
                 timeline        attempts -> rooms -> review rounds -> fix rounds (lane/model each),
                                 gate runs (tests / validate / lint / autofix / hygiene), merge, demo rebuild
                 merge checklist automerge_conditions() live, each line pass/fail with its reason
                 files / diff    as today on /
                 actions         the same buttons as the card, in one place
/tasks           project ledger (as is) + per task a "why not dispatched" line from the dispatch pool,
                 stages grouped under their umbrella (depends_on / blocked_on shown as a chain)
/dash
  Стан rig       NEW top strip: breaker (tripped? why, reset), lane pause, gateway down, paid purse,
                 dispatch pool summary (eligible / held / excluded, with reasons), agents running now
  Кімнати        live rooms: project, task, lane/model, calls, tokens, budget, last activity age,
                 gave-up and stuck flags, resume/escalate buttons
  Маршрутизація  as is
  Історія        as is (+ throughput: merged per day, dispatch-to-merge)
  Моделі         later: the rig's own outcome rating (model-outcomes, deferred by the owner)
/apps            NEW: live apps (kontrl, vicus) with a probe (status, latency, last change) and demos
                 (URL, built commit, fresh or N behind or build failed, rebuild)
/proposals       filed: rig-panel-2026-09-27-the-owner-can-read-and-decide-proposals-in-the-panel
/providers, /settings   as is
```

The principles follow what CI and ops consoles do: an inbox that holds only what is mine; one entity
page per unit of work, with a timeline; every "no" carries its reason; freshness is shown next to
every number.

## Task files

1. rig-panel-2026-09-29-the-inbox-counts-the-rigs-own-work-as-mine
2. rig-panel-2026-09-29-a-task-has-no-page-of-its-own
3. rig-panel-2026-09-29-why-not-merged-is-only-visible-from-a-python-shell
4. rig-panel-2026-09-29-why-nothing-is-dispatched-is-only-in-the-journal
5. rig-panel-2026-09-29-live-apps-and-demos-have-no-page
6. rig-panel-2026-09-29-a-room-list-cannot-tell-working-from-stuck-or-given-up
7. rig-panel-2026-09-29-stages-do-not-show-under-their-umbrella

Order: 1 and 3 first (they answer "why does this need me"), then 4 and 6 ("is the rig working"),
then 2 (it folds 1 and 3 into one page), then 5 and 7.
