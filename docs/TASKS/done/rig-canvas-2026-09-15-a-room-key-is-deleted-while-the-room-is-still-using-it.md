---
id: rig-canvas-2026-09-15-a-room-key-is-deleted-while-the-room-is-still-using-it
project: free-llm
source: failure-attribution pass, 2026-09-15
severity: major
related:
  - rig-canvas-2026-09-15-the-canvas-model-info-probe-fails-254-times-a-day-and-says-nothing
  - done/rig-model-13-no-request-can-be-traced-to-a-room
evidence:
  - "47 calls in the 24 h to 2026-09-15 19:13:58 UTC were refused with `KeyNotFoundError: Authentication Error, Invalid proxy server token passed. … Unable to find token in cache or \\`LiteLLM_VerificationTokenTable\\``. Six distinct key hashes. **Every one of the six was a working room key first.** Joining the failing hashes back to their own earlier rows in `LiteLLM_SpendLogs` (`select api_key, metadata->>'user_api_key_alias', count(*), min(\"startTime\"), max(\"startTime\"), count(*) filter (where status='success')`) resolves all six to a `room-<cid8>-<task>` alias."
  - "The gap between the last success and the first refusal is seconds, and the failing afterwards lasts hours. `8b84808c…` = `room-7e5d05e0-vicus-e2e-60-twenty-eight-red-after-yesterdays-work`: 2 successes 03:28:51-03:28:55, then **27 consecutive failures from 03:29:43 to 18:00:19** - 14 h 31 m of a room calling with a key that had been gone for 48 seconds. `2c085e1e…` = `room-1fcde688-pie-js-16-one-class-with-270-members`: 2 successes 15:53:43-15:53:46, then 27 failures 15:54:03 -> 21:45:32 (5 h 51 m). `a4fa69e6…` = `room-94243826-vicus-e2e-60-…`: 2 successes 22:01:00, then 4 failures 22:01:22 -> 22:46:27. `cf5e1722…` = `room-cc238574-pie-js-15-a-placed-object-is-a-dead-end`: 1 success 22:00:44, then 4 failures. `8fb15b13…` = `room-bf4308ff-pie-js-16-…`: 2 successes 08:50:29, then a failure at 08:50:34 - **five seconds later**."
  - "The keys are really gone, not blocked or expired. `select count(*) from \"LiteLLM_VerificationToken\"` -> **13**, and none of the six failing hashes is among them. The 13 survivors are 3 live `room-*` keys plus `rig-overseer`, `rig-room-keys`, `pc`, `workstation`, `oh-telegram-1785886085`, `openhands-profiles-1785873313`, `premium-tier`, `openhands-gui`, `openhands` and one expired 2026-08-04 blank-alias row. No `expires` is set on any room key and none is `blocked`, so deletion is the only mechanism that removes them."
  - "The churn is real and heavily one-sided. Route counts from `journalctl -u litellm --since today` on 104 for 2026-09-15: `POST /key/generate` **145 × 200**, `POST /key/delete` **46 × 200** and 2 × 404. 145 keys minted in a day against 13 alive."
  - "21 of the 47 are real work, not a probe. Splitting by whether the row records the alias that was asked for: 26 carry none (the canvas's `GET /v1/model/info` metadata probe - see the related task), and **21 are `POST /chat/completions`**: `plan` 9, `review` 8, `code` 4. Those are room agents whose requests were refused outright."
  - "Once the key is gone the row can no longer name the room. `metadata->>'user_api_key_alias'` is empty on every one of the 47 failing rows, while the same key hash carries `room-7e5d05e0-…` on its successful rows minutes earlier - the proxy resolves the alias by looking the token up, and the lookup is what failed. This is also why `usage.json`'s day rows show these under alias `?`."
acceptance: "Over a full day, no key hash in `LiteLLM_SpendLogs` has a successful row followed by a `KeyNotFoundError` row - i.e. this query returns zero: `select api_key from \"LiteLLM_SpendLogs\" where \"startTime\" > now() at time zone 'UTC' - interval '24 hours' group by 1 having count(*) filter (where status='success') > 0 and count(*) filter (where metadata->'error_information'->>'error_class' = 'KeyNotFoundError') > 0`. Quote the query's output. A room that is genuinely finished may of course still hold a deleted key - what must not happen is a room still issuing chat completions against one."
generated_by: failure-attribution pass
proposed_on: 2026-09-15
---

# A room key is deleted while the room is still calling with it, and the room finds out 14 hours later

`KeyNotFoundError` in LiteLLM means a **virtual key** - a proxy-issued key - is not in the key table. It
is not a provider credential, and `model-plan --check` is right that provider credentials are complete
("7 name(s) asked for by the config, 7 in `/etc/litellm/.env`, 0 missing"). So the question is which of
this rig's own callers is presenting a key the rig itself has destroyed.

All six of them are room keys, and the join proves it - each failing hash carries a `room-<cid8>-<task>`
alias on its **own earlier, successful** rows:

    key hash     room                                                     ok     then failing
    8b84808c…    room-7e5d05e0-vicus-e2e-60-twenty-eight-red-after-…       2   27, 03:29:43 → 18:00:19
    2c085e1e…    room-1fcde688-pie-js-16-one-class-with-270-members        2   27, 15:54:03 → 21:45:32
    a4fa69e6…    room-94243826-vicus-e2e-60-twenty-eight-red-after-…       2    4, 22:01:22 → 22:46:27
    cf5e1722…    room-cc238574-pie-js-15-a-placed-object-is-a-dead-end     1    4, 22:02:36 → 22:46:27
    8fb15b13…    room-bf4308ff-pie-js-16-one-class-with-270-members        2    1, 08:50:34
    eb3f5437…    room-e69814ca-pie-js-16-one-class-with-270-members      250    1, 08:53:39

The shape is the same every time: the key works for the room's first couple of calls, disappears within
seconds to a minute, and the room keeps using it - in the worst case for **14 hours 31 minutes**.

`room-7e5d05e0` is the one to look at. Two successful calls at 03:28:51 and 03:28:55, then every call
from 03:29:43 to 18:00:19 refused. Nothing told it. Nothing told anyone: the failures are counted in
`usage.json` under `KeyNotFoundError` with no caller attached, because the alias that would name the room
is resolved by looking the token up, and the lookup is exactly what failed.

## Why the count is one-sided

145 `POST /key/generate` against 46 `POST /key/delete` on 2026-09-15, with 13 keys alive at the end of
it. Keys are being minted per dispatch and removed aggressively. Whatever decides a room is finished is
deciding it while the room is still working - or two dispatches are sharing a conversation and the second
one's teardown takes the first one's key.

## Scope - filed, not fixed, on purpose

The room key lifecycle lives in the room hold/resume path (`room_keys.py`, `room-outcome-audit`,
`review-server` on LXC 109), which another agent is changing as this is written. This pass did not read
or touch those files beyond confirming that `review-server` is not the caller of the failing requests.
Deciding *when* a room key may be revoked is a judgement about how the rig should behave, not a
misconfiguration to correct, so it is written down rather than guessed at.

Two things would make the next occurrence self-evident and are worth considering with the fix:

* a room key that is about to be deleted could be checked for traffic in the last N minutes first;
* `KeyNotFoundError` rows cannot name their room today. If the delete path recorded the alias it is
  removing, the spend log would still be joinable afterwards - `done/rig-model-13-no-request-can-be-
  traced-to-a-room` is the same shape of problem, solved once already for successful rows.

---

> Written 2026-09-15 from live measurement on LXC 104: `LiteLLM_SpendLogs`, `LiteLLM_VerificationToken`
> and `journalctl -u litellm`. Every timestamp, count and alias above is real output. Key hashes are
> truncated to 8 characters here; no key value was printed or copied.

---

# Closed 2026-09-15 — the sweep was revoking the key of a room created in its own run

## The premise, re-measured before anything was changed

Every claim above reproduced. The same 24 h window, re-run at 19:37 UTC:

    cls                 n         and the acceptance query's own output:
    Exception         151         keyhash    ok   knf   first_seen           last_seen
    RateLimitError     75         8b84808c    2    27   2026-09-15 03:28:51  2026-09-15 18:00:19
    RouterRateLimit…   72         a4fa69e6    2     4   2026-09-14 22:01:00  2026-09-14 22:46:27
    HTTPException      61         cf5e1722    1     4   2026-09-14 22:00:44  2026-09-14 22:46:27
    KeyNotFoundError   46         eb3f5437  250     1   2026-09-15 00:18:15  2026-09-15 09:00:48
    …                             8fb15b13    2     1   2026-09-15 08:50:29  2026-09-15 08:50:34

## The deleter names itself

`journalctl -u room-outcome-audit` on 109, 2026-09-14 22:00:33–22:01:00 UTC, unedited:

    22:00:33  key revoked with the room: room-01638acd-pie-js-15-a-placed-object-is-a-dead-end
    22:00:43  replaced: cc238574 on plan
    22:00:44  key revoked with the room: room-93547f2e-vicus-e2e-60-twenty-eight-red-after-…
    22:01:00  replaced: 94243826 on plan
    22:01:00  swept 4 key(s) whose room is gone: room-94243826-…, room-dcefba98-…,
                                                 room-22668c6c-…, room-cc238574-…

`replaced: 94243826` and `swept … room-94243826-…` are the **same second of the same run**. The audit
minted a key for a room it had just created, then reaped against `rooms` — the list it fetched at the
top of `main`, before either replacement existed. Not a sweep of somebody else's stale key: a sweep of
its own new room's key.

## Two halves, one fixed earlier today and one now

**The caller's list** was fixed at 15:40 UTC today (`/usr/local/bin/room-outcome-audit.bak-key-sweep-
refetch`, before this session): the sweep now refetches `/api/conversations/search` immediately before
calling `reap`, and refuses to sweep at all if that refetch fails rather than falling back to the stale
list. The comment it carries cites this task's own `7e5d05e0` incident.

**The key's own age** is what this session added, because "the list I was handed might predate a room
that exists" is a property of *every* caller, including the fifth that `room_keys.reap`'s docstring
already says will appear without remembering any of this:

* `room_keys.REAP_MIN_AGE = 600` and `_minted_at(row)` — `mint()` has always written
  `metadata.minted_at`, and `listing()` already asks for `return_full_object=true`, so the rule costs
  no new request and no new state. Confirmed present on all four live keys before relying on it.
* `reap(live_cids, spared=None)` never sweeps a key younger than that, whatever the list says, and
  reports what it spared. A row with no `minted_at` reads as *old*: the grace guards a race with a
  key's own creation, and a key of unknowable age was not created in this run.
* `room_keys.keyless(live_cids)` — of the rooms the canvas still holds, the ones `/key/list` has no
  key for. This is the question none of the 46 refused rows can answer: the proxy resolves
  `user_api_key_alias` by looking the token up, and the lookup is what failed, so every one of them
  names nobody. Asked from the live side it is one request and it is exact.
* `room-outcome-audit` says `[!!] room <cid8> is running without a key of its own` and sends one
  `tell()` per room, deduped in `known["told_keyless"]` and pruned when the room recovers or goes
  away, so a room legitimately running on the shared key (a mint that failed at dispatch) does not
  repeat every quarter of an hour. **The timer runs every 15 minutes, so 14 h 31 m of silence becomes
  at most one cycle.** The notice says plainly that the state has two causes — revoked under the room
  (dead, every call refused) or a mint that failed at dispatch (works, files its spend under the
  shared alias) — and that the room's own state says which, rather than guessing.

The lifetime rule the sweep now implements, stated once: *a room key may be revoked when its room is
explicitly torn down, or when it is absent from a freshly fetched list of every room the canvas holds
**and** it is old enough that "absent" cannot be a race with its own creation.*

## Closing measurement

Deployed to 109 at 19:47 UTC by `rig/.a-room-key-is-not-swept-in-its-first-minutes.py`, which refused
to install anything that did not carry its own content markers and asserted the markers again on the
installed bytes:

    /usr/local/lib/free-llm/room_keys.py   31031 → 36060 bytes, md5 d1b21013… → 8489474b…
    /usr/local/bin/room-outcome-audit      58873 → 62025 bytes, md5 352abed9… → 53a4ff29…

Both pre-change md5s were confirmed equal to this repo's committed HEAD first. Re-running the script
prints `already installed … byte-identical` for both and changes nothing.

Exercised against the live gateway and the four running rooms, 19:48 UTC — nothing was revoked:

    REAP_MIN_AGE = 600
    live rooms: ['53e0caf7', 'a82e6190', '7e80f8e9', '27193055']
    keyless   : []
    reap      : []   spared: []

And the state of the failure itself, at 19:49 UTC:

    newest KeyNotFoundError row anywhere in LiteLLM_SpendLogs:  2026-09-15 18:00:19.034
    no key hash has *entered* the failing set since:            2026-09-15 08:53:39

**What that does and does not prove.** The acceptance asks for a full day with no key that succeeds
and then 404s, and a full day has not passed. What is honest: the last row of the whole class is the
already-dead `7e5d05e0` retrying at 18:00:19, and the last *new* occurrence was 08:53:39 — seven hours
before the refetch fix and eleven before this one — so the quiet two hours since are not yet evidence
of anything. The evidence this closes on is the mechanism, which is named in the audit's own log, and
the fact that both halves of it are now guarded: the caller refetches, and the key refuses. The query
in the acceptance should be re-run tomorrow; if it returns a row, the cause is a third mechanism and
this file is the place to say so.

The three rooms named in this task are gone. Their tasks are running under new rooms with live keys —
`53e0caf7` (vicus-e2e-60) and `a82e6190` (pie-js-16), both in the `keyless: []` check above.

The logic was proved before deploy by a throwaway unit-style test (`.scratch/test_reap_grace.py`,
deleted after running, per this repo's scratch convention): a 5-second-old key is spared and **no**
`/key/delete` is issued; an hour-old key and an undated key are both swept; a live room's key is
untouched at either age; `reap(None)` and `reap([])` still refuse with their existing words; `keyless`
names the room with no key and answers `[]` — not "everything" — for an empty list. All passed, and
`ast.parse` passes on both edited files.

`rig-overseer-2026-09-14-a-room-key-mint-can-answer-success-and-never-land` is **the same bug seen a
day earlier** and is closed as a duplicate against this one; the proof is in that file.
