---
id: rig-canvas-2026-09-22-a-roomkey-profile-is-made-for-every-room-and-deleted-for-none
project: free-llm
source: owner-report
severity: minor
depends_on: []
evidence:
  - "The owner, looking at the canvas LLM-profile list, asked whether a separate key and model is made
    for every reviewer. Measured: `/home/openhands/.openhands/profiles/` holds eight lane profiles
    (`bulk, code, fast, plan, plan-paid, reasoning, review, review-paid`) and **five** `roomkey-*`
    profiles - `roomkey-1e162f29`, `roomkey-56a1145e`, `roomkey-902c23b8`, `roomkey-964ba9db`,
    `roomkey-decbf9ea`."
  - "One per **task room**, none for a reviewer. The five named are exactly the five rooms that carry a
    binding; the seven reviewers of `964ba9db` have neither a profile nor a minted key."
  - "**All five point at the same model**: `litellm_proxy/review`, regardless of what the room was
    working on (jQuery CRLF, vicus checkout, foundation coverage, kontrl tariffs, pie-js). That is the
    globally-active agent profile's `llm_profile_ref` reaching every room, not a per-task choice - and
    the LLM-profile list separately marks `code` as the default, so the two disagree in plain sight."
  - "Each one stores its key as the 120-character `gAAA…` Fernet ciphertext, which is the expected
    at-rest shape."
  - "**Nothing deletes them.** `room_keys.py` on the host has no delete or revoke path, and `bridge.py`
    references only the `roomkey-` prefix (`ROOM_KEY_PROFILE = \"roomkey-\"`, line 4208). A profile is
    written when a room is dispatched and stays after the room is dead, errored or deleted."
acceptance: "the profile list contains a `roomkey-*` entry only for conversations that still exist -
  proven by dispatching a room, deleting it, and showing the profile gone, not by reading the writer."
generated_by: owner-report
proposed_on: 2026-09-22
status: done
closed_on: 2026-09-22
closed_by: rig/a-roomkey-profile-does-not-outlive-its-room.py, rig/a-task-chooses-its-own-agent-profile.py
outcome: "Parts 1 and 2 landed; part 3 stays with `rig-bridge-2026-09-22-a-reviewer-is-watched-by-nothing`.
  Two of this file's own claims were wrong and are corrected below. Proved live on devtools:
  `libs/@foundation` dispatched to room `acebee9f` which the canvas records as
  `launched_agent_profile.agent_profile_id 2197f683` (`frontend`) with `mcp_config` context7+websearch,
  while `free-llm` - which matches no rule - dispatched in the same minute to room `18f282df` on
  `607ced88` (`default`) with `mcp_config` serverkit. Two rooms, two profiles, one minute; before this
  both would have been the active profile. Room `18f282df` was then stopped and deleted through the
  panel's own button and `roomkey-18f282df` went with it while `roomkey-acebee9f` survived the same
  sweep; an orphan profile with no gateway key behind it (`roomkey-deadbeef`) was made by hand and taken
  by the timer pass 20 s later, which is the state nothing on this rig could see before."
---

# A roomkey profile is made for every room and deleted for none

Three separate things the owner's screenshot makes visible at once, and they are worth keeping apart.

## 1. The accumulation

One LLM profile per dispatched room, written at dispatch, never removed. Five today because five rooms
were dispatched today; the count only grows. It is cosmetic until the list is the thing a person uses to
choose a profile — which is exactly what the owner was doing when they noticed.

The virtual keys behind them are a separate question worth asking at the same time: `room_keys.py` mints
one per room with `max_budget` and `budget_duration` set, so an abandoned key expires on spend rather
than on time. Whether the gateway is also accumulating dead keys should be measured before assuming it
is not — `/key/list` needs the master key, which stays on the gateway.

## 2. Every room is on `review`, whatever it is doing

All five roomkey profiles resolve to `litellm_proxy/review`. This is not a bug in the profile writer -
it is the dispatch path faithfully copying the canvas's **currently active agent profile**, whose
`llm_profile_ref` is `review`. `dispatch_lane()` in `rig-autodispatch` was written around exactly this
fact (*"lanes are not chosen per task on this rig"*).

So a room fixing CRLF line endings, a room writing Laravel tests and a room in a TypeScript monorepo all
run on the review lane, and the lane the profile list calls "default" (`code`) is not the one they get.
`StartConversationRequest.agent_profile_id` already exists and is already passed - selecting a profile
per task rather than inheriting one global setting is a change in the dispatcher, not a missing feature.

## 3. Reviewers get neither

No `roomkey-*` profile, no minted key. A reviewer runs on whatever it inherits, which is why one of them
answered `Invalid model name passed in model=review … for your key` while the bridge's own key listed
`review` among 98 aliases. That half belongs with
`rig-bridge-2026-09-22-a-reviewer-is-watched-by-nothing`; it is noted here only because the same screen
shows both.

## What was measured while closing this, including two things above that are wrong

**"`room_keys.py` on the host has no delete or revoke path" is false.** `forget()` deletes a room's
profile, `revoke()` calls it, and `reap()` calls it per stale alias. The hole is narrower and is now
closed: `revoke()` returned *before* `forget()` whenever the gateway held no key under the room's alias
(`mine = [...]; if not mine: return []`), so a room whose key had already gone - reaped, expired on
budget, or never minted - kept its profile for good; `reap()` iterates keys and so cannot see a profile
with no key; and `kept()`, the one function that lists `roomkey-*` profiles, had **no caller anywhere**
in `devtools-stacks/`. `revoke()` now forgets on that path too, and `room_keys.sweep_profiles()` drives a
sweep off the profile list instead of the key list, refetching the live conversation list immediately
before each deletion and refusing both an unreadable answer and an empty one.

**"Five profiles for five dead rooms" is not what the list held.** All five `roomkey-*` profiles on
2026-09-22 belonged to conversations the canvas still had. The accumulation was a hole waiting, not a
mess already made - which is worth saying, because it means the five were evidence the writer works, not
that the deleter had failed.

**Selecting a profile per task is a change in the dispatcher - but it cannot change the lane.**
`canvas-lane-follow` rewrites `llm_profile_ref` on all four agent profiles to one `recommended_lane` on
every pass, from `model-guard`'s measurement of which lanes actually answer. Measured the same afternoon:
all four read `review` at 15:31 and all four read `code` at 15:58, when the guard lifted a pause. So the
lane is a property of the gateway's health, deliberately, and what an agent profile decides per task is
tools and MCP servers. See
`rig-panel-2026-09-22-a-per-task-lane-cannot-be-expressed-while-one-follower-owns-all-four-profiles`.
