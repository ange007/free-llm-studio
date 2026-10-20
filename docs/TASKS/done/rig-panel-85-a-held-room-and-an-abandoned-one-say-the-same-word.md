---
id: rig-panel-85-a-held-room-and-an-abandoned-one-say-the-same-word
project: free-llm
source: owner-report
severity: major
evidence:
  - "`room-outcome-audit` (109, 15-minute timer) holds a room whose own model lane has gone unusable
    rather than leaving it flatly in `error` - tracked in its own `/var/lib/review-server/room-audit.json`,
    key `held`, resumed automatically once the lane answers again, bounded by `HOLD_LIMIT = 20` attempts
    or `HOLD_MAX_AGE = 6 * 3600` s (`room-outcome-audit:346-347`). Read live, 2026-09-15/16 (times below
    are 109's own UTC clock): `held` carried exactly one entry, `{\"a82e6190-fe66-479f-9b1b-3f92dcdc1af4\":
    {\"task\": \"pie-js-16-one-class-with-270-members\", \"project\": \"components/pie-js\", \"lane\":
    \"plan\", \"since\": 1789502004.383923, \"attempts\": 0}}` - held since 2026-09-15 19:53:24 UTC, 0
    attempts so far. `held_gave_up` carried `{\"7e5d05e0-b873-4c47-b717-d4d6d2693abd\": true}` - a
    permanent tombstone with no other field once a hold outlives the bound; that room had already aged
    off canvas's own `limit=40` room list by the time this was verified, so its gave-up rendering could
    not be exercised against a currently-listed room this pass (implemented and traced by hand instead -
    see 'Not exercised live' below)."
  - "`grep -c 'room-audit\\|\"held\"' devtools-stacks/host-scripts/review-server` was 0 before this change:
    `dash_rooms()` computed `\"status\": conv.get(\"execution_status\") or \"?\"` from the raw canvas
    record alone. `curl http://127.0.0.1:8099/api/dash/rooms` on 109, before this change, answered
    `\"status\": \"error\"` for `a82e6190...` with no other field distinguishing it from a room nobody is
    watching - the same word a room `room-outcome-audit` gave up on three hours ago would also show, and
    the same word a room that will never be touched again shows."
  - "The rendering side already has the pattern this needed: `gateBits()` (review-server, next to
    `statusPill()`) appends a second pill with its explanation in `title` rather than folding a second
    fact into the bare status word - the same shape this fix reuses for `heldBits()`."
acceptance: "A room `room-outcome-audit` is holding renders on the panel's Rooms tab as visibly held/
  retrying - not bare `error` - showing roughly how far it is against the attempt/time bound and since
  when, in both `uk` and `en`. A room it gave up on renders as a distinct, separately-worded state.
  Verified live: `/api/dash/rooms` on 109 answers `held: true, held_attempts: 0, held_since:
  \"2026-09-15T19:53:24Z\", held_lane: \"plan\", held_limit: 20, held_max_age_h: 6, held_gave_up: false`
  for `a82e6190...`, and the traced `heldBits()` output for that row reads (en) `held` with title
  \"room-outcome-audit is holding this room: its own lane (plan) is unusable right now. Attempt 0 of 20
  (or up to 6 h), held since 2h ago - resumes on its own once the lane answers.\", and (uk) `тримається`
  with the equivalent Ukrainian sentence."
generated_by: claude-sonnet-5
---

# A held room and an abandoned one said the same word

## What `room-outcome-audit` already does, and what the panel never knew about it

`room-outcome-audit` is a second, independent mechanism from `resume_transient()`/`replace_stranded()`:
when a room dies because its own lane (`agent.llm.model`'s `litellm_proxy/<lane>` suffix) is not in
`guard.json`'s `usable_lanes`, it holds the room - touches nothing on canvas's side, just declines to call
`/run` - and tries again every pass once the lane comes back, bounded by `HOLD_LIMIT` (20 attempts) or
`HOLD_MAX_AGE` (6 hours wall-clock) so a permanently dead lane does not hold a room forever. This is a
working safety net, added 2026-09-15 after pie-js-16 burned three rooms in one day to a fleet condition
(three of four agent lanes dead) that cleared inside the hour.

None of that reached the panel. `dash_rooms()` builds each room's row straight from the raw canvas
record - `\"status\": conv.get(\"execution_status\") or \"?\"` - with zero references anywhere in
`review-server` to `room-audit.json` or to `held` before this change. A room `room-outcome-audit` is
actively retrying every 15 minutes and a room nobody will ever touch again both answer `execution_status:
error` and nothing else, so the panel showed them identically. Verified live: `a82e6190-fe66-
479f-9b1b-3f92dcdc1af4` was `held` in `room-audit.json` (since 2026-09-15 19:53:24 UTC, 0 attempts) and
`error` with no other signal in the panel's own `/api/dash/rooms`.

## The fix

Five pieces, all in `devtools-stacks/host-scripts/review-server` (the file that actually serves the dash
page's HTML/JS - `dash-page.html` is an unreferenced dev leftover, confirmed by `grep -rl dash-page.html
devtools-stacks` finding nothing that serves it):

- `room_holds()`, next to `lane_pause()` (which already reads a sibling state file, `lane-pause.json`, the
  same defensively-empty-on-error way): reads `room-audit.json`'s `held`/`held_gave_up` once, returns
  `({}, {})` for a missing or unreadable file rather than failing the page.
- `_epoch_iso()`: `held[cid][\"since\"]` is a raw `time.time()` float; every other timestamp a room row
  carries is an ISO string the JS `ago()`/`at()` helpers already read, so a held room's age renders the
  same way as everything else on its row.
- `dash_rooms()` calls `room_holds()` once per page load (not once per room, next to where `served` and
  `keys` are already computed the same way) and adds six fields to every row: `held`, `held_attempts`,
  `held_since`, `held_lane`, `held_limit`, `held_max_age_h`, `held_gave_up`.
- `heldBits(room)`, next to `gateBits()`: the same "explain the status, don't just show a bare word"
  pattern that function already uses for the merge gate - a pill with the explanation in `title`, wired
  into `drawRooms()`'s room table beside `gateBits(r)`. A held room gets a `wait`-styled pill (`held`/
  `тримається`); a given-up one gets an `err`-styled pill (`gave up`/`здався`) - distinct on purpose, since
  a held room may still resolve itself and a given-up one needs a person, and `held_gave_up` (a permanent
  tombstone once written) is the only signal available for the second case.
- Four new `t()`/`addDict()` labels, uk and en both: `roomHeld`/`roomHeldHint`, `roomGaveUp`/
  `roomGaveUpHint`.

## Verified live

Patch script: `rig/.a-held-room-is-not-a-plain-error.py`. Confirmed the live file's md5
(`13b7bf91f2504c010a9bb16adb4a89d4`) before patching; it did not match this repo's own HEAD copy of
`review-server` (HEAD carries an unrelated, already-committed-but-not-yet-deployed `unattributed`/amber-
cutoff fix from `rig-model-2026-09-15`, ten lines' worth) - the patch script's anchors and replacements
were written against the fetched live text directly (every anchor confirmed identical, same line numbers,
in both the live file and this repo's pre-change working tree) so it applies independent of that drift.
Dry-run against a copy of the live file produced output that diffs from this repo's own edited working
tree by exactly that pre-existing, unrelated drift and nothing else. `ast.parse` on the whole file and
`node --check` on the extracted `<script>` block both passed before deploy; the patch script re-running
against its own output printed "already patched" (idempotent).

Deployed to 109: md5 before `13b7bf91f2504c010a9bb16adb4a89d4`, after `2d36f3e5e5b30145e17ac003723359b8`,
byte count `475653 -> 481098`, mode preserved (`-rwxr-xr-x`, confirmed after write - not assumed), backup
at `/usr/local/bin/review-server.bak-held-room-is-not-a-plain-error`. `systemctl restart review-server`
came up clean (`journalctl -u review-server`, no new errors past the restart line). `curl
http://127.0.0.1:8099/api/dash/rooms` (port 8099, not 8100 - that one is HTTPS) on 109 answered, for
`a82e6190-fe66-479f-9b1b-3f92dcdc1af4`: `\"status\": \"error\", \"held\": true, \"held_attempts\": 0,
\"held_since\": \"2026-09-15T19:53:24Z\", \"held_lane\": \"plan\", \"held_limit\": 20,
\"held_max_age_h\": 6, \"held_gave_up\": false` - the exact room named in the report, now carrying the
information that distinguishes it from abandonment. All four of this rig's rooms were read-only queried,
none were run, stopped, or deleted.

Rendered text, traced by extracting the exact `esc()`/`t()`/`ago()`/`heldBits()` bodies into a standalone
`node` script (no browser available in this session) and calling `heldBits()` with the live row:

- en: pill text `held`, `title` = "room-outcome-audit is holding this room: its own lane (plan) is
  unusable right now. Attempt 0 of 20 (or up to 6 h), held since 2h ago - resumes on its own once the
  lane answers."
- uk: pill text `тримається`, `title` = "room-outcome-audit тримає цю кімнату: власна смуга «plan» зараз
  недоступна. Спроба 0 з 20 (або до 6 год), тримається з 2 год тому - відновиться сама, щойно смуга
  запрацює."
- Synthetic `held_gave_up: true` row (no real room on this rig currently carries it - `7e5d05e0`, the
  live tombstone, had already aged off canvas's own room list): en pill `gave up`, uk pill `здався`, with
  the corresponding explanatory `title` in each language.

Not exercised live: an actual browser render of the pill (traced the JS logic and the exact string output
instead - `mcp__plugin_playwright` tools were not available in this session), and the `held_gave_up`
pill against a real, currently-listed room (none of this rig's four current rooms carry that flag right
now - `7e5d05e0` does, but is no longer in canvas's own room list to query for confirmation).

Gateway/panel health after deploy: `http://127.0.0.1:8099/api/dash/rooms` and `/api/dash/usage` on 109
both `200`; `curl http://127.0.0.1:4000/health/liveliness` on the gateway (104) answered `"I'm alive!"`.

Branch: this worktree's own branch (`agent-a0f9eae79fcb43d1a`). Not pushed, not merged.
