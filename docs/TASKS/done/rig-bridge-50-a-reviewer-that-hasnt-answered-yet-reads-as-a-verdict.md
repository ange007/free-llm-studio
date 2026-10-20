---
id: rig-bridge-50-a-reviewer-that-hasnt-answered-yet-reads-as-a-verdict
project: free-llm
source: measurement
severity: major
evidence:
  - "Found live while verifying `rig-panel-49`'s review button, not sought out: two reviewers started
    against the real `pie-js-15-a-placed-object-is-a-dead-end` room (`0807d09c`, `62aa0a4b`) returned with
    **no verdict at all** after 11 s and 26 s respectively - far too fast for a real diff read, and both
    gates then shut with `merge_why: \"рев'ю просило правки\"` (\"review asked for changes\") even though
    nothing had asked for anything."
  - "The cause: `reviewer_verdict()` reads `execution_status == \"finished\"` as terminal and returns
    `VERDICT_NONE` when it finds that with no recorded verdict tool call - and `follow_reviewers()` accepts
    `VERDICT_NONE` as a real answer rather than distinguishing \"hasn't gotten there yet\" from \"finished
    without saying anything\". A reviewer conversation reports `finished` at multiple points before it has
    actually read the diff and called the verdict tool - the same event-timing shape this rig has hit
    before with other `execution_status`-as-proxy bugs."
  - "Not an outage: all four gateway lanes read `ok` at the time, and reviewers started minutes earlier and
    later on the same room and branch took ~2.5 minutes and returned a real tool-called verdict
    (`changes`, 3 findings) without incident. The two fast, empty ones are the anomaly, not the lane."
acceptance: "a reviewer conversation that reaches execution_status=finished without having called the
  verdict tool is distinguished from one that has genuinely finished reviewing and answered nothing -
  either by waiting/retrying rather than accepting VERDICT_NONE as terminal, or by a distinct signal that
  is not silently read as \"asked for changes\" - proven by reproducing a fast/empty reviewer run and
  confirming the gate is not shut with a misleading reason."
generated_by: measurement
---

# Two reviewers answered in seconds with nothing, and the gate believed them anyway

`follow_reviewers()`/`reviewer_verdict()` treat `execution_status == "finished"` as license to read whatever
verdict state exists (or doesn't) as final. Measured live: two reviewer conversations against a real room
reported `finished` after 11 and 26 seconds - not enough time to read a real diff - with no verdict tool ever
called, and the gate closed anyway with a specific, wrong reason ("review asked for changes") rather than
"no verdict yet" or an error. A genuine reviewer on the same room and branch, minutes apart, took ~2.5 minutes
and returned a real tool-called verdict without trouble - so this isn't a lane outage or a broken review
mechanism in general, it's a race between "the conversation reports finished" and "the conversation has
actually done the reviewing work `finished` is supposed to mean."

This was found by accident while verifying an unrelated panel fix (`rig-panel-49`), and its effect was
undone by hand at the time (the phantom round and misleading `merge_why` reset to the room's true prior
state) rather than left to pollute that room's real history. The underlying race is still live.

## What to check before fixing

Read `reviewer_verdict()` and `follow_reviewers()` in full and work out what actually produces a
fast-and-empty `finished` - is it a reviewer that gets dispatched with a broken/incomplete brief and gives up
immediately, a race where `execution_status` flips to `finished` between agent turns before the verdict tool
call is actually processed, or something else. The two known-bad cases (`0807d09c`, `62aa0a4b`) are the
reproduction to start from; compare their event logs against a known-good reviewer's (the one that returned
the real 3-finding verdict) to find exactly where they diverge.

## What "fixed" should mean

`VERDICT_NONE` from a `finished`-with-nothing-called reviewer should not be silently equivalent to a real
"asked for changes" verdict at the gate. At minimum, the two need distinguishable `merge_why` text so a
person reading the gate isn't told a reviewer objected when none did. Better: don't treat a fast, empty
`finished` as terminal at all - a genuine reviewer here takes on the order of minutes, so a `finished`
arriving in under (say) 30 seconds with no verdict call is itself a signal worth acting on differently
(retry, or surface as "reviewer didn't answer" rather than "reviewer said no").

## Closed 2026-09-13 — held off, and given its own words

### What actually produces a fast, empty `finished`

Confirmed from the live `docker logs oh-telegram` (still inside the container's rotation window, so
both incidents were directly readable rather than reconstructed): `0807d09c` was dispatched at 16:45:21
and retired at 16:45:32 (11s); `62aa0a4b` was dispatched at 16:49:22 and retired at 16:49:48 (26s).
Neither ever logged `рев'ю: вердикт інструментом` - the tool-call trace every other verdict in the same
log left behind (six other examples in the same window, e.g. `b25d2dd2` at 16:53:56 with `changes,
знахідок 3`, dispatched around 16:50:20 - roughly the ~2.5 minutes the task file cites). So this is not a
broken-brief reviewer that gives up (no error, no "стоїть не там" wrong-directory warning, no exception
anywhere near either incident) and not a lane outage (the same four-lane health read `ok` throughout, and
a real reviewer on the same room/branch worked minutes later). It is the theory the task file already
led with: `execution_status` reports `finished` before the reviewer conversation has done any of the
turns that would produce a verdict-tool call - a state-reporting race, not a content problem. Nothing in
either incident's log points at a specific Canvas-side mechanism beyond that (both dispatches came
through the same panel-request path, `take_reviews()`'s `.reviewer.json` branch, rather than the
Telegram `revsub:` path) - fixing the race itself is out of reach from this side of the wall; what is in
reach, and what the acceptance asks for, is not trusting a `finished` this young.

### What changed, in `bridge.py`

1. `start_reviewer()` now stamps `review_started = time.time()` on the reviewer's own goal row at
   dispatch, next to `review_of`/`branch`.
2. `reviewer_verdict()`, on `status == "finished"` with no verdict found (neither a tool call nor a
   `state` block), reads that stamp back. Under `REVIEW_MIN_SECONDS` (new, `env REVIEW_MIN_SECONDS`,
   default 30 - chosen against the measured floor of a real review, which has never taken under a
   minute in this log) it returns `(None, text)` - the same "still working" signal a genuinely-running
   reviewer produces - instead of a terminal `VERDICT_NONE`, so `collect_reviewer_verdicts()` simply
   asks again on the next pass rather than burning a round. Once the reviewer is both `finished` and
   past that age, `VERDICT_NONE` is returned exactly as before - genuinely terminal, not a retry loop.
   A row with no `review_started` (pre-patch reviewers, or a row `recall_goal` can't resolve) falls
   straight through to the old, immediately-terminal behaviour - nothing waits on a stamp that will
   never exist.
3. `collect_reviewer_verdicts()` now also writes the verdict word itself onto the task's row
   (`review_verdict`), not just the `review_ok` bool.
4. `merge_allowed()` gives a `VERDICT_NONE` round distinct `merge_why` text - `"рев'ю завершилось без
   вердикту (кіл: N) - це не заперечення, просто порожня відповідь"` ("review finished without a
   verdict - this is not an objection, just an empty answer") - instead of reusing `"рев'ю просило
   правки"` ("review asked for changes"). `VERDICT_CHANGES` keeps its original text unchanged.

### Verified

* **Static**: the patched file `ast.parse`s and `py_compile`s cleanly on the live host; re-running the
  patch script a second time reports every hunk `already there` and writes nothing (idempotent).
* **Live deploy, no disruption**: applied to `/opt/stacks/oh-telegram/bridge.py` on LXC 109, container
  restarted via `docker compose restart oh-telegram` while a real reviewer (`3da16640`, on the same
  `pie-js-15` room, already ~9 minutes in) was genuinely mid-review. The restart only recycles the
  bridge's own polling process - it does not touch the Canvas conversation - and `docker logs` after the
  restart shows polling resumed against `3da16640` with no tracebacks, just the pre-existing
  `datetime.utcnow()` deprecation warnings that predate this change.
* **Behavior, simulated safely**: with `bridge.oh_get`/`last_agent_text` monkeypatched in-process (no
  real Canvas calls) against a throwaway conversation id that was never a real room, `reviewer_verdict()`
  returned `None` for a `finished`-with-nothing row stamped 5s ago, `VERDICT_NONE` for the same row
  stamped 60s ago, and `VERDICT_NONE` for a row with no `review_started` at all (the legacy path).
  `merge_allowed()` on a synthetic parent row returned `"рев'ю завершилось без вердикту (кіл: 1) - це не
  заперечення, просто порожня відповідь"` for `review_verdict == VERDICT_NONE` and the original `"рев'ю
  просило правки (кіл: 1) і схвалення не давало"` for `VERDICT_CHANGES`, unchanged. The throwaway goal
  records were removed immediately after; no real room, reviewer, or task file was touched.

### Not done

The race itself - why Canvas's `execution_status` can report `finished` before the reviewer's own turns
have produced a verdict call - is not fixed, because it isn't reachable from `bridge.py`; this closes the
gate-side symptom the acceptance asked about (a silent, misleading verdict), not the upstream timing
question "what to check before fixing" also raised. `REVIEW_MIN_SECONDS` is a measured floor (every real
verdict in the sampled log took well over a minute), not a proof that no genuine review could ever answer
faster; if one ever does, it will read as "hasn't answered yet" for up to 30s before resolving, not lost.
