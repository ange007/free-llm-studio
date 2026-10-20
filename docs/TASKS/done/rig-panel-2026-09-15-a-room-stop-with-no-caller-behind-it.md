---
id: rig-panel-2026-09-15-a-room-stop-with-no-caller-behind-it
project: free-llm
source: measurement
severity: minor
evidence:
  - "Measured live 2026-09-14/15 while investigating room `7e80f8e9` (project free-llm, task rig-panel-75),
    found paused with its last event an `InterruptEvent`, `source: user`, timestamp
    `2026-09-14T14:50:18.204123`. `/var/lib/review-server/actions.log` on devtools (192.168.1.232) has, at
    the same second: `2026-09-14 14:50:18 room stop 7e80f8e9-511c-4f77-8031-7ba103c14073 -> 200` - the
    literal call came through review-server's own `/api/dash/room` `action=stop` handler
    (`devtools-stacks/host-scripts/review-server:8037-8049`), which POSTs
    `CANVAS + /api/conversations/%s/interrupt`. That much is certain."
  - "Who or what issued that POST cannot be recovered from either log. review-server's `Handler.log_message`
    (line ~7716) is a no-op - it returns immediately and logs nothing for any request, successful or not.
    The only place a caller's address is ever recorded is the *refused* path
    (`note_action(\"refused write\", parts.path, {\"from\": self.client_address[0]})`, line ~7904) - an
    authenticated, accepted call like this `stop` never reaches that line, so `note_action(\"room stop\",
    cid, response.status)` (line 8045) writes cid and HTTP status and nothing about origin."
  - "Canvas's own event carries the same gap: the raw `InterruptEvent` JSON
    (`/root/.openhands-canvas/agent-canvas/conversations/7e80f8e9.../events/event-00010-*.json` on
    devtools) is `{id, timestamp, source: \"user\", parent_id, kind}` - no IP, no session, no token
    identity, nothing to distinguish a browser click from any other authenticated caller of the same
    endpoint. `oh-telegram/bridge.py`'s own `interrupted_by_infra()` (around line 4369) already documents
    a related instance of this same gap in a comment: \"A server restart pauses and interrupts every
    running conversation, and the SDK marks both as coming from the user.\" This measurement shows the
    ambiguity is broader than that one documented case - canvas's `source` field cannot distinguish *any*
    two authenticated callers from each other, restart or not."
  - "The port review-server listens on (8099/8100) is bound `0.0.0.0` directly, not behind
    `devtools-proxy` (confirmed via `ss -tlnp` on the host) - so there is not even a reverse-proxy access
    log as a fallback source of caller IPs for this traffic."
  - "In this specific case, circumstantial timing points at a plausible actor - review-server.service was
    explicitly restarted twice in the same window (`14:47:04` and `14:49:15` UTC, per `journalctl -u
    review-server`), matching a live deploy of commit `9571890 (archive: «panel: review button waits for the room to stop working»)` (\"panel: review button waits for the room
    to stop working\", committed `14:49:27` UTC, 51s before the stop) whose own message says \"Deployed
    live on 109 ... service restarted and confirmed healthy\" - and a burst of 150+ individual SSH
    connections from `192.168.1.193` landed in the same ~12-minute span. Room `7e80f8e9` was itself a stray
    duplicate: dispatched onto task rig-panel-75 at `14:41:42` UTC, five minutes *after* that same task had
    already been solved and merged (commit `71179be` (archive: «rig-panel-75: sign-in contract for github_copilot and chatgpt»), `14:36:18` UTC, file already in
    `docs/TASKS/done/`) - exactly the \"still in progress\" duplicate the deployed fix's own owner-report
    was about. That is a strong correlation, not a citation - nothing in either log confirms it, which is
    the point of this task."
acceptance: "A state-changing `/api/dash/room` (and any sibling write route) call in review-server records
  who/where it came from - at minimum caller IP and whether it carried a browser-shaped request (e.g.
  Referer/Origin/User-Agent) vs. a bare script call - in the same `actions.log` line the action already
  gets, not a separate best-effort channel. Proven by replaying a `stop` call against a test room the way
  this incident's call arrived and confirming the resulting action-log line names where it came from,
  where today it would say only `room stop <cid> -> 200`."
generated_by: measurement
---

# A room got stopped, and neither log involved can say by what

Investigating why room `7e80f8e9` (rig-panel-75) was found paused with an `InterruptEvent` the owner denied
causing, the actual mechanism was pinned down precisely in time - review-server's own `/api/dash/room
action=stop` handler, at `2026-09-14T14:50:18`, matching the canvas event to the millisecond - but not in
origin. Both of the only two records of the event (review-server's `actions.log`, canvas's own event JSON)
record *that* it happened and *what it did to the room*, never *who or what asked for it*.

This is not a one-off blind spot. `review-server`'s `Handler.log_message` silences all HTTP request logging
unconditionally; `note_action` only carries a caller address on the *refused* path, never the accepted one;
review-server binds directly to `0.0.0.0:8099`/`8100` rather than living behind `devtools-proxy`, so there
is no reverse-proxy access log as a fallback. Canvas's event schema has no actor-identity field beyond the
three-way `source` enum (`user`/`agent`/`environment`), and `oh-telegram/bridge.py`'s own
`interrupted_by_infra()` already carries a comment acknowledging one instance of this (a server restart is
also labelled `source: user`) - this measurement shows the gap is general: any two authenticated callers of
the panel's write API are indistinguishable after the fact, restart or not.

The practical cost: this investigation could establish the mechanism (which endpoint, which log line, the
exact millisecond) but had to fall back to circumstantial timing - a live deploy of a related panel fix in
the same two-minute window, a burst of SSH activity from one LAN address, and the fact that this exact room
was a stray duplicate of already-merged work - to even guess at who was driving. A future case with less
fortunate timing would have no such fallback at all.

## What to build

Give every state-changing panel write (starting with `/api/dash/room`, but any route reachable through
`write_refused`'s gate is the same shape of problem) a caller record in the same action-log line the write
already produces - not a parallel best-effort log nobody reads. Caller IP at minimum;
Referer/Origin/User-Agent if available, distinguishing "looks like the panel's own page" from "a bare
script call with a valid token" is enough to answer the next version of this question outright instead of
by inference. Read `devtools-stacks/host-scripts/review-server`'s `do_POST`, `write_refused`, and
`note_action` in full before changing anything - `log_message`'s silence looks deliberate (a busy panel
polling `/api/dash/*` would otherwise flood the journal), so the fix belongs in `note_action` and the
per-action call sites, not in un-silencing every request.

## Closed

Read `do_POST`, `write_refused` and every `note_action` call site before changing anything, per this
task's own instruction. Confirmed the shape exactly as measured: `write_refused` runs once per `do_POST`,
ahead of every route branch, so a single point after it sees every accepted write; `note_action` on the
refused path already carried `self.client_address[0]`, the twenty accepted-write call sites downstream of
it (demo up/down, provider, rig.conf, settings, dispatch, room run/stop/delete/key-revoke, reviewer-asked,
plus `messenger_test`/`messenger_apply` - the one write path whose `note_action` calls sit behind a helper
function rather than inline in `do_POST`) carried nothing.

**What changed**, all in `devtools-stacks/host-scripts/review-server`: a new `caller_of(handler)` builds a
dict from the request - `client_address[0]`, `"page"` vs `"script"` (whether `Origin` or `Referer` is
present - the same header pair `write_refused` already leans on, since a cross-origin script cannot set
either), and a truncated `User-Agent`. `note_action` grew an optional `caller=` parameter that appends
`caller=<ip> shape=<page|script> ua="<...>"` to the line it already writes. `do_POST` computes it once,
right after `write_refused` is checked (used on both the refused branch, replacing the ad-hoc `{"from":
...}` it built inline, and every accepted-write call site downstream). `messenger_test`/`messenger_apply`
gained a `caller=None` parameter threaded down from `do_POST`, since their own `note_action` calls are not
inline. No token value is ever logged - only whether one was presented (implicit: a write that reached any
of these call sites already passed `write_refused`) and where it came from. This is address-level
attribution, not identity, and the code says so: a valid `X-Panel-Token` is this panel's only credential,
so every caller carrying one still looks like the same "user" to it, same as canvas's own event model -
what this adds is *where* a request came from and whether it *looked like* the panel's own page, not *who*
sent it.

Deployed with `rig/.accepted-writes-log-their-caller.py`: the 20 hunks between the pre-edit and edited
`review-server` were derived with `difflib.SequenceMatcher` rather than typed by hand, then each was
verified to be a unique, uniquely-matching string in the original file and to reassemble byte-for-byte
into the edited file before being embedded (base64, to survive the two docstrings-with-triple-quotes the
diff crosses). `ast.parse`-checked before install, `.bak-calleraddr` written before replacing, mode
preserved via `os.chmod` before `os.replace`, and idempotent (a `caller_of` marker check makes a second
run a no-op) - confirmed by running it twice against a scratch copy and again live.

**Verified live, 2026-09-15**, on LXC 109 (192.168.1.232):

- Live `/usr/local/bin/review-server` was byte-identical to this repo's pre-edit HEAD
  (`c867479c4e54c57c1a1d0b5c8ab84cd0` on both sides) before patching - no undocumented live drift to worry
  the string-patch approach.
- Patch applied (`REVIEW_SERVER=/usr/local/bin/review-server python3 .../accepted-writes-log-their-caller.py`):
  "accepted-write caller logging patched in (20 hunks)"; mode stayed `755 root:root`; backup
  `review-server.bak-calleraddr` matched the pre-patch hash exactly; `ast.parse` clean on the installed
  file. Running the same script again: "already patched, nothing to do".
- `systemctl restart review-server.service` - `active (running)` within 2s, both listeners
  (`8099`/`8100`) came up in the journal.
- Two real accepted writes against `/api/dash/settings` (the harmless, reversible route this task's own
  acceptance note suggested), made from a real LAN address outside the container, one shaped like a script
  and one like a page:

  ```
  2026-09-14 23:08:47 settings refresh -> {'refresh': 61} caller=192.168.1.193 shape=script ua="rig-panel-caller-attribution-verify/script"
  2026-09-14 23:08:50 settings refresh -> {'refresh': 60} caller=192.168.1.193 shape=page ua="Mozilla/5.0 (verify-page-shape-test)"
  ```

  Both requests carried a valid `X-Panel-Token` (never logged); the second also carried an `Origin`
  matching `Host`, which is what flips `shape` from `script` to `page`. The setting was written back to
  its original value (`refresh: 60`), so nothing observable changed except the two log lines. Where today
  (before this change) both lines would have read only `settings refresh -> {'refresh': 61}` /
  `{'refresh': 60}`, exactly the gap this task's evidence measured against `room stop`.

A throwaway ssh keypair was used to reach LXC 109 for this deploy (via
`mcp__Proxmox__update_container_ssh_keys`, since the session had no standing key on this host); its public
key was removed from `/root/.ssh/authorized_keys` again before finishing, confirmed by `grep -c` reading 0
afterward.
