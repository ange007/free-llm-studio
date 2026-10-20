---
id: overseer-opus-2026-09-13-two-error-rooms-two-different-causes-and-a-retryable-one-nobody-retried
project: free-llm
source: overseer-opus-pass
severity: minor
supersedes:
  - rig-overseer-2026-09-11-fix-room-creation-crash-that-emits-ukrainian-placeholder-and
evidence:
  - "Both rooms are still in `error` three days later. `/api/dash/rooms` on 109, 2026-09-13: `7049a360` and `6e168af2`, `\"status\": \"error\"`, `created` 2026-09-10T21:47 and 21:48."
  - "The status is the canvas's own, not the panel's interpretation: `GET http://127.0.0.1:8000/api/conversations/7049a360-...` returns `\"execution_status\":\"error\"`."
  - "**The two rooms failed for entirely different reasons.** `7049a360`, last error event (`event-00131`, 2026-09-10T23:06:19): `{\"code\":\"LLMServiceUnavailableError\",\"detail\":\"litellm.InternalServerError: InternalServerError: Litellm_proxyException - Connection error.\",\"classification\":{\"kind\":\"transient\",\"retryable\":true,\"user_action\":\"retry\"}}`. `6e168af2`, last error event (`event-00017`, 2026-09-10T21:48:27): `{\"code\":\"LLMBadRequestError\",\"detail\":\"litellm.BadRequestError: Litellm_proxyException - /chat/completions: Invalid model name passed in model=code. Call `/v1/models` to view available models for your key.\",\"classification\":{\"kind\":\"config\",\"retryable\":false,\"user_action\":\"settings\"}}`."
  - "Neither is a room-creation crash. `7049a360` ran for **4738 s with 133 events** before erroring; `6e168af2` for 6 s with 18 events. The earlier draft's premise - a deterministic failure 'during room initialisation before any model call' - does not hold for the first room at all."
  - "The Ukrainian string is not a crash artefact, it is the `task` field. Both records carry `\"task\": \"Розмову відкрито заздалегідь - задачі поки нема...\"` together with a real `topic_url` (`https://t.me/c/4363991898/10762` and `.../10765`) - i.e. a Telegram topic opened ahead of any task, which is a supported flow, not an error message."
  - "`refusals: 0` does not mean 'no model call was made'. Both records have `\"keyed\": \"\"` and `\"key_alias\": \"\"`, so there is no per-room gateway key to attribute calls to; `calls` and `refusals` are 0 for the same reason, and `prompt_tokens: 0` with `\"tokens_from\": \"canvas\"`. The rooms that *do* have a key show real numbers (`767b2f21`: `calls 23, refusals 12`)."
  - "The transient one carries a retry instruction nobody acted on: alongside the error event, `event-00132` records `{\"key\":\"goal\",\"value\":{\"active\":false,\"status\":\"interrupted\",\"iteration\":0,\"max_iterations\":200,...}}`. The canvas classified it `retryable: true, user_action: retry`, set the goal to `interrupted`, and it has sat there since 2026-09-10T23:06."
acceptance: "A room whose last event is a `ConversationErrorEvent` with `classification.retryable == true` is either resumed automatically, or surfaced as a distinct state from a non-retryable one - i.e. `/api/dash/rooms` (or the digest that reads it) reports the two rooms differently instead of both as bare `error`. Verified by reading the two existing records, 7049a360 (retryable) and 6e168af2 (config), and showing they are distinguished."
generated_by: overseer-opus-pass
proposed_on: 2026-09-13
---

# The two `error` rooms are real, the existing draft's explanation is not, and one of them asked to be retried

This supersedes `rig-overseer-2026-09-11-fix-room-creation-crash-that-emits-ukrainian-placeholder-and`.
That draft is **half right**: two rooms really are stuck in `error`, and they still are, three days on.
Its diagnosis is wrong on all three of its inferences, and its acceptance criterion would have sent
someone to fix room initialisation, which is not broken.

| the draft said | what the events actually say |
|---|---|
| "emits Ukrainian placeholder" | the string is the `task` field of a topic opened in advance; both rooms also carry a real `topic_url`. It is intended UI text. |
| "zero refusals ... before any model call" | `refusals: 0` because `key_alias` is empty - there is no per-room key to attribute calls to. `7049a360` ran **133 events over 79 minutes**. |
| "the same Ukrainian string ... a deterministic failure during room initialisation" | two rooms, two unrelated causes, 79 minutes apart in runtime: one transient gateway connection error, one config error. |

## What the last event of each room actually is

`7049a360`, after 79 minutes of work:

    "code": "LLMServiceUnavailableError",
    "detail": "litellm.InternalServerError: ... Litellm_proxyException - Connection error.",
    "classification": {"kind":"transient","retryable":true,"user_action":"retry"}

`6e168af2`, after 6 seconds:

    "code": "LLMBadRequestError",
    "detail": "... Invalid model name passed in model=code. Call `/v1/models` to view available
               models for your key.",
    "classification": {"kind":"config","retryable":false,"user_action":"settings"}

## The finding that is actually worth acting on

The canvas already does the hard part. It classifies its own failures, and it wrote
`retryable: true, user_action: retry` on one of these rooms. Then the goal went `interrupted`, the room
went `error`, and nothing on the rig read that classification. Both rooms have now been sitting in the
same undifferentiated `error` bucket for three days - one of them because a gateway connection blipped,
the other because a model group was momentarily missing from the config.

Those two need different responses, and the system has the information to tell them apart.

## A note on the second room's cause

`Invalid model name passed in model=code` at 2026-09-10T21:48 is the gateway briefly not having a `code`
model group. That is adjacent to `rig-model-21` (gateway automation flapping) and to the restart pattern
still visible today - eight `litellm` restarts between 02:21 and 06:10 on 2026-09-13. Not investigated
further here, and deliberately not folded into this task's acceptance.

---

> A draft, not a task. Written by an Opus overseer pass on 2026-09-13 by reading the canvas's own event
> files on LXC 109, not from a digest. The JSON quoted above is verbatim from
> `.openhands/agent-canvas/conversations/<cid>/events/`.
