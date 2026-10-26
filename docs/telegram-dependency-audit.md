# What works only through Telegram - audit, 2026-09-24

Owner's rule: Telegram is optional, and a user may not have it. The panel (`review-server` on devtools LXC 109,
`:8099` plain / `:8100` https) is the primary surface and Telegram only mirrors it. Nothing may fail, block or
go unseen when Telegram is not configured.

This audit was read from the repository at `origin/main` = `6467fc9` (archive: «fix: a room ends with a card the owner can open»). Nothing live was changed and nothing live
was compared: every claim below is about the repo copy. Each gap is filed as a task in `docs/TASKS/proposed/`
(linked in the table). Another agent is moving the room-ending card and the merge actions into the panel
right now. Gap 3 describes the problem as it stands at `6467fc9` and should be read beside that work, not
instead of it.

## The short version

1. **With no bot token, the bridge does no room work at all.** `bridge.py main()` starts the webhook
   listener and then, `if not TOKEN`, sleeps forever. It never starts `events_loop()`, and that loop is the
   only consumer of what the panel's review page and Rooms tab write. So the panel's **merge**, **keep
   branch**, **send comments** and **ask a reviewer** each write a file into `studio-bridge/data/reviews/`,
   answer `{"ok": true}`, and nothing ever reads the file. The same loop is the only caller of
   `publish_merge_gate()`. Without it the panel's gate pill never opens, and `close_task_on_verdict()` never
   moves a finished task file into `done/`.
2. **Every alert is a Telegram message and nothing else.** `rig-notify` has 21 script callers and two
   `OnFailure=` hooks. When `TG_BOT_TOKEN` or the chat is missing, it exits 1 and the text is gone: it is not
   queued (the quiet-hours queue is used only when Telegram *is* configured) and it is not written anywhere
   the panel reads. Most callers pass `--quiet`, so the failure does not even reach the journal. The panel
   has no notices view.
3. **A room's ending is a Telegram card.** The verdict card and the merge card are Telegram keyboards. With
   no chat, `send_card()` returns before it writes the card record, so no preview is built either.
   `goal-watch` then re-asks on every 5-minute pass. The panel shows the verdict text and a merge/park pair.
   It has no form for: override the verdict ("allow merge anyway"), give the defects back, make the findings
   a separate task, send the minor items, apply or reject a conflict proposal, bring a preview back, or
   resend the card.

Everything else is smaller, and the ranked list is below.

## Ranked gaps (impact on a user without Telegram)

| # | Gap | Effect with no Telegram | Task |
|---|-----|-------------------------|------|
| 1 | The bridge's room engine runs only with a bot token | **Blocks, and hides that it does.** The panel's merge/park/comments/reviewer buttons do nothing but still say ok. The merge gate is never published, so no task file ever reaches `done/`. Conflict proposals are never collected. Previews are never built or expired. | `rig-bridge-2026-09-24-the-bridge-does-no-room-work-without-a-bot-token` |
| 2 | An alert reaches only Telegram, and without it leaves no trace | **Unseen.** Failed units, the NFS reclaim deadlock guard, the Prisma engine runaway, dead lanes, paid-routing changes, rolled-back updates and MEGA reverts all vanish. | `rig-panel-2026-09-24-an-alert-with-no-telegram-reaches-nobody-and-leaves-no-trace` |
| 3 | A room's ending decisions exist only as Telegram buttons | **Blocks.** The owner cannot override a verdict, apply a conflict fix, or bring a preview back. No card is recorded at all. | `rig-panel-2026-09-24-a-rooms-ending-decisions-exist-only-as-telegram-buttons` |
| 4 | The bridge's per-room guards follow only rooms bound to a Telegram topic | **Silent degradation.** Quota recovery, the tier ladder, the no-commit ladder, re-read loops, lost tool calls, auto hand-over, "finished silently" and "unfinished plan" nudges all key on `STATE["bindings"]`. With no Telegram, every room is unbound. | `rig-bridge-2026-09-24-the-per-room-guards-follow-only-rooms-bound-to-a-telegram-topic` |
| 5 | Nine scripts write to Telegram past the one channel, and the panel's messenger settings reach only some | **Unseen.** Each one prints "Telegram is not configured - printing only" into a journal nobody reads. `platform: none/ntfy` is honoured by 5 of the 9 and by nothing else. | `rig-panel-2026-09-24-nine-scripts-send-to-telegram-past-the-one-channel` |
| 6 | Owner permissions only a chat command can grant | **Blocks a room.** The DB-reset guard tells the agent to have the user send `/dbreset` in Telegram. `/check` (rig check now) and `/lang` (live) have no panel form. | `rig-panel-2026-09-24-owner-permissions-only-a-chat-command-can-grant` |
| 7 | An agent's outbox reaches only a Telegram topic | **Unseen.** The skills tell every agent that "a file in outbox goes to a person's chat". Without the loop the files pile up in `/canvas/outbox`, and the panel has no view of them. | `rig-panel-2026-09-24-an-agents-outbox-reaches-only-a-telegram-topic` |
| 8 | Work starts only from a task file (panel) or a chat (Telegram) | **Degrades.** Ad-hoc work means the canvas UI. A room made there gets no goal record. `goal-watch` adopts only `source=panel-dispatch` rooms. "Orphan" rooms are announced only in Telegram. | `rig-panel-2026-09-24-work-can-start-only-from-a-task-file-or-a-chat` |
| 9 | Setup, skills and verify say Telegram is mandatory and is where the owner reads | **Misleads.** A new rig is told four Telegram values are mandatory. Agents are told their prose "is read by a person in Telegram". `oh-verify-infra` marks a missing token `bad`. | `rig-docs-2026-09-24-setup-skills-and-verify-call-telegram-mandatory` |

## Inventory

### A. `studio-bridge/bridge.py` (17,360 lines)

**Startup** (`main()`, end of file). The hook listener always starts. Then `if not TOKEN:` logs three lines and
runs `while True: time.sleep(3600)`. Nothing after that line runs: `set_commands`, `getMe`,
`prune_dead_topics`, `events_loop`, `telegram_loop`. Webhook batches are accepted and dropped
(`_HOOK_DROPPED`). The container reports `running`, and `oh-verify-infra` calls the state "the bridge is
waiting".

**`events_loop()` - everything in it stops with no token.** The loop body does, in order:

| Step | What it does | Who else does it | With no Telegram |
|------|--------------|------------------|------------------|
| `take_reviews()` | Consumes the panel's `data/reviews/*.json`: comments become a goal (`/api/send`), `*.decision.json` means merge/park (`/api/decide`), `*.reviewer.json` starts a reviewer (Rooms tab "review") | nobody | Files accumulate. The panel already answered `ok`. Even with Telegram, the result of a merge is reported only through `say_conv`, i.e. Telegram, and the panel never learns it. |
| `follow_reviewers()` | Relays a reviewer's tool calls into the task topic | - | Telegram-only by nature; not a gap |
| `collect_reviewer_verdicts()` | Records the verdict, calls `publish_merge_gate(parent)`, sends the verdict card | `goal-watch` reads verdicts itself but **does not call `publish_merge_gate`** | Gate tags `mergeok/mergewhy` are never written, so the panel's gate pill is stale or shut and `close_task_on_verdict()` never fires |
| `collect_conflict_resolutions()` | Collects a conflict resolver's proposal (rig-bridge-62) | nobody | The proposal is never collected, and apply/reject is Telegram-only anyway |
| `drive_cards()` | Merge check, preview build/removal/expiry for recorded cards | nobody | Does not run. It would also have nothing to do, because no card is recorded without a chat. |
| `announce_orphans()` | Tells the chat about rooms created past the bridge | nobody | Nobody is told |
| `sweep_gone_records()` | Retires records of rooms the canvas forgot | nobody | Records linger |
| outbox drain, `relay_screenshots` | Agent files and screenshots go to the topic | nobody | Files pile up in `/canvas/outbox` |
| `budget_watch()` | Per-chat spend warning | panel `/api/dash/usage` shows spend | Only the warning is lost |
| per-binding block | `recover_conversation`, `tier_ladder`, `escalate_broken_tools`, `push_unfinished`, `nudge_*` (silent finish, heavy context, stale build, missing tests, project notes, lost call), `commit_progress_recover`, `rereading`, `maybe_auto_handover`, `maybe_redrive_goal` + `maybe_offer_merge`, `offer_confirmation`, `offer_answer`, `report_finished`, `capture_outcome`, `note_test_result` | partly: `goal-watch` redrives goals and commits; `room-outcome-audit` resumes/holds error rooms and marks empty finishes; `canvas-lane-follow` moves lanes | Runs only for `STATE["bindings"]`, i.e. rooms bound to a Telegram topic. A panel room is never bound (`no_topic`), so **it never gets these guards even when Telegram is configured** (gap 4). |

**Commands** (`handle()`; 36 in the menu, about 50 handled, including `/dbreset`, `/lang`, `/merge`,
`/park`, `/fix`, `/task`, `/next`, `/clear`, `/pair`, `/unpair`, which are not in it). Grouped by whether the panel can do the same:

| Command(s) | Panel equivalent |
|------------|------------------|
| `/new`, `/use`/`/active`, `/sync`, `/list`, `/orphans`, `/history`, `/reload`/`/full` | Rooms tab lists rooms and links each to the canvas UI (`CANVAS_UI`). There is no free-form "new room": dispatch needs a `docs/TASKS` file (`POST /api/dash/task action=dispatch`). |
| `/stop`, `/pause`, `/resume`, `a:retry` | Rooms tab `POST /api/dash/room action=stop|run` (stop = interrupt). No separate pause. |
| `/merge`, `/park`, `/fix` | Review page `/api/decide merge|park`, which needs the bridge loop (gap 1). `/fix` (send minor items and diff signs back) has no panel form. |
| `/diff`, `/cost`, `/status`, `/branches`, `/branch` | Review page `/api/files`, `/api/diff`; `/api/dash/usage`. Attaching or detaching a branch (`/branch <name>`, `/branch master`) has none. |
| `/tier`, `/profile`, `/tools`, `/project`, `/backend` | Settings `/api/dash/settings` covers rig-wide defaults. Per-room tier/profile/tool-set switching has none. |
| `/task`, `/clear`, `/next` (hand-over) | none |
| `/yes`, `/no`, `/confirm` | none in the panel. The canvas UI (linked) can answer. Panel rooms are not armed with `ConfirmRisky` (only `arm_conversation()` in the bridge does it), so they never wait. |
| `/dbreset` | none (gap 6) |
| `/check` | none (gap 6); it reaches the gateway through `rig-run` and answers through `rig-notify --to` |
| `/lang` | Settings `default_lang` in `/etc/rig.conf`, which reaches the bridge only through `rig-stack-env` -> `.env` -> container recreate |
| `/models` | Dash `/api/dash/routes`, `/api/dash/policy`, `/api/dash/catalogue` |
| `/pair`, `/unpair`, `/open`, `/id`, `/who`, `/unbind`, `/close`, `/delete`, `/subs`, `/shot`, `/plan`/`/todo`, `/cancel`, `/help` | Telegram housekeeping, or a canvas-UI concern; not a gap |

**Buttons** (callback prefixes). `mrg:`/`nomrg:` merge/park, `revsub:` independent reviewer, `rvfix:` give
the defects back, `rvskip:` **allow merge anyway** (sets `review_ok` and `review_overruled`), `rvtask:`
findings into a separate task, `rvmin:` minor items and diff signs, `cfapply:`/`cfreject:` conflict
proposal, `pvup:` preview again, `drop:` remove an orphan room, `ok:`/`no:`/`c:` confirmations, `r:`/`m:`
agent question options, `heavy:` hand over a heavy context, `a:*` room controls, `a:checknow` rig check,
`p:` profile, `use:` bind, `ng:`/`np:`/`nn:` project picker. The panel covers `mrg`/`nomrg` (through the
dead loop), `revsub` (the same) and `a:pause/resume/stop`. The rest have no panel form.

**Pairing and allow-lists.** `TG_ALLOWED_CHATS` plus `STATE["paired"]` (first `/pair` wins; `/open` reopens)
gate chats. `TG_ALLOWED_USERS` / `data/allowed-users.json` (written by the panel's "Who may act" field)
gate privileged buttons by Telegram user id. All of these are Telegram concepts. The panel's own write
guard is a token embedded in the page (no user identity), so "who may act" does not exist for panel
actions. That is not a no-Telegram blocker, but the gate is Telegram-only.

### B. `studio-bridge/goal-watch.py`

It runs as `docker exec studio-bridge python3 -u /data/tools/goal-watch.py` from `goal-watch.timer` every 5
minutes. The unit is not in the repo; this is described in `bridge.py` comments. It imports `bridge.py` as a
module, so it **does** run with no token. What it does: adopts panel rooms, redrives goals, commits left
work, measures the gate run itself, starts and reads reviewers, delivers defects to the task, overlap check,
and the queue.

It reaches the owner only through `b.say_conv` / `b.say_verdict` / `b.ask_merge` / `b.say`, all Telegram.
With no chat, `conv_target()` returns `(None, None)` and those return `False` with a log line. For
`ask_merge` this means `merge_asked` is never set, so every pass recomputes the diff smells, the gate and the
card, and asks again. The run-result sentences ("measured the full suite myself: red") and "reviewed twice
without a verdict - over to you" exist only as these messages.

### C. What the panel writes to the bridge, and what it shows

| Panel action | Endpoint | Mechanism | Consumer |
|--------------|----------|-----------|----------|
| merge / keep branch | `POST /api/decide` | `data/reviews/<cid>.decision.json` | `take_reviews` (bridge loop only) |
| send review comments | `POST /api/send` | `data/reviews/<cid>.json` | same |
| ask for a reviewer | `POST /api/dash/room action=review` | `data/reviews/<cid>.reviewer.json` | same |
| allowed users | `POST /api/dash/messenger` | `data/allowed-users.json` | bridge, live |
| starting instruction | settings | `data/starting-instruction.txt` | bridge, at dispatch |

What the panel reads from the bridge: `data/run-snapshots/*.goal.json` (review page cards,
`review_note` as "verdict"), conversation tags `mergeok/mergewhy/reviewok` (gate pill, task close),
`data/state.json` bindings (the `topic_url` link and the messenger chat list), `.env` (token presence,
`LITELLM_KEY`). The panel does not show `merge_smells`, `review_findings`, review minors, `conflicts`, card
or preview state, `review_overruled`, the gate-run line, or the room's outbox.

### D. Notification senders

**`rig-notify`** (`litellm/rig-notify`, installed on gateway 104 and on devtools 109; the hypervisor reaches
it by `pct exec 104`). Reads `TG_BOT_TOKEN` and `TG_ALLOWED_CHATS` (or `--to` / `TG_TEST_CHATS`). With no token
or no chat it prints "nobody to tell" unless `--quiet`, and returns 1. That check comes *before* dedup and
the quiet-hours queue, so nothing is recorded or queued. It ignores the panel's `platform` setting. (Minor
defect: "sent as ..." is printed twice.)

Callers (21 scripts + 2 hooks):

| Host | Caller | What it says | Matters without Telegram? |
|------|--------|--------------|---------------------------|
| gateway | `rig-unit-failed` via `rig-notify@.service` + `OnFailure=` drop-in `90-timeout-stop.conf` on every rig unit | a unit failed, how (oom-kill named), how often | **yes** - the only failure signal for every gateway timer |
| gateway | `litellm-engine-watch` | Prisma engine growing (the proxy-killer) | **yes** |
| gateway | `model-guard`, `model-repair`, `model-refusals` | lanes dead / denied / lifted / repaired | **yes** |
| gateway | `model-daily-cap`, `model-autoroute`, `model-plan` | models parked, routing rolled back, paid routing | **yes** (money) |
| gateway | `litellm-snapshot` | config stopped parsing, comments lost | **yes** |
| gateway | `litellm-reload`, `model-health`, `quality-index-build` | reload outcome, liveness overtaking work, stale rating source | medium |
| gateway | `rig-run` | the answer to `/check` (Telegram-initiated) | Telegram by construction |
| hypervisor | `rig-vhost-nfs-guard` | a vhost worker blocked in NFS reclaim (precursor of the hypervisor-wide wedge) | **yes** - its `tell()` returns True even when rig-notify returns 1 |
| hypervisor | `rig-hv-pull`; `rig-host-memory.service` `OnFailure=` | a hypervisor file changed; host-memory carrier failed | medium |
| devtools | `rig-update` (`--notify`, and every update or rollback) | update FAILED and was rolled back / verified | **yes** |
| devtools | `stack-update.sh` | stacks updated (also posts to ntfy) | medium |
| devtools | `mega-revert-watch` | MEGA silently reverting tracked files | **yes** (crash truncation) |
| devtools | `shared-checkout-write-watch` | a shared checkout written while a room had its own tree | medium |
| devtools | `rig-autodispatch` | dispatch decisions, re-admitted tasks, purse guard | medium |
| devtools | `rig-idle-alarm` | the rig did nothing for 24 h | medium |
| devtools | `oh-provision` | installs rig-notify; does not send | - |

**Direct Telegram senders that bypass `rig-notify`:**

| Script | Honours panel `platform` / `notify_*`? | ntfy? | With no Telegram |
|--------|----------------------------------------|-------|------------------|
| `model-watch-notify` | yes (`notify_models`) | if `platform=ntfy` | prints "no Telegram configured - printing only" |
| `canvas-lane-follow` | yes (`notify_holds`) | if `platform=ntfy` | same |
| `room-outcome-audit` | yes (`notify_rooms`) | if `platform=ntfy` | same |
| `sk-worktree-rooms` | reads `notify_worktrees`, which **the panel has no switch for** | if `platform=ntfy` | same |
| `rig-overseer` | yes, but `ntfy` means "printing only" | no | same |
| `site-watch` | no | always, if configured | Telegram skipped, ntfy still sent |
| `oh-conversation-monitor` | no | always (`push`) | Telegram skipped |
| `litellm-unpin` (gateway) | no | no | prints "nobody to tell" |
| `stack-update.sh`, `rig-update` fallback | no | stack-update: always | fallback also Telegram |
| `review-server` `messenger_test` | - (the test button) | - | 409 "no TG_BOT_TOKEN" |

`canvas-watch` sends nothing, although the panel's `MESSENGER_READERS` says it reads `TG_BOT_TOKEN`
(stale text). The panel's default `platform` is `telegram`. ntfy (`:8934`) is the only non-Telegram route
and it is push-only: it keeps no history the panel shows.

### E. Hypervisor tools

`rig-vhost-nfs-guard`, `rig-hv-pull` and `rig-host-memory` (through `OnFailure`) all go through `pct exec 104 --
rig-notify --urgent` and inherit gap 2. `litellm-usage-push` already runs on the hypervisor and already
carries files between 104, the mirror and 109 every 15 minutes. That makes it the natural carrier for a
notices file (see below).

### F. App-host `sk-*` tools

These have no direct Telegram use. `sk-worktree` writes its gc report to a file that `sk-worktree-rooms` on
109 reads and sends (row above). `sk-run` / `sk-demo.py` / `sk-traefik-route.py` send nothing.

### G. Skills and docs that assume Telegram

- `openhands-canvas/skills/01-workspace.md` (+ `oh-skills/01-workspace.md.tmpl`, `openhands/skills/`):
  "Everything you write ... is read by a person in Telegram"; "A file in `outbox` goes to a person's chat";
  "the bridge sends it to the topic itself"; Telegram size limits.
- `skills/automations-here/SKILL.md`: "Results reach the user through Telegram".
- `skills/self-infrastructure/SKILL.md`: "tool sets and model tiers ... are switched by the Telegram bridge".
- `canvas-workspace/deny-db-reset.py`: tells the agent to have the user send `/dbreset` in Telegram.
- `SETUP-NEW-RIG.md` (+ `.uk.md`): Telegram bot "required: yes"; "Four are mandatory: `TG_BOT_TOKEN`,
  `TG_ALLOWED_CHATS`, ..."; "merging itself stays a person's decision in Telegram - there is no merge button
  in any panel view, by design". That last line is contradicted by the review page's own merge button and
  by the owner's rule.
- `host-scripts/oh-verify-infra`: a missing token or empty allow-list is reported `bad`.

### H. The panel linking back to Telegram

- Rooms tab: `topic_url` ("topic") from bridge bindings, shown only when a binding exists. Harmless.
- The delete-room confirm text mentions "the Telegram topic stays".
- The settings page's messenger section. Its chat choice comes only from chats the bridge learned, which
  means someone ran `/pair` in Telegram.
- The Telegram cards link to the panel (`REVIEW_URL/?cid=`). That is the right direction.

## What the missing panel pieces could look like, built from what the panel has

1. **Notices inbox** (gaps 2, 5, 7).
   - `rig-notify` first appends every message to `/var/lib/rig-notify/notices.jsonl` as `{at, host, kind,
     text, urgent, delivered: [...]}`, before any Telegram check, and only then tries Telegram. The
     direct senders are switched to `rig-notify`.
   - On 109 the file is local. `litellm-usage-push` (hypervisor, every 15 min) pulls 104's file and the
     hypervisor's own and pushes both to 109, exactly as it already carries `usage.json`, `guard.json` and
     `report.json`.
   - `review-server` adds `/api/dash/notices` (merged, newest first, `kind` dedup from `kind_of()`) and a
     `notices` block on the dash health tab. The top bar gets an unread count, with the read mark stored
     in `/var/lib/review-server/`, like drafts.
   - Telegram becomes a delivery column (`delivered`), not the store. `platform=none` then means "inbox
     only", not "nowhere".
2. **Room-actions view** (gaps 1, 3). The task detail modal (`/api/dash/task`) and the Rooms row already have
   `gateBits()` and a review button. Extend them with the card's content and actions: verdict text,
   findings, minor items, diff signs, conflict proposal diff, preview URL/state, gate reason. The actions
   are merge, keep, override the verdict, give the defects back, findings to a new task, send the minor
   items, apply or reject the conflict, preview again, and resend the card. Each action is a `POST
   /api/dash/room action=...` that runs a bridge function in a process that exists without a token, and
   the panel shows the result it gets back. It does not drop a file and answer `ok`.
3. **Run the bridge's non-chat work without a token** (gaps 1, 4). Split `events_loop()` into the part that
   needs a chat and the part that does not, and start the second one before the `if not TOKEN` gate. Make
   the per-room guards iterate rooms, not topic bindings.
4. **Owner permissions on the panel** (gap 6). A "permissions" block in the room modal: a DB-reset window
   (writes the same `allow-db-reset.json`), "check the rig now" (the same `rig-run` path, answer shown on
   the page), language live.
5. **Outbox per room** (gap 7): a list of `/canvas/outbox` files with download links, on the room modal.
6. **New room without a task file** (gap 8): a text box on the Rooms tab that dispatches through
   `dispatch_task` with an inline brief, tagged `source=panel-dispatch`, so `goal-watch` adopts it.

## What I could not determine

- **Anything live.** No host was touched and no md5 was compared, because the questions asked are
  answered by the code. Whether 109, 104 and the hypervisor run these exact copies is not checked here.
- **`goal-watch.timer`/`.service`** are not in the repo. Their command and interval come from comments in
  `bridge.py`. `devtools-stacks/studio-bridge/data/tools/` is not in the repo either (the repo has only
  `data/state.json`); `goal-watch.py` and `mcp-health.py` sit at `studio-bridge/`.
- **Whether the canvas web UI** (linked from the panel) renders the agent's ask-tool options and
  confirmation prompts well enough to stand in for `r:`/`m:`/`ok:`. Not tested in a browser.
- **Whether anybody subscribes** to the ntfy topic `openhands` on `:8934`.
- **The serv1 copy of `rig-notify@.service`**: it exists only inside a `rig/` patch script, so its exact form on
  the hypervisor is not in the tree.
- **The other agent's work in progress** on the room-ending card and merge in the panel is not on
  `origin/main` at `6467fc9` (archive: «fix: a room ends with a card the owner can open»). Gap 3's task describes `6467fc9`.
- **Whether a Telegram-bound room still exists anywhere.** If none does, gap 4 is not "Telegram-only" but
  simply "unused". This needs `data/state.json` on 109 to answer.
