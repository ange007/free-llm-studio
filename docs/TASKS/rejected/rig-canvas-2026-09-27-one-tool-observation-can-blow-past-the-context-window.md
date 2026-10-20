---
id: rig-canvas-2026-09-27-one-tool-observation-can-blow-past-the-context-window
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "Measured 2026-09-27 from `0b043ca4`'s (pie-js-19, merged) own live `base_state.json`
    (`/root/.openhands-canvas/agent-canvas/conversations/0b043ca40e2e486d98014e7ce3dd7f69/base_state.json`),
    reading `stats.usage_to_metrics.default.token_usages` - the real per-call prompt-token count, not
    the dashboard's cumulative sum. Its condenser is confirmed at target (`max_tokens: 70000, max_size:
    320`, matching all four current agent profiles) and its model's `context_window` is `262144`. The
    per-call trajectory is a clean saw-tooth for all but two calls: climbing from ~30k to ~55-58k over
    15-20 calls, condensing back to ~30k, repeating, for the full 471 recorded calls - except call #175
    (`253058` tokens) and call #205 (**`284249` tokens**, 8.4% *past* the model's own 262 144-token
    context window), each immediately followed by the next call back at a normal ~30-36k."
  - "This is not the condenser failing to trigger - it fires on schedule around every 15-20 calls
    through the entire rest of the same room's run, both before and after these two calls. It is one
    call's prompt (a specific tool observation being added to context) landing large enough, by itself,
    to exceed the condenser's own 70 000-token trigger by roughly 4x and the model's hard context
    window by itself, in a single step, before the condenser gets a chance to act on the accumulated
    history at all."
  - "The room's own tool-call classification for this same run shows the kind of thing that could
    produce a single oversized observation: repeated `npm install` (12 times) and `df -h /workspace`
    (10 times) in this project's tree, following a preview-build failure recorded on a sibling pie-js
    room's card as `write ... no space left on device` - a failing install or test run can emit a very
    large stdout/stderr blob in one observation."
  - "The room survived both spikes (the provider evidently accepted the oversized request, or silently
    truncated it) and went on to merge. Nothing in the condenser or the agent's tool layer bounds the
    size of a single observation before it is added to context - the 70 000-token check only runs
    between turns, not on the size of what one turn is about to add."
acceptance: "re-running the same per-call token-usage read (`stats.usage_to_metrics.default.token_usages`
  from a room's live `base_state.json`, or the equivalent from a finished room's persisted state) on a
  fresh room whose tool calls include a large stdout/stderr blob (a failing test suite, or a build log)
  shows the single-call prompt size capped below the model's context window - either because the
  oversized observation was truncated before being added to context, or because a condensation is
  forced immediately when one call's own added content would cross a stated fraction of the context
  window, rather than only being checked between turns."
generated_by: measurement
proposed_on: 2026-09-27
---

# One tool observation can blow past the context window

## What it is

The condenser (correctly configured, per `docs/research/2026-09-27-why-rooms-do-not-finish.md` section
2) checks prompt size *between* turns and condenses when it crosses 70 000 tokens. It cannot protect
against a single observation - one command's output, one file view - that by itself is large enough to
push that one call's prompt past the model's entire context window before the between-turn check ever
runs again. Measured directly on `0b043ca4`: two calls (of 471) landed at 253 058 and 284 249 tokens
against a 262 144-token context window and a 70 000-token condenser trigger - 4x the trigger, and in one
case past the window itself - each isolated to a single call and gone the next. This room happened to
survive both times and went on to merge; nothing here guarantees survival on a model with a smaller
window, a stricter provider, or worse luck.

## What it should become

A single tool observation is bounded before it is added to a room's context - either truncated at some
byte/token ceiling with a note that it was cut (the condenser's own LLM config already carries a
`max_message_chars: 30000` field for its *own* calls; the main agent's tool observations have no
equivalent bound measured here), or the condenser is triggered immediately when one incoming
observation's own size would cross a stated fraction of the context window, rather than only checking
total prompt size between turns.

## How to check it is done

Dispatch or find a room whose tool calls plausibly produce a large single blob (a failing test suite
with a long stack trace, a verbose build log, or a directory listing over a large tree), read its
`stats.usage_to_metrics.default.token_usages` from its own `base_state.json` the same way this was
measured, and confirm no single call's `prompt_tokens` crosses the model's `context_window` - the two
spikes measured here (253 058 and 284 249 against 262 144) should not recur.

## Boundaries

This is not the condenser-drift problem `rig-canvas-40` already fixed (still verified holding, per the
findings file) - the condenser's *between-turn* trigger works correctly throughout this same room's
run. This is specifically about the gap between turns: what happens to one observation's own size
before the next between-turn check runs at all.

## Status 2026-09-30 - a single observation is already bounded by the SDK; the spikes were not one observation

No new cap added to `obs-cap.py`. Evidence that one observation cannot by itself exceed the window:
`obs-cap.py`'s docstring records the SDK's native truncation at the deployed tag (openhands-tools 1.49.3:
terminal `MAX_CMD_OUTPUT_SIZE=30000`, file_editor `MAX_RESPONSE_LEN_CHAR=16000`), and
`docs/research/2026-09-29-room-context-budget.md` measured the largest observations in three rooms clustering at
exactly 30,000 characters (~7,500 tokens), i.e. that cap firing. An observation is therefore at most ~7.5k
tokens, so the 253k and 284k-token calls measured on `0b043ca4` (and the 569,603-token call on `479478ed`) cannot
have come from one observation; their cause is accumulation before/around a condensation, not this task's
premise. What the cap gets wrong is which part it keeps (head, not the failure lines) - that is what
`obs-cap.py` fixes, still pilot-gated. This task stays proposed: its acceptance needs a live per-call read on a
fresh room, and the premise should be re-filed as "a call's prompt exceeds the window around a condensation".
The whole-file half of the problem (a 35-40k-token `view`) is closed by the outline guard in the sibling task.

## Closed 2026-10-13 (triage): obsolete

Reason: SDK caps one observation at 30k chars; obs_trim.py/obs-cap-guard.py trim to 4000 by default; spikes came from accumulation around condensation

Replaced by / see: sixteen-million + mask-old-observations carry the cause
