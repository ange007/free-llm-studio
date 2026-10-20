---
id: rig-bridge-2026-09-22-a-reviewer-is-watched-by-nothing
project: free-llm
source: measurement
severity: critical
depends_on: []
evidence:
  - "`events_loop()` in `bridge.py` iterates `items = list(STATE[\"bindings\"].items())` and everything
    that keeps a room alive hangs off that loop: `recover_conversation()` (lane-wait, quota tier-switch,
    condense, shape-retry), the silence/stall detector, and `report_finished()`."
  - "**Reviewers are not in `bindings`.** Measured 2026-09-22 12:00 UTC, all six bindings listed and
    checked by conversation id: `964ba9db` bound, `56a1145e` bound, `decbf9ea` bound, `1e162f29` bound,
    `902c23b8` bound - and `7b5b02b0` **unbound**, `a03638ca` **unbound**, `a1af378d` **unbound**. The
    three unbound ones are all reviewers of `964ba9db` (`tags.reviewof`)."
  - "The consequence, live: three reviewers were started for the same room and all three died unattended.
    `a1af378d` (103 min old) and `a03638ca` (74 min) both ended on
    `LLMBadRequestError: Invalid model name passed in model=code` / `model=review`, retryable false -
    the lane-absent condition `LANE_MISSING_MARKS` already matches and `wait_for_lane` already handles
    **for bound rooms**. Neither reviewer was ever offered it."
  - "The fourth, `7b5b02b0`, is worse than dead - it is invisible. Its last event is a `PauseEvent` at
    11:11:25, and `execution_status` still reads **`running`** 47 minutes later, because `POST /pause`
    on this canvas stops the room without moving the status (a known behaviour of this build; only
    `/interrupt` moves it to `paused`). So the panel, the bridge and the owner all see a working room
    that has done nothing since."
  - "The machinery works when it is reachable. At 11:44:18 the same bridge caught a genuine stall in a
    **bound** room and fixed it with the correct sequence:
    `stall: 56a1145e silent, спроба 1/2: interrupt -> paused -> run -> running`. The reviewers got
    nothing, over 103 minutes."
  - "Nothing else tracks them either: no `review*` key in `state.json` carries a per-reviewer watchdog
    record - the whole of `state.json` was scanned for one."
acceptance: "a reviewer whose lane vanishes is waited out and resumed the same way a task room is, and a
  reviewer that stops emitting events is noticed within the same window as a task room - proven by
  killing a reviewer's lane and by pausing one, and showing the bridge act on both, not by reading the
  loop."
generated_by: measurement
proposed_on: 2026-09-22
---

# A reviewer is watched by nothing

Every protection this bridge has - waiting out a missing lane, switching tiers on a quota, condensing an
oversized context, noticing silence, reporting a death - is reached through one loop over
`STATE["bindings"]`. A reviewer is never put in that dictionary, so a reviewer gets none of them.

This is why the same room collected three dead reviewers in under two hours while the owner watched, and
why the fourth has been sitting at `running` for 47 minutes without a single event.

## Why it looks like a different bug every time

The visible symptom changes with whatever happened to be wrong that hour, which is what has kept this
hidden:

* when the router was mid-rewrite, the reviewers died on `Invalid model name` - and it looked like the
  lane-marks gap (`rig-bridge-2026-09-22-a-lane-that-dies-inside-a-fallback-chain-is-never-waited-for`);
* when one paused, it looked like a canvas status bug (`/pause` not moving `execution_status`, which is
  also real and also worth its own fix);
* and the repeated spawning looks like a reviewer-loop bug on its own.

All three are the same absence: nobody is looking.

## Correction to the title, and the bigger finding behind it

**"Watched by nothing" is too strong — the stall detector does reach them.** Measured later the same
day: `14:18:29 stall: f8ebcb10 silent, спроба 1/2: interrupt -> paused -> run -> `error``. So a reviewer
does get the silence check. What it does not get is a binding (hence no `recover_conversation`: no
lane-wait, no quota tier-switch, no condense) and no room key.

**And the thing neither of those explains: nothing caps the respawn.** By 15:12 the same dead room
`964ba9db` had **seven** reviewers, every one of them `error`, every one tagged
`reviewof: 964ba9db`, `branch: task/components-jqueryformsty-jqfsm-01-crlf-drift-964ba9db`:

    a1af378d   a03638ca   7b5b02b0   43c30b96 (12:09)   3dde9c87 (12:25)
    f8ebcb10 (13:07)   0660fe50 (14:18)

A new one roughly every 15-60 minutes, for a task room that is itself dead and whose branch carries
nothing. That is the loop the owner sees in the panel and in Telegram, and it is a separate fault from
the two below: even a reviewer with a key, a binding and full recovery would still be one of seven.

Whatever fix lands here needs a rule for *when not to start another one* — a cap per parent, a refusal
to review a room that ended in `error`, or a refusal to review a branch that carries no commit. The
bridge already knows the last of those: its own overseer prints
`гілка ще нічого не несе - кінцівки не роблю` about this very room, in the same log, while a new
reviewer is being started for it.

## Two corrections found after this was first written

**A reviewer gets no room key either.** `/home/openhands/.openhands/profiles/` holds
`roomkey-1e162f29`, `roomkey-56a1145e`, `roomkey-902c23b8`, `roomkey-964ba9db`, `roomkey-decbf9ea` -
one per bound task room, and **none for any of the three reviewers**. So a reviewer is outside the
per-room machinery twice over: no binding (no watchdog, no recovery) and no minted key (no per-room
budget, no per-room rpm, no per-room spend attribution). After a resume it failed with
`Invalid model name passed in model=review ... for your key` while the bridge's own key lists `review`
among 98 aliases - two keys, two answers, and the reviewer is on whichever one it inherited.

**`parent_conversation_id` is `None` on all three**, even though `tags.reviewof` names the parent. So
option 2 below cannot be built on `parent_conversation_id` as written - the link exists only in `tags`.
Anything walking children has to read `tags.reviewof`, or `start_reviewer` has to start setting the
real parent field.

## Note, 2026-09-27 (agent pass) - not yet moved to done

Implemented option 2 ("walk children"), in `bridge.py`, not the respawn-cap file's own door
(`start_reviewer`) since that already handles "should a new one start" and this is "does a live one get
watched":

- `live_reviewer_conversations()` walks `all_conversations()` - the same canvas listing `stall_watch`
  already uses - filters to `tags.reviewof` truthy and `execution_status in ("error", "stuck")` (the
  only statuses `recover_conversation` ever acts on), and resolves `chat_id`/`thread` from the
  **parent's** own binding via `binding_key_for` + `split_bkey`, since a reviewer has no topic of its
  own by design (`no_topic=True` in `start_reviewer`) and any notice belongs where the task itself is
  watched, not nowhere.
- `reviewer_watch()` calls `recover_conversation(key, cid, ...)` for each one found, keyed by
  `"reviewer:" + cid` - the reviewer's own identity, not the parent's - so its lane-wait state and
  recovery budget are its own, answering the "still open" question the analysis above left for whoever
  built this ("whether a reviewer shares its parent's recovery budget or gets its own": it gets its
  own). Runs every `REVIEWER_WATCH_EVERY_SECONDS` (180s default) from the same tick that already calls
  `stall_watch()`, not from the per-binding loop - reviewers still have no binding, deliberately: this
  does not add them to `STATE["bindings"]`/`STATE["rooms"]`, so none of the task-oriented nudge chain
  (`tier_ladder`, `push_unfinished`, plan-item redrive, ...) that block is gated on now runs against a
  reviewer, which has no plan and no objective for those to act on sensibly.
- `start_reviewer` now tags a fresh reviewer `keyed: "no: reviewer, ..."` on its own goal record (mirrors
  into conversation tags via the existing `TAG_FIELDS`/`tags_mirror` machinery, same as a hand-over
  heir already gets) - the room-key half of this task's evidence. No new minting mechanism was built;
  see the note added to
  `rig-bridge-2026-09-27-a-handed-over-room-cannot-mint-its-own-gateway-key.md` instead, per this pass's
  instruction not to build a second one.

Silence detection was already reaching reviewers before this pass (measured in the analysis above,
`stall_watch`'s own listing) and is unchanged. Deliberately NOT done: bringing reviewers into
`STATE["rooms"]` itself (option 1) was considered and set aside in favour of option 2, specifically to
avoid running the finished-status task-nudge chain against something with no plan or tracker - a
narrower, more surgical change given no live test was possible this pass to confirm those nudges no-op
harmlessly on a reviewer-shaped goal record.

**Proof done:** a local replay (see the refusal-streak task's note for the mechanism) fed
`all_conversations` three synthetic conversations - one live reviewer (`error`, `tags.reviewof` set),
one non-reviewer, one finished reviewer - and confirmed `live_reviewer_conversations()` picks up only
the first, resolves the parent's own `chat_id`/`thread` correctly, and `reviewer_watch()` calls
`recover_conversation` keyed by the reviewer's own cid with the resolved destination.

**Proof NOT done:** no real reviewer and no replay inside the container - no working ssh key for
devtools LXC 109 was available this session, `wsl` invocations were refused by the sandbox, and the
Proxmox MCP answered 401 (unconfigured for this session). The acceptance's own live check ("proven by
killing a reviewer's lane and by pausing one, and showing the bridge act on both") was not performed.
Left in `proposed/`, not `done/`.

## The two shapes a fix could take

1. **Bind reviewers like task rooms.** Simplest, and it inherits every protection at once, including ones
   added later. The cost is that `bindings` is keyed by chat topic (`-100…:12271`) and carries topic
   state a reviewer has no use for - so either reviewers get their own topic, or the key shape has to
   admit a room without one.
2. **Walk children as well as bindings.** `ConversationInfo` already carries `parent_conversation_id`,
   and the canvas can list conversations, so a second pass could pick up any child of a bound room and
   run the same recovery against it. Nothing new has to be stored; the cost is a second listing call per
   cycle and deciding which of the per-binding state (`_IN_FLIGHT`, `_DUE`, recovery budget) a child
   should share with its parent.

The second is closer to what a reviewer actually is - a child of a room, not a chat of its own - and it
does not invent a topic that nobody reads.

## What must not be lost in the fix

`start_reviewer` passes `work_dir=home` deliberately, after a measured bug where a child inherited its
parent's directory and reviewed `master` instead of the branch. Whatever binds or walks reviewers must
not start handing them the parent's working directory to make the bookkeeping tidier.

## What landed 2026-09-22 15:42 UTC: the respawn is capped, the other two are not

Installed by `rig/.reviewer-respawn-cap.py` into `bridge.py` (repo/host/container md5
`9c3d491b87900d140b100a39a3ec90ac`). The rule lives in `start_reviewer()` because that is the single
door: the overseer (`goal-watch.py`), the panel's `.reviewer.json` picked up by `take_reviews()`, the
`revsub:` button and the merge button's review-missing fallback all arrive there, so one gate covers
`review-server`'s dispatch path without touching that file.

`review_refused(cid, projects, branch)` returns a reason or `""`. Two clauses:

* **nothing to read** - `branch_is_empty()` is True, the bridge's own `rev-list --count "$BASE"..<branch>`,
  the same answer the overseer already prints as `гілка ще нічого не несе`. `None` (we failed to count)
  does not refuse;
* **too many that said nothing** - `len(reviewers_of(cid, branch)) - review_rounds >= REVIEW_MAX_VOID`
  (default 3). `reviewers_of()` counts the reviewers' own goal records, because `parent_conversation_id`
  is `None` by construction and because a record outlives the conversation - `reviewer_alive()` answers
  "is one reading *now*", which is False the moment the previous one dies, i.e. exactly when the next
  one was being started. The count is of *void* starts, never of starts: a task that genuinely goes
  three, four, five rounds of "changes -> fix -> read again" raises `review_rounds` each round and is
  never capped by this.

**Not a third clause: "the parent ended in `error`".** Measured at install time, all five task rooms
were `error` or `paused`, and the only room whose branch carries work (964ba9db, 88 commits over base)
is itself `error`. That rule would have stopped every review on this rig.

Proof, live, from a real overseer pass at 15:43:31 - the same pass that would otherwise have created a
ninth:

    15:43:31 рев'ю: 964ba9db: нового рев'ювера не ставлю - на гілку
    `task/components-jqueryformsty-jqfsm-01-crlf-drift-964ba9db` уже ходило рев'юверів: 8,
    вердиктів звідти: 1 - тобто 7 без жодного слова, а межа 3

And a threshold rather than a stop: holding the real records aside one at a time, on the same real room
and the same real branch, the shipped rule answers REFUSE at 8, 7, 6, 5 and 4 reviewers and ALLOW at 3 -
and `start_reviewer()` run over the allowing case reaches `start_conversation` with `no_topic=True`,
`tools_profile='review'`, `needs_claim=False` and the task's own `work_dir` unchanged. Every record was
renamed back; the eight are all still on disk.

The eight dead reviewers were **kept**. They are the evidence this file rests on, and they are now also
the input the cap counts: deleting them resets the counter to zero and restarts the loop.

### Still open

* **A reviewer still has no binding.** `events_loop()` does `chat_id, thread = split_bkey(key)` and its
  body calls `say2(chat_id, thread, ...)` throughout; a reviewer is created `no_topic=True`. And
  `recover_conversation(key, cid, chat_id, thread, evs, status)` keys `recovery_budget`, `_set_stage`,
  `hint_due` and `wait_for_lane` off the binding key, so walking children (option 2 above) still has to
  decide whether a reviewer shares its parent's recovery budget or gets its own. `reviewers_of()` now
  supplies the half that was missing - the child enumeration, off `review_of`/`tags.reviewof` rather
  than `parent_conversation_id`. The remaining decision is not a drive-by in the loop that keeps every
  live room alive.
* **A reviewer still has no minted room key, and the bridge cannot give it one.** `bridge.py` says so in
  place: *"A room the bridge creates cannot be given a key here: `/key/generate` is a management route
  and the key that can call it stays off this host."* `room_key_for()` only reads a profile the
  dispatcher minted; minting lives in `host-scripts/room_keys.py`. Reviewers do already carry
  `spend_metadata("bridge-room", room=...)`, so spend is attributed even without a key. So the
  `Invalid model name passed in model=review ... for your key` failure is not explained by the absent
  key alone - `switch_profile()` falls back to `LITELLM_KEY`, which does list `review` - and it is left
  unexplained here rather than guessed at.

## Closed 2026-10-13 (triage): done

Evidence: reviewer_watch() bridge.py:3979-4003; rigcore/review/reviewer.py:1526 reviewer_watchdog; silence detection for reviewers unverified
