---
id: rig-overseer-2026-09-14-a-room-key-mint-can-answer-success-and-never-land
project: free-llm
source: measurement
severity: major
evidence:
  - "Measured live, 2026-09-14 22:00:43-22:01:00 UTC, during an owner-requested room review pass:
    `room-outcome-audit` deleted-and-redispatched two stranded rooms - `94243826` (vicus-e2e-60) and
    `cc238574` (pie-js-15) - inside `litellm.service`'s own restart window on the gateway (LXC 104,
    192.168.1.162). The restart was triggered independently by `model-guard` on the same host, the
    same minute the audit's redispatch called `room_keys.mint()`."
  - "`room_keys.mint()` (devtools-stacks/host-scripts/room_keys.py, before this task's fix) trusted a
    200 from `POST /key/generate` completely: it read back `key` and `key_alias` and handed the value
    straight to `dispatch_task`, which switched the new room onto it. Neither of the two rooms' keys
    ever existed in the gateway's DB afterwards - `/key/list` shows nothing for either alias today -
    so each room's first real call got `401 token_not_found_in_db`."
  - "Canvas classifies that failure `kind: auth, retryable: false`. Nothing in the rig re-dispatches a
    room whose failure was classified `auth` - only `resume_transient()` (gated on `retryable`) and
    `replace_stranded()` (gated on the lane, not the error kind) exist, and neither fires for this
    case - so both rooms sit dead with no automatic recovery."
  - "`rig-model-2026-09-14-prisma-engine-death-crash-loops-the-gateway-every-2-3-minutes.md`
    (docs/TASKS/done/) fixed the dominant crash-loop and shrank the one remaining race (a deliberate
    config-reload restart overlapping a spontaneous engine death) from a 90s outage to a 15s one via
    a `TimeoutStopSec` systemd drop-in. That closed task's own words: the window is 'short, and
    increasingly rare' - not gone. This incident is one instance of a mint landing inside exactly that
    narrower, still-live window."
acceptance: "room_keys.mint() round-trips every successful /key/generate through /key/info before
  handing the value to a caller, retries the whole mint a bounded number of times when that check
  fails, and raises (never returns a key that has not round-tripped) if every attempt does. Proven
  by a direct unit-style test of the verify/retry path (mid-restart-then-recovers, gateway-down-the-
  whole-time raises bounded, generate-failure does not probe /key/info, alias-mismatch fails,
  absent-alias-field still passes) since forcing the real litellm.service restart to land exactly
  mid-mint on demand against the live production gateway is not something to do deliberately. The two
  dead rooms (94243826/vicus-e2e-60, cc238574/pie-js-15) are redispatched through the normal
  room-outcome-audit/panel path once the fix is deployed, and their new keys are confirmed against a
  real gateway call, not just a key file's presence."
generated_by: overseer
---

# A room key mint can answer success and still never exist

`room_keys.mint()` asked `POST /key/generate` once, believed whatever it answered, and handed the
result straight to the room. On an ordinary day that is fine. Inside `litellm.service`'s own
restart window - shorter and rarer since `rig-model-2026-09-14-prisma-engine-death...`, but proven
not to be zero - it is not: the proxy can answer 200 with a key value from a write that never
reached its own DB, and the room that gets it dies on its first real call with
`401 token_not_found_in_db`, classified `auth, retryable: false` by canvas, which nothing in this
rig auto-recovers from.

## What changed (this branch)

`devtools-stacks/host-scripts/room_keys.py`:

- Added `_round_tripped(value, alias)`: calls `GET /key/info?key=<value>` - the same lookup a real
  request would trigger, through a route this host's management key is already allowed - and reads
  any error from it (401, 404, whatever the gateway's wording is at the moment) as "not landed yet."
  A present `key_alias` that disagrees with what was just minted also fails it; an *absent* alias
  field (a response shape not seen before) does not, since the meaningful signal is the gateway
  refusing to find the key at all, not the exact layout of success.
- `mint()` now loops over its own `/key/generate` call up to `MINT_VERIFY_ATTEMPTS` (4) times,
  verifying each answer with `_round_tripped` before returning it. A verify failure best-effort
  deletes the not-yet-visible alias (so the next attempt does not fail on "alias already exists"
  instead of retrying the real problem) and backs off (`MINT_VERIFY_BACKOFF` = 1, 2, 4s - three gaps,
  ~7s added at most) before trying again. Exhausting every attempt raises `RoomKeyError`, exactly as
  a hard `/key/generate` failure already did - `dispatch_task`'s existing `except Exception` around
  `room_keys.mint()` already treats that as "room key NOT minted" and falls the room back to the
  shared key, unchanged. No caller-side code needed to change for that fallback to keep working.
- Bounded on purpose, not a spin: a gateway down for a real reason (not a restart) fails loudly
  within ~7-30s rather than retrying forever.

## Verification done, and why not the other kind

The task this closes asked for either (a) catching a real restart window live, or a controlled test
against a stopped local mock, or (b) a direct unit-style test of the verify/retry logic if (a) is
not safe/practical here.

**(a) was not attempted against production.** Forcing `litellm.service` to restart exactly inside a
real mint call on the live gateway - the only way to reproduce the actual incident precisely - would
mean deliberately breaking room dispatch on a live production gateway to test a fix, which is worse
than the bug. A local mock server was also not stood up: this session's sandbox has no sanctioned
path to the gateway or the devtools host that runs `room_keys.py` (see "What's still open" below) -
there was nowhere to point a mock-backed integration test that would exercise the *real* import
path either.

**(b) was done.** A throwaway test (`.scratch/test_mint_retry.py`, deleted after running - this
repo's scratch convention) monkeypatched `room_keys.call()` to answer exactly the shapes described
above and exercised `mint()` directly:

- clean mint, no retry, no sleep
- mint lands mid-restart on attempt 1 (`/key/info` 401s), recovers on attempt 2 - returns the
  *second* key, sleeps exactly once, for `MINT_VERIFY_BACKOFF[0]`
- gateway never recovers within the budget - raises, mentioning `attempt 4/4`, having tried
  `/key/generate` and `/key/info` exactly `MINT_VERIFY_ATTEMPTS` times each, sleeping exactly the
  three backoff values and no more
- `/key/generate` itself erroring (connection refused) does not call `/key/info` at all that attempt
- `_round_tripped` alone: passes on a matching alias or an absent alias field, fails on a mismatched
  one

All six passed. `ast.parse` on the patched `room_keys.py` also passes.

## What's still open

Deploying this fix to the live devtools host (LXC 109, 192.168.1.232, where `room_keys.py` actually
runs, at `/usr/local/lib/free-llm/room_keys.py`) and redispatching the two dead rooms through
`room-outcome-audit`'s own delete-and-redispatch path (or the panel's equivalent) could not be done
from this session: no ssh key this sandbox holds is authorized on either host, and the one channel
that was reachable (Proxmox `pct exec` against the containers) is restricted by its own policy to a
narrow, fixed set of read-only diagnostics (`uname`, `cat /etc/hostname`, `cat /etc/os-release`,
`systemctl is-active <unit>`, `ls -la <path>`, `whoami`) - it refuses to read `room_keys.py`'s
content, the panel's own token file, or run anything that could call the canvas or gateway APIs on
the operator's behalf. Canvas's own API (port 8000) is bound to localhost on that host and was not
reachable from outside it either; `review-server`'s external port (8099) answers unauthenticated GET
reads but refuses every write without the `X-Panel-Token` this session could not read.

Confirmed instead, from what *was* reachable: the live `/usr/local/lib/free-llm/room_keys.py` (25910
bytes) and `/usr/local/bin/review-server` (463115 bytes) are byte-identical in size to this repo's
copies before this branch's edit, so the diagnosis was made against the code actually running in
production, not a stale local copy.

Needed to close this out for real: a session (or the operator) with working ssh to
`root@192.168.1.232` (devtools) deploys the patched `room_keys.py`, confirms `review-server` picks it
up (it is imported fresh per-process, so a restart of whatever runs `dispatch_task` may be needed -
check before assuming), then calls the existing redispatch path for `94243826`/vicus-e2e-60 and
`cc238574`/pie-js-15 and confirms the new rooms' keys work with a real gateway call (not just that a
key file or profile exists).

---

# Closed 2026-09-15 as a duplicate — and the diagnosis above is wrong

The deploy this file was waiting for happened on 2026-09-14 at 22:46 UTC
(`/usr/local/lib/free-llm/room_keys.py.bak-mint-verify-retry`, live md5 confirmed equal to this
repo's committed copy). The mint round-trip is in production and is kept. But it did not fix
anything, because the thing it guards against is not what happened.

## The two keys authenticated real work before they vanished

This file's central claim is that `/key/generate` answered 200 from a write that never reached the
DB, so "each room's first real call got `401 token_not_found_in_db`". `LiteLLM_SpendLogs` on 104
says otherwise — every row for both keys, in time order:

    keyhash    startTime                 status    alias / class
    cf5e1722   2026-09-14 22:00:44.338   success   room-cc238574-pie-js-15-a-placed-object-is-a-dead-end
    cf5e1722   2026-09-14 22:02:36.373   failure   KeyNotFoundError
    cf5e1722   2026-09-14 22:16:01.965   failure   KeyNotFoundError
    cf5e1722   2026-09-14 22:31:22.815   failure   KeyNotFoundError
    cf5e1722   2026-09-14 22:46:27.428   failure   KeyNotFoundError
    a4fa69e6   2026-09-14 22:01:00.261   success   room-94243826-vicus-e2e-60-twenty-eight-red-…
    a4fa69e6   2026-09-14 22:01:00.402   success   room-94243826-vicus-e2e-60-twenty-eight-red-…
    a4fa69e6   2026-09-14 22:01:22.611   failure   KeyNotFoundError
    …

A key that never reached the gateway's DB cannot authenticate a chat completion. These authenticated
three between them, and the proxy wrote each room's own alias onto the rows. The keys **landed**.
They were deleted afterwards.

## By what, and when

`journalctl -u room-outcome-audit` on 109, the same minute:

    22:01:00  replaced: 94243826 on plan
    22:01:00  swept 4 key(s) whose room is gone: room-94243826-…, room-dcefba98-…,
                                                 room-22668c6c-…, room-cc238574-…

The audit reaped against the room list it had fetched at the top of its own run — from before it
created those two rooms. And the restart this file blames is in `journalctl -u litellm` on 104 at
**22:01:27**, twenty-seven seconds *after* the sweep and forty-three after `cf5e1722`'s successful
call. It is in the window, but on the wrong side of it.

The clinching evidence is a day later: `8b84808c` / `room-7e5d05e0-vicus-e2e-60` was minted, used
twice at 03:28:51–55 on 2026-09-15, and refused from 03:29:43 to 18:00:19 — **with this file's
mint-verify fix live since 22:46 the previous night**. The mint round-tripped through `/key/info`
and found the key real; the sweep took it anyway 48 seconds later. A fix that is deployed and a bug
that recurs unchanged is the plainest possible statement that they are not the same bug.

## Where it is actually fixed

`docs/TASKS/done/rig-canvas-2026-09-15-a-room-key-is-deleted-while-the-room-is-still-using-it.md`,
which measured all six affected keys, named the sweep, and closes on two changes: the audit refetches
the live room list immediately before reaping (2026-09-15 15:40 UTC), and `room_keys.reap` now refuses
to sweep any key younger than `REAP_MIN_AGE` (600s) whatever the list says, plus `room_keys.keyless()`
and an operator notice so the next room to lose its credential is named within one 15-minute cycle
instead of fourteen and a half hours.

## What is kept from this file anyway

The mint round-trip stays in `room_keys.mint()`. It is bounded (4 attempts, ~7s of backoff), it costs
one `/key/info` per mint, its six unit-style checks passed, and the restart window it guards is real
even though it is not what these incidents were. It is retained as a guard that has never fired, which
is an honest description of it — not as the fix for anything measured here.

The two rooms this file wanted redispatched are long gone; their tasks run today under new rooms
(`53e0caf7` vicus-e2e-60, `a82e6190` pie-js-16), both holding live keys confirmed against `/key/list`
at 19:48 UTC on 2026-09-15.
