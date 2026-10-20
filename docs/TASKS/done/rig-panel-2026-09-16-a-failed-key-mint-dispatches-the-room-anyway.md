---
id: rig-panel-2026-09-16-a-failed-key-mint-dispatches-the-room-anyway
project: free-llm
source: measurement
severity: minor
evidence:
  - "Measured live 2026-09-16, room `d1497bf6` (`components/pie-js`, dispatched through the panel's own
    `POST /api/dash/task`): `actions.log` records `room key NOT minted d1497bf6 -> POST /key/generate ->
    <urlopen error [Errno 111] Connection refused>` immediately followed, one second later, by the
    dispatch itself succeeding and the room being created keyless."
  - "`dispatch_task()` in `devtools-stacks/host-scripts/review-server` (~:3346) calls `room_keys.mint()`,
    which does retry (`MINT_VERIFY_ATTEMPTS = 4`, backoff `(1, 2, 4)`s - `room_keys.py:264-334`). But
    `Connection refused` fails near-instantly (no wait for `call()`'s 45s timeout), so all 4 attempts plus
    backoff cost only ~7s of wall time; a `litellm.service` restart that takes longer than that still
    exhausts the retry, and `dispatch_task()`'s bare `except Exception` then logs `room key NOT minted`
    and falls through to creating the conversation keyless regardless - correction, see below, this was
    first (wrongly) read as no retry existing at all."
  - "The room is not broken by this - confirmed live: `d1497bf6` ran normally afterward (195,113 prompt
    tokens, 1,484 completion tokens, 0 refusals, `execution_status: running`), because a keyless room
    falls back to the gateway's shared credential rather than failing outright. The panel already
    surfaces the state honestly (`keyed: no`, with the exact error), which is why this was noticed at
    all rather than staying invisible."
  - "Trigger, confirmed by lining up both hosts' own clocks (109 runs `Etc/UTC`, 104 runs `Europe/Kyiv`
    i.e. EEST/UTC+3 - `timedatectl show --property=Timezone` on each): `actions.log`'s `08:59:14` is UTC,
    which is `11:59:14` EEST. `journalctl -u litellm.service` on 104 shows, in that same local time:
    `11:58:58 Stopping...`, `11:59:13 Stopped` / `Started`, `11:59:25 Uvicorn running on 0.0.0.0:4000` -
    a ~12s dead window (`11:59:13`-`11:59:25`), and the mint's single logged failure at `11:59:14` sits
    inside it. `mint()`'s own retry window is shorter than that gap - see the correction above."
acceptance: "A gateway restart that outlasts `mint()`'s own retry window (~7s: 4 attempts, `Connection
  refused` is near-instant, backoff `(1, 2, 4)` between them - see `MINT_VERIFY_ATTEMPTS`/
  `MINT_VERIFY_BACKOFF` in `room_keys.py`) still ends with the room dispatched keyless today. Widening
  the window (longer backoff, or a couple more attempts) so it comfortably outlasts a `litellm.service`
  restart, proven by reproducing a mint across a real restart and showing it now lands a key instead of
  falling through keyless."
generated_by: measurement
proposed_on: 2026-09-16
---

# Correction, found 2026-09-16, before any fix was built

The evidence below originally claimed `mint()` is attempted "exactly once... no retry, no abort, no
backoff." That is wrong - read straight off `room_keys.py:264-334` after filing this: `mint()` already
retries the whole `/key/generate` call up to `MINT_VERIFY_ATTEMPTS` (4) times, with backoff
`MINT_VERIFY_BACKOFF = (1, 2, 4)` between attempts, and `dispatch_task()` calls exactly this `mint()`, not
some bypassed single-shot path. The retry exists and structurally covers a `Connection refused`.

What's actually true: the retry *window* is short. `call()`'s `Connection refused` fails near-instantly
(no wait for its 45s timeout - the connection is refused, not stalled), so 4 attempts with `(1, 2, 4)`s
backoff between them cost roughly 7 seconds of wall time, then `mint()` gives up and raises. A
`litellm.service` restart (the likely trigger below) can easily take longer than 7 seconds to start
accepting connections again, so the existing retry runs to completion and still fails. The room is
dispatched keyless not because nothing was retried, but because the retry window was too short for the
outage it hit.

# One refused connection, one keyless room, a retry window too short to outlast a restart

`dispatch_task()` mints a room's own gateway key before creating its conversation, via `room_keys.mint()`,
which already retries transient failures. Here the transient failure - `Connection refused`, almost
certainly a gateway restart landing on the wrong several seconds - outlasted the retry's ~7s window, so
the room was dispatched anyway, keyless.

The room does not fail because of this - a keyless room quietly falls back to the shared credential and
keeps working, which is exactly why this is `minor` rather than the kind of thing that stops a task cold.
But it does lose the thing per-room keys exist for: cost attribution, `dirty`/`ahead` tied to a specific
room's own spend, and the `keyed: no` state the panel now has to carry and explain instead of the mint
simply working once the gateway is back.

## Closed 2026-10-11

Fixed by 53219110 (archive: «fix: widen room key mint retry window past a real gateway restart») (the room key mint retry window outlasts a real gateway restart) and c7e15167 (archive: «fix: a dispatch whose key mint fails deletes the room instead of…») (a dispatch whose key mint fails deletes the room instead of running it keyless), with 3c676a1b (archive: «fix: every gateway call in room_keys survives the proxy restarting…») (every gateway call in room_keys survives the proxy restarting).
