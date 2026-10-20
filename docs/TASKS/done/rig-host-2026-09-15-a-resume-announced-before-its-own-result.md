---
id: rig-host-2026-09-15-a-resume-announced-before-its-own-result
project: free-llm
source: owner-request
severity: major
evidence:
  - "`journalctl -u room-outcome-audit` on LXC 109 (UTC), 2026-09-15 18:00:18-19, three consecutive
    lines about one room: `resumed 7e5d05e0 off hold (vicus-e2e-60-twenty-eight-red-after-yesterdays-work
    back on code)`, then the Telegram announcement *A held room resumed by itself*, then
    `[!!] 7e5d05e0 not resumed: HTTP Error 409: Conflict`. The room ended the pass in `error`. Two of the
    rig's four rooms (`7e5d05e0`, `a82e6190`) were sitting in `error` when this was raised."
  - "The 409 was this file resuming the same room twice in one pass, not a refusal of the resume that
    mattered. `main()` calls `hold_stranded_lane()` first (room-outcome-audit:919 pre-change) and
    `resume_transient()` second off the `rooms` page fetched at the top of `main()`. Canvas's own event
    stream for the room (`GET /api/conversations/7e5d05e0-b873-4c47-b717-d4d6d2693abd/events/search`)
    shows `execution_status: running` written at 18:00:18.704506 (event 192a46a8) - so the second POST
    hit a room the first POST had already started, while the stale page still read `error`."
  - "Which of review-server's four `run` refusals fired, proven rather than inferred. The other candidate,
    `lane_pause()` (review-server:8202-8207), was not it: `/var/lib/review-server/lane-pause.json` does not
    exist on 109 and `guard.json` had `paused_until: 0`. That leaves review-server:8208-8209,
    `a room in state '%s' is not resumed`. Reproduced live against the panel on 109 with a room that was
    genuinely running: `str(error) -> HTTP Error 409: Conflict` / `body -> {\"ok\": false, \"error\":
    \"a room in state 'running' is not resumed\"}`."
  - "The panel's own `/var/lib/review-server/actions.log` confirms the shape: exactly one
    `2026-09-15 18:00:18 room run 7e5d05e0-b873-4c47-b717-d4d6d2693abd -> 200` and no second entry for
    that second, because a 409 is returned before `note_action()` is ever called (review-server:8205-8215
    all `return` above the `note_action` in the `action == \"run\"` block at 8216)."
  - "`str(error)` on a `urllib` `HTTPError` is `HTTP Error 409: Conflict` and nothing else. Both resume
    sites logged exactly that (`room-outcome-audit:442` and `:763`, pre-change), discarding the body that
    names which of four identically-coded refusals fired. Forty minutes of this investigation went into
    recovering a sentence the process already had in its hands."
  - "The room was never resumable in the first place, and nothing said so. Its own last three
    `ConversationErrorEvent`s are `LLMAuthenticationError: ... Received API Key = sk-...Vaxw, Key Hash
    (Token) = 8b84808c...b569. Unable to find token in cache or `LiteLLM_VerificationTokenTable``,
    classified by canvas `{kind: auth, retryable: false, user_action: settings}`. `room_keys.listing()`
    against the gateway returned three keys - `room-a82e6190-...`, `room-7e80f8e9-...`,
    `room-27193055-...` - and none for `7e5d05e0`; `GET /api/profiles` likewise had `roomkey-27193055`,
    `roomkey-7e80f8e9`, `roomkey-a82e6190` and no `roomkey-7e5d05e0`."
  - "That key was destroyed by this same file, sixteen hours earlier, by the sweep race fixed later the
    same day: `03:28:50 room key minted 7e5d05e0`, `03:28:51 dispatch vicus/... -> ok` (actions.log),
    `Sep 15 03:28:51 swept 1 key(s) whose room is gone: room-7e5d05e0-vicus-e2e-60-twenty-eight-red-after-
    yesterdays-work` (journal). The room made exactly one tool call in its whole life - a `terminal`
    running `cat /workspace/vicus/docs/TASKS/vicus-e2e-60-...md` at 03:29:42 - and died on the next model
    call. 19 events total, 1 `ActionEvent`, 1 `ObservationEvent`, 3 `ConversationErrorEvent`."
  - "So the hold ran a room that could not run, and the timing is what made the log lie: `running` at
    18:00:18.704506, `error` again at 18:00:19.012065 - 308 ms - and the `resumed ... off hold` line plus
    its Telegram announcement had both already been printed, because the old code branched on
    `answer.get(\"ok\")` alone (room-outcome-audit:767-771, pre-change), which only means canvas accepted
    `POST /api/conversations/<cid>/run`. `resume_transient()` has had a `retryable: false` gate since
    overseer-opus-2026-09-13 (room-outcome-audit:403-417); `hold_stranded_lane()` shipped without one."
acceptance: "a room the hold can resume is resumed and announced only after the room is observed out of
  `error`; a room the hold cannot resume is released and reported with the reason in the log instead of a
  success line; no pass ever sends two `run` POSTs for the same room; and a 409 from the panel is logged
  with the panel's own sentence, not just its status line. Proven live on LXC 109 with
  `systemctl start room-outcome-audit.service` and its journal, plus the live state of every room before
  and after."
generated_by: owner-request
proposed_on: 2026-09-15
---

# The announcement came first, and the thing it announced had already failed

Three faults were stacked in three log lines, and only one of them was the 409.

**The 409 was benign and self-inflicted.** `hold_stranded_lane()` resumed `7e5d05e0` successfully.
`resume_transient()`, running next in the same pass off the room list fetched before that resume, POSTed
`run` for the same room 0.3 s later. The panel refused it, correctly — `a room in state 'running' is not
resumed`. The comment that stood at the call site in `main()` said `held_cids` did not need passing to
`resume_transient()` because its lane gate ("is on %s, which does not answer - the hold deals with that")
already covered the overlap. That was exactly backwards: the hold only resumes a room at the moment its
lane has *just* become usable, which is precisely the moment the lane gate cannot fire. `held_cids` is
now passed (room-outcome-audit:929), the same way it already was to `replace_stranded()` (:932).

**The 409 was unreadable because the body was thrown away.** Four different refusals in that handler
answer 409, and `str(error)` is the same string for all four. `panel_reason()` (:350) reads the body and
appends the panel's own sentence. Measured live on 109 after deploying:

```
old log line would read : HTTP Error 409: Conflict
new log line reads      : HTTP Error 409: Conflict - a room in state 'running' is not resumed
```

**The real defect was underneath both.** The room had no gateway key — this file's own sweep had revoked
it one second after dispatch minted it, at 03:28:51, in the race fixed earlier the same day. Canvas said
so in plain language on every one of its error events (`kind: auth, retryable: false`). The hold read
none of it, ran the room anyway, printed success, announced success to Telegram, and 308 ms later canvas
wrote `error` again.

So the hold now does two things it did not do:

* it reads the room's own classification before running it, and a `retryable: false` room is released
  from the hold and reported honestly (:828-843) instead of being run against a verdict that will not
  change — the gate `resume_transient()` has had since 2026-09-13;
* it reads the room *back* before claiming anything. `settled()` (:505) watches the room for up to 20 s
  and returns what actually happened; a room that goes straight back to `error` is logged as
  `was run off hold and went straight back to error - not counted as resumed (attempt N of 20)` with the
  new classification quoted (:869-878), and only a room observed out of `error` reaches `resumed` and the
  announcement.

`given_up` is deliberately *not* appended in the `retryable: false` branch: that list feeds the "its own
lane never came back inside the bound" message, and here the lane did come back. Saying so would have
been a second wrong sentence about the same room.

## Proved live

Deployed by `rig/.a-resume-announced-before-its-own-result.py` (`ast.parse`, mode-preserving `os.chmod`
+ atomic `os.replace`, backup `/usr/local/bin/room-outcome-audit.bak-resume-announced-before-its-own-
result`, and a refusal if the staged content either lacks the change or is byte-identical to what is
installed). Live md5 before deploy `4f2791f4a6c98645a92802d1dd9328fe`, identical to the committed
pre-change file; after deploy `352abed9215ed5ca7b834b8fab937ab6` on both the host and this repo. Re-running
the script is a no-op: `the resume already waits for its own result`.

The hold's state was seeded with the two rooms in exactly the condition that produced the defect
(`7e5d05e0` and `7e80f8e9`, both held on `code`, which `guard.json` calls usable) and the unit was
triggered by hand. `systemctl start room-outcome-audit.service`, 19:05:08 UTC:

```
  7e5d05e0 stopped being held: code answers again, but its own last error is `kind: auth,
      retryable: false` - running it would only repeat it
  *A held room's lane came back and the room still cannot run.*
  7e80f8e9 left the hold on its own (now running)
  7e5d05e0 is held (hold_stranded_lane owns it this pass) - not resuming it again
  7e5d05e0 is held (hold_stranded_lane owns it this pass) - not replacing
```

No `run` POST was sent for a room that could not run, no success line was printed, and the line that used
to be the duplicate POST and its 409 is now the skip. `settled()` was exercised directly against the live
canvas from the deployed file: `settled(27193055 running) -> running`, `settled(7e5d05e0 error) -> error`.

## The two stuck rooms

`7e5d05e0` (vicus-e2e-60) could not be resumed as itself: its key value is unrecoverable (the gateway row
was deleted at 03:28:51 and `forget()` took the kept `roomkey-7e5d05e0` profile with it; canvas exposes no
read for either), and installing a *new* key on a room that has already made calls runs into
`switch_llm`'s first-write-wins per `usage_id`, which review-server:3256-3259 documents as "would not race
— it would silently do nothing, and the room would spend the whole task on the shared key while the panel
reported it as keyed". The room had produced nothing to lose — one `cat` of its own task file — so it was
deleted through the panel (`{"ok": true, "status": 200, "revoked": [], "revoke_error": ""}`; the empty
`revoked` list is the missing key again) and the task re-dispatched through the panel. New room
`53e0caf7-b009-4b5c-8798-407e07563c4c`, `execution_status: running` on `litellm_proxy/code`, with
`room-53e0caf7-vicus-e2e-60-...` present in `room_keys.listing()` a minute later — the sweep race really
is fixed.

`a82e6190` (pie-js-16) was already `running` when this was picked up and had been re-laned to
`litellm_proxy/plan` at 17:35:19. It timed out at 19:06:17 (`LLMTimeoutError`, `{kind: transient,
retryable: true}`) and `resume_transient()` put it back at 19:08:11, `attempt 2 of 3`, with no 409 in the
pass. It is *not* on the model that burned its 300-iteration budget: `/etc/litellm/config.yaml` now has
`plan -> nvidia_nim/z-ai/glm-5.3-flash` with
`plan-fb4 -> openrouter/inclusionai/ling-3.0-flash-sante:free` fifth of six, and `guard.json` measured
`plan.served = nvidia_nim/z-ai/glm-5.3-flash`. What it is doing on that lane is a different question and
is written up separately — see
`docs/TASKS/proposed/rig-model-2026-09-15-a-resumed-room-on-plan-makes-no-tool-calls-at-all.md`.

Room states, LXC 109, before (19:04 UTC) and after (19:08:54 UTC):

```
before                                     after
7e5d05e0 error    litellm_proxy/code       53e0caf7 running litellm_proxy/code      (vicus-e2e-60)
a82e6190 running  litellm_proxy/plan       a82e6190 running litellm_proxy/plan      (pie-js-16)
7e80f8e9 running  litellm_proxy/code       7e80f8e9 running litellm_proxy/code      (rig-panel-75)
27193055 running  litellm_proxy/reasoning  27193055 running litellm_proxy/reasoning (kontrl-ts-16e)
```

Four rooms on the rig, four running.
