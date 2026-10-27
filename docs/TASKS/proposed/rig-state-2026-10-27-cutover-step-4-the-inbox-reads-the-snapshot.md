---
id: rig-state-2026-10-27-cutover-step-4-the-inbox-reads-the-snapshot
project: free-llm-studio
source: measurement
severity: important
priority: P2
estimate_h: 4
depends_on: [rig-state-2026-10-27-drive-the-shadow-to-zero]
evidence:
  - "2026-10-27: the shadow's 22 standing differences were classified and fixed at their rules (docs/TASKS/done/rig-state-2026-10-27-drive-the-shadow-to-zero.md); a trial build against the live pages left only differences the page half of that branch removes."
  - "Design E step 4: `/api/inbox` and `/api/projects` render from the snapshot, a stale snapshot shows the badge with no fallback. The readers are inbox.inbox_answer (called by /api/inbox, /api/projects, /api/now and the task page), which re-judges every task from dash_tasks rows."
acceptance: "Precondition, measured on the installed branch: `journalctl -u rig-state --since -24h | grep 'shadow:'` shows `0 standing` for 24 h (every non-zero standing count classified). Then: /api/inbox and /api/projects build their cards, lines and counts from `snapshot.tasks`/`counts` (the model already builds them with `inbox.KIND_OF`/`inbox.counts`); a snapshot older than 60 s or `inputs_ok: false` shows the stale badge; `inbox_answer` loses those two callers; tier 2 test of /api/inbox over a fixture snapshot; `--tier3` on the inbox page."
generated_by: operator agent (one-state)
proposed_on: 2026-10-27
---

# Cutover step 4: the inbox and projects read the snapshot

Not done in the shadow task on purpose: the shadow could not reach 0 standing on the LIVE pages before the page fixes are installed, and the
cutover is not a small change (four callers of `inbox_answer`, the card ids and actions, the stale badge).

Risks, in order:
- **rig-state down or slow** -> the inbox shows the last snapshot with a badge (no fallback, by design). The unit has a watchdog and restarts;
  `systemctl disable --now rig-state` stays the off switch only while no page depends on it - after this step it is not, so the badge is the
  only safety. Measure the unit's restarts for a week before (`journalctl -u rig-state | grep -c 'build failed'`).
- **Card identity**: a card id is `kind:project/task@cid8`; the model's holder can differ from today's speaking room in exactly the classified
  cases - an owner's open card on a non-holder must resolve as `superseded` (design F5) or it stays orphaned in the inbox.
- **The dispatcher still reads /api/dash/tasks** (step 8): after step 4 the owner sees the model while the dispatcher acts on the page rules.
  The shadow keeps comparing `/api/dash/tasks` and must stay at 0 standing until step 8.
- `a-stale-current-room-would-hold-its-place-forever` must be settled before step 8, not before this one.
