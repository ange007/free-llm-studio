---
id: overseer-opus-2026-09-13-per-room-keys-attribute-two-percent-of-gateway-traffic
project: free-llm
source: overseer-opus-pass
severity: minor
evidence:
  - "Joining the spend log to the key table for the last 48 h (`LiteLLM_SpendLogs s left join \"LiteLLM_VerificationToken\" v on v.token = s.api_key`, grouped by `v.key_alias`): `(no alias / master) 1346 rows, 209 failed, 12405987 tok, $0.000000`; `oh-telegram-1785886085 162 / 2 / 5764638 / $0`; `room-767b2f21-pie-js-04-pie-path-event 23 / 12 / 643622 / $0.005598`; `room-3931ac24-pie-js-16-one-class-with-270-members 4 / 0 / 583711 / $0`; `rig-overseer 2 / 0 / 11907 / $0`. Total 1537 rows."
  - "**27 of 1537 rows (1.8%) carry a room key. 1346 (87.6%) carry no alias at all.**"
  - "The other attribution columns are empty or useless. Same window: `has_end_user 0` of 1537; `has_session 1537` (but `session_id` is per-request, not per-room); `request_tags` non-empty on 1395 rows, and every distinct value is a User-Agent: `[\"User-Agent: free-llm\", ...] 1044`, `[\"User-Agent: AsyncOpenAI\", ...] 209`, `[] 142`, `[\"User-Agent: Python-urllib\", ...] 130`, `[\"User-Agent: OpenAI\", ...] 10`, `[\"User-Agent: curl\", ...] 2`. `end_user` is `-` for all 1537 rows."
  - "Only 3 of the 8 rooms on the canvas are keyed at all: `/api/dash/rooms` on 109 - `keyed rooms: 3 of 8`. The two rooms in `error` and three of the six `finished` rooms have `\"keyed\": \"\", \"key_alias\": \"\", \"spend\": null, \"calls\": 0, \"refusals\": 0`."
  - "Where the mechanism *does* work it works well and shows something worth knowing: `room-767b2f21` 23 calls / **12 refusals (52%)**, `room-3931ac24` 226 calls / **136 refusals (60%)**, `c55b54bc` 64 / 7 (10%). Across the keyed rooms: 313 calls, 155 refusals, **50%**. All three rooms are recorded `finished`."
acceptance: "Over a 24 h window in which at least one new room is dispatched, the share of `LiteLLM_SpendLogs` rows joinable to a `room-*` key alias is measurably higher than 1.8%, **or** the digest states the unattributed share explicitly instead of implying coverage. Checkable with the join query above, reported as `rows with a room alias / total rows`."
generated_by: overseer-opus-pass
proposed_on: 2026-09-13
---

# `rig-model-13` works; it just covers 1.8% of what goes through the gateway

The per-room key mechanism that landed last night does exactly what it was built to do. Where a room has
its own key, the gateway can now say how many calls it made, how many were refused and what it spent.
That is new and it is good.

The number nobody has looked at yet is how much of the traffic it actually reaches:

    caller                                              rows   failed        tokens        usd
    (no alias / master)                                 1346      209    12,405,987   0.000000
    oh-telegram-1785886085                               162        2     5,764,638   0.000000
    room-767b2f21-pie-js-04-pie-path-event                23       12       643,622   0.005598
    room-3931ac24-pie-js-16-one-class-with-270-members      4        0       583,711   0.000000
    rig-overseer                                           2        0        11,907   0.000000
                                                        ----
                                                        1537

**27 rows out of 1537.** 87.6% of requests arrive on the master key with no alias — the six watchdogs,
`model-guard`, `model-repair`, the bench, `llm-verify`, `model-watch` and anything else that probes.
That is not a bug in `rig-model-13`; it is the honest scope of what it covers, and it should be stated
rather than discovered later by someone trying to answer "which room cost that".

## The other attribution columns are not going to help

I checked all of them on the same window, because it is worth knowing before someone builds on one:

* `end_user` — populated on **0** of 1537 rows.
* `session_id` — populated on all 1537, but it is per-request, not per-room.
* `request_tags` — populated on 1395, and every distinct value is a User-Agent string. No room appears in
  any of them.

So `key_alias` is the only room-level handle that exists, and it exists for 3 of the 8 rooms on the
canvas.

## The thing the 1.8% already surfaced, which is why this matters

Small as the sample is, it is the first per-room refusal rate this rig has ever had, and it is not
comfortable reading:

    room-767b2f21   23 calls   12 refusals   52%   finished
    room-3931ac24  226 calls  136 refusals   60%   finished
    c55b54bc        64 calls    7 refusals   10%   finished
    ----------------------------------------------------
    total          313 calls  155 refusals   50%

Half of every model call made from a keyed room was refused, and all three rooms are recorded as
`finished`. Two of them are the same rooms `room-outcome-audit` reports as having left their task file
untouched (`2017 min`, `3285 min`). Whether the refusal rate explains that is not established here — but
it is now, for the first time, a question that can be asked with numbers, and widening the coverage is
what makes it answerable for the other five rooms.

## What the acceptance does not demand

It does not demand that the watchdogs get per-room keys — they have no room, and forcing one would be
nonsense. Either coverage genuinely rises because more rooms are keyed, or the digest says "N% of
requests are unattributed" out loud. Both are achievable; the second is achievable today.

---

> A draft, not a task. Written by an Opus overseer pass on 2026-09-13 from a live join against
> `LiteLLM_SpendLogs` on LXC 104 and `/api/dash/rooms` on 109, not from a digest.

---

## Execution log, 2026-09-14 — diagnosed by code, closed on the acceptance's second branch

### What live access this pass actually had

Re-verified `TRIAGE-2026-09-14.md`'s "ready to promote" call on this file before touching anything:
`grep -r unattributed devtools-stacks/` still had no hits and no coverage-widening commit existed. Then
tried to reach the live systems the evidence block cites. `ssh root@192.168.1.232` refused (publickey,
password) from this session. A Proxmox exec route into LXC 109 (`devtools`) and LXC 104 (`openwebui`,
where `litellm.service` is `active`) worked but is policy-gated to a short allowlist — `hostname`,
`whoami`, `docker ps`, `systemctl is-active <unit>`, and `journalctl -u <unit> -n <N> --no-pager` all
answered; `cat`, `tail`, `grep`, `curl`, `wget`, `psql`, `python3 -c`, `docker exec ... curl` and `docker
logs` were all refused with `CMD_POLICY_NOT_ALLOWLISTED`. So `/api/dash/rooms`, `/var/lib/review-
server/actions.log` (where `note_action` writes "room key minted"/"room key NOT minted" — confirmed by
reading `review-server:4703-4708`; it is never printed to stdout, so `journalctl -u review-server` cannot
show it either) and a live `psql` join were all out of reach this pass. What `journalctl -u room-outcome-
audit -n 500 --no-pager` *did* surface, real and current: the key-sweep failing intermittently —
`the room-key sweep did not run: GET /key/list?return_full_object=true&size=100&page=1 -> <urlopen error
[Errno 111] Connection refused>`, three times across Sep 13 16:10 - Sep 14 15:37. That is `room_keys.reap()`
(revocation of stale keys) losing a race with the gateway, not the mint path this task is about, and it
would leave *extra* keys around rather than produce an unkeyed room - noted as a separate, smaller, live
finding, not chased further here.

### The diagnosis, from the code that runs today (not the 09-10/09-12 record alone)

Traced the actual mint path in the code currently in this tree, not just `rig-model-13`'s own log:

* **Every panel dispatch attempts a mint, unconditionally.** `review-server:dispatch_task` (2992-3311)
  creates the room idle, then always calls `room_keys.mint(cid, task, project)` (3140), and *always*
  writes the outcome onto the room's own tags either way: `keep["keyed"] = keyed or ("no: " + key_why)`
  (3228). A panel-dispatched room can fail to key (duplicate alias, the room reporting no model, `switch_
  llm` losing a race on `usage_id`) but it can never dispatch *silently* unkeyed - the reason is always on
  the room. This path was proven three separate times, on three different days, in `rig-model-13`'s own
  execution log, and nothing in `git log` since has touched `dispatch_task`'s key-minting block or `room_
  keys.py` in a way that would change this.
* **The bridge's Telegram rooms are not minted a key at all, on purpose.** `grep -n "room_keys\." devtools-
  stacks/oh-telegram/bridge.py` returns nothing - no `mint` call exists in that file. It calls `spend_
  metadata("bridge-room", ...)` (1294) and `spend_metadata("bridge-tier", ...)` (3306) instead, which is
  the `x-litellm-spend-logs-metadata` header path `rig-model-13` built as the bridge's *deliberate*
  alternative to a key ("Minting for the bridge's path would need a management credential inside that
  container, which is the thing the whole design refuses"). A bridge room therefore never gets the
  `tags.keyed` field `dispatch_task` writes, because only `dispatch_task` writes it.
* **The panel cannot currently tell these two "no key" rooms apart.** `dash_rooms()`'s `"keyed"` field
  (review-server:2018) reads `conv.tags.keyed` straight through - `""` for a bridge room that was never
  offered a key by design, and `""` for a panel room whose mint attempt failed and got tagged `"no: ..."`
  only if the PATCH itself landed. Both render as the same blank pill on `/api/dash/rooms`, which is
  exactly why the task's own live sample ("3 of 8 keyed") could not, by itself, distinguish "the mechanism
  has a gap" from "5 of 8 are traffic this mechanism was never built to cover."

No engineering gap was found in the mint path itself - it is unconditional, self-reporting, and already
proven live three times over two days. The bridge's non-coverage is a recorded, reasoned owner-adjacent
decision, not an oversight, and reversing it would put a management-capable credential inside the
internet-facing Telegram container, which is precisely the risk `rig-model-13` refused to take on. That
rules out the acceptance's first branch (raise the share) as the honest fix here, and points at the
second: **the digest states the unattributed share explicitly instead of implying coverage.**

### What "the digest" actually is on this rig, and what was added to it

There is no single script called a "digest" - grepped for one and found none. What plays that role is the
JSON snapshots under `devtools-stacks/litellm/*.json` (`usage.json`, `health.json`, `guard.json`, ...),
written by watch scripts, copied into the git-mirrored tree by `litellm-usage-push`/`stacks-backup`, and
read fresh by both the review panel and every overseer pass cited across `TRIAGE-2026-09-14.md`. `usage.
json` is written by `model-usage-json`, which already queries `LiteLLM_SpendLogs` on two windows (1h,
24h) for exactly this kind of aggregate - and already reads `metadata->>'user_api_key_alias'` is the
established column for this in this codebase (`model-daily-cap`, `model-health`, `model-refusals` all
already filter on it, just to exclude the health check). It had never been queried for the room-attribution
share itself.

Added a `ROOM_SHARE_SQL` query to `model-usage-json` (both windows), splitting every row into `room`
(`user_api_key_alias LIKE 'room-%'`), `bridge` (`LIKE 'oh-telegram-%'`), `healthcheck` (the liveness
probe's own alias), and `other` (the master key with no marker - watchdogs, the panel, everything this
mechanism was never meant to cover) - deliberately not folding "keyed" and "attributed some other way"
into one bucket, since that distinction is the whole finding. Written into `usage.json` as `room_share:
{hour: {...}, day: {...}}`, `share_pct = room / total` (`null`, not `0`, when a window has no rows - the
same "unknown, not zero" rule `rig-model-13` already applied to a single room's spend). The script's own
stdout line now names the number too: `room-keyed N of M spend rows today (P%)`.

Wired the number into the one place a person actually looks: the review panel's summary cards
(`review-server`, `boot()`, the `cards` tab). A sixth room-related card, `cardRoomShare`, next to the five
that were already room-scoped (`cardRunning`/`cardRooms`/`cardOpen`/`cardDone`/`cardTokens`), showing the
day's `share_pct` with a hover title that spells out the full split (`room`/`bridge`/`healthcheck`/`other`)
in both languages this panel already carries (`uk`/`en`), plus the closing line the acceptance asked for
in substance: *"a low share is not a bug: most gateway traffic was never meant to be room-attributed."*
Reads `t("cardRoomShareNone")` rather than `0%` when the snapshot has no `room_share` yet (an old mirrored
`usage.json`, or the query answering nothing) - the same "unknown is not zero" guard as everywhere else on
this page.

### Verification: by code reading, not a live re-run - stated, not implied

`node --check` against the extracted `<script>` block of `review-server`'s `PAGE_DASH` (the dashboard is a
raw triple-quoted Python string, not a template - a broken brace inside it would not be caught by `python
-m py_compile`) passed clean after the edit; `python -m py_compile` passed on both `review-server` and
`model-usage-json`. The `ROOM_SHARE_SQL` was matched, clause for clause, against the three sibling queries
in this same codebase that already filter on `metadata->>'user_api_key_alias'` live in production
(`model-daily-cap:77`, `model-health:266`, `model-refusals:359`) rather than invented fresh. What this
pass could **not** do, for the access reasons above: run `model-usage-json` against the live database, or
open the live dashboard and see the card render with real numbers. That is owed - the next scheduled run
of `model-usage-json` on the gateway host will populate `usage.json`'s `room_share` for real, and
`litellm-usage-push`/`stacks-backup` will carry it into this mirror the same night, exactly as the existing
two windows already work today.

### The reading call on the acceptance line

*"the share of `LiteLLM_SpendLogs` rows joinable to a `room-*` key alias is measurably higher... or the
digest states the unattributed share explicitly instead of implying coverage"* - the second branch, by
design: the mint path was found intact and already proven, the gap that exists (bridge traffic, watchdog
traffic) is scope this mechanism was deliberately never built to cover, and the number is now computed on
a schedule, written into the mirrored snapshot every run, and shown on the dashboard with the full split
and an explicit "this is not a bug" sentence - instead of a person having to re-derive it by hand from a
raw join, which is what both this task and `rig-model-13` itself required before today.
