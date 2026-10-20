---
id: rig-panel-2026-09-24-an-alert-with-no-telegram-reaches-nobody-and-leaves-no-trace
project: free-llm
source: audit
severity: critical
evidence:
  - "`devtools-stacks/litellm/rig-notify` `main()` at 6467fc9 (archive: «fix: a room ends with a card the owner can open»): `if not token or not chats:` prints 'nobody
    to tell' unless `--quiet` and `return 1`. That check comes before `recent()`, `hold_kind()` and the
    quiet-hours `queue_add()`, so the message is neither deduplicated, queued nor stored - it is gone. The
    panel's `platform` setting is not read."
  - "21 scripts call it: on the gateway `rig-unit-failed` (through `rig-notify@.service` and the
    `OnFailure=` drop-in `90-timeout-stop.conf` on every rig unit), `litellm-engine-watch`, `model-guard`,
    `model-repair`, `model-refusals`, `model-daily-cap`, `model-autoroute`, `model-plan`,
    `litellm-snapshot`, `litellm-reload`, `model-health`, `quality-index-build`, `rig-run`; on the
    hypervisor (through `pct exec 104`) `rig-vhost-nfs-guard`, `rig-hv-pull`, `rig-host-memory.service`
    `OnFailure=`; on devtools `rig-update`, `stack-update.sh`, `mega-revert-watch`,
    `shared-checkout-write-watch`, `rig-autodispatch`, `rig-idle-alarm`."
  - "Most gateway callers pass `--quiet`, so with no Telegram even the 'nobody to tell' line is not
    printed. `rig-vhost-nfs-guard`'s `tell()` returns True whatever rig-notify's exit code was, and
    `rig-hv-pull`'s ignores it."
  - "review-server has no notices view: `dash_health()` reports canvas, gateway, mirror freshness,
    `lane_pause` and `guard.json`, and nothing that carries these messages. `actions.log` is written and
    never rendered."
acceptance: "With `TG_BOT_TOKEN` empty on 104 and 109: (1) `rig-notify \"x\"` on 104, on 109 and through
  `pct exec 104` from the hypervisor each exits 0 and the message appears on the panel within 15 minutes
  (devtools: immediately), with its host, time and kind; (2) a failed rig unit on the gateway (for example
  a deliberately failing test unit with the `OnFailure=` drop-in) appears the same way; (3) the panel
  shows an unread count until a person opens the list; (4) with a token set, the same messages still reach
  Telegram and the panel row says it was delivered there; (5) quiet hours delay only the Telegram
  delivery, never the panel row; (6) `--self-test` reports both destinations separately."
generated_by: claude-opus-5.5
proposed_on: 2026-09-24
closed_on: 2026-09-24
---

# An alert with no Telegram reaches nobody and leaves no trace

Every guard on this rig reports through one channel, and that channel is Telegram and only Telegram.
Without Telegram, the owner does not learn that:

- a gateway unit failed or was oom-killed;
- the Prisma engine was growing towards taking the proxy down;
- a vhost worker was stuck in NFS reclaim (the precursor of the hypervisor-wide wedge);
- lanes died, or routing moved to paid;
- an update failed and was rolled back;
- MEGA reverted tracked files.

## Shape of the fix: a notices inbox the panel owns, and Telegram mirrors

1. `rig-notify` appends every accepted message to `/var/lib/rig-notify/notices.jsonl` as `{at, host, kind,
   text, urgent, delivered}`, before and independent of any Telegram check. `kind` is the existing
   `kind_of()` hash. Delivery to Telegram (and the quiet-hours queue) keeps its current logic and records
   its outcome in `delivered`. With no Telegram configured, the exit code is 0: the message was kept.
2. Carriage. On 109 the file is local to the panel. `litellm-usage-push` already runs on the hypervisor every
   15 minutes and already moves `usage.json`, `guard.json` and `report.json` between 104, the mirror and
   109. Extend it to pull `/var/lib/rig-notify/notices.jsonl` from 104 and the hypervisor's own copy, and
   push both to `/var/lib/review-server/notices/<host>.jsonl` on 109. Cap each file (e.g. 30 days or 2000
   lines).
3. The panel. `GET /api/dash/notices` merges the files, newest first, and folds repeats of one `kind` into a
   count. A `notices` block goes on the dash health tab, and an unread badge in the shared top bar
   (`panel.js`), with the read mark kept in `/var/lib/review-server/` like drafts. `uk` and `en`.
4. `rig-vhost-nfs-guard` and `rig-hv-pull` return rig-notify's real exit code.

The direct senders that bypass `rig-notify` are a separate task
(`rig-panel-2026-09-24-nine-scripts-send-to-telegram-past-the-one-channel`), and they only reach this inbox
once they go through it.

Related: `docs/telegram-dependency-audit.md` (gap 2).

## Outcome (2026-09-24, done)

Installed by `rig/.an-alert-without-telegram-is-kept.py` (rig-notify and its callers, on the gateway, the
devtools host, the hypervisor and the app host) and `rig/.the-panel-shows-every-notice.py` (review-server).

- `rig-notify` appends every message to its notices file before any Telegram decision, as `{id, at, iso,
  host, source, category, severity, kind, dedup, text, telegram: pending}`, and then one outcome line per
  notice (`sent`, `held`, `duplicate`, `queued`, `muted`, `off`, `not-configured`, `failed`). No Telegram:
  exit 0, "recorded, no Telegram configured". Exit 3 = recorded, but a configured Telegram leg failed. The
  file is trimmed in place to its newest half past 512 KB. The host is `HOST` in `/etc/rig-notify.conf`, and
  a call through `pct exec` is recorded as `hypervisor` (PPid 0 inside the container).
- The hypervisor and the app host have a rig-notify of their own now. The app host's notices file is in the
  trees root 105 and 109 already share (`.worktrees/.rig-notices-app-host.jsonl`). `rig-vhost-nfs-guard`,
  `rig-hv-pull` and `rig-notify-unit-failed` return rig-notify's real exit code, and when CT 104 keeps
  nothing they record the notice on the hypervisor.
- `litellm-usage-push` (hypervisor, every 15 min) carries 104's, the hypervisor's and the app host's files to
  `/var/lib/review-server/notices/<host>.jsonl` on 109. In the other direction it carries the panel's
  `settings.json` to 104 and the hypervisor. It also runs `--flush` on each host.
- The panel (`rig/.the-panel-shows-every-notice.py`, `rig/.the-notices-block-folds-and-pages.py`,
  `rig/.the-panel-hands-its-settings-to-the-bridge.py`):
  - `GET /api/dash/notices` merges the files, including the bridge's `notices-bridge.jsonl`, newest first,
    and folds each host + text-shape into one row with a count.
  - It pages on the server (`limit`, default 20, max 100; `offset`) and filters by `host`, `category`,
    `severity` and `unread=1`. It returns a `summary` and the facets for the filters.
  - It re-reads the files only when their mtime or size changes, and never more than the last 2 MB of any
    one file.
  - `POST {action: read, keys|all}` marks one row, all shown rows, or everything. The mark is kept in
    `/var/lib/review-server/notices-read.json`, and the call goes through the usual write guard.
  - The `notices` block sits under `health` on the main tab. It starts folded to one line: unread count,
    highest unread severity, newest. An unread critical row still shows its line while folded. The
    choice is remembered in `localStorage`. The tab button has an unread badge. uk/en.

Proof (measured 2026-09-23 22:51-23:20 UTC):

1. With Telegram switched off for the call (`RIG_NOTIFY_TELEGRAM=off`) or not configured (`LITELLM_ENV` with
   no token), each of these exited 0 and was carried to 109 by the 23:03 carrier run: a notice from the
   gateway (a `systemd-run` unit), one from the hypervisor through `pct exec 104`, one from the hypervisor's
   own rig-notify, one from the app host, and one from devtools (local, immediate). After that run
   `dash_notices()` listed all seven proof rows by host.
2. A deliberately failing transient unit on the gateway with `OnFailure=rig-notify@...` (Telegram off for that
   instance through a /run drop-in) was recorded as `source: rig-unit-failed`.
3. Unread count. The first version was live over HTTP after the 23:31 UTC restart
   (`/api/dash/notices`: 17 unread, 15 rows). The folded/paged version was run on its installed code
   against a synthetic set: 400 notices across 4 hosts folded into 200 rows. It got every count right:
   total, rows, first page 20, `more`, newest first, paging that walks every row exactly once, counts that
   add up to 400, and the host/category/severity filters. After 5 rows were marked read, unread went
   400 -> 384 and "unread only" showed 195 rows. After "mark all", unread was 0. Time: 3 ms cold,
   0.5 ms cached. With 20 000 notices (4 x 1.9 MB) it took 151 ms cold and 17 ms cached. With 30 000
   (4 x 2.9 MB) the 2 MB tail cap held it to 170 ms. The review-server restart that puts this version
   live waits for an idle rig: the transient unit `rig-notices-restart-when-idle` on 109 restarts it the
   first time no room is running, but only if the file's md5 is still the one installed here.
4. With the token set, one notice from the gateway got `telegram: sent` and exactly one message id, and it
   was recorded as a single panel row.
5. Quiet hours (a copy of the panel's settings with a window around now): two warnings were recorded at once
   with `queued`, and after the window one `--flush` delivered them as ONE Telegram message. Their rows then
   got `sent - in the quiet-hours digest`.
6. `--self-test` with `TG_TEST_CHATS=1`, pointing nowhere: "recorded as notice ..." and "chat #1 not
   delivered: chat not found" were reported separately, exit 3.

Not proven: a real OOM-kill of a gateway unit (only a failing `/bin/false` unit was used), and the NFS guard's
own fallback path with CT 104 actually unreachable.
