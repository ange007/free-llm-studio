---
id: free-llm-core-2026-11-09-one-cut-request-reads-as-six-failures
project: free-llm-core
source: measurement
severity: moderate
estimate_h: 3
depends_on: []
files: litellm/chain_deadline.py, tests/chain-deadline-one-cut-line.py
check: python3 tests/chain-deadline-one-cut-line.py
evidence:
  - "litellm/chain_deadline.py `_stopped` builds the note `chain_deadline: <s> s of this request's 240 s spent after <n> attempt(s), 0 s left - not opening <link>` and `_make_call` raises an error carrying it for EVERY later attempt of the cut request; LiteLLM's router logs each of those errors (`Error occurred while trying to do fallbacks - chain_deadline: ...` and `Error doing the fallback: chain_deadline: ...`), once per fallback group it still walks, at every depth of its recursion."
  - "Journal of the reference gateway (`journalctl -u litellm`), the 6 h to 2026-11-09 19:00 UTC: 2781 lines containing `chain_deadline` against 39 requests the deadline really cut (39 `_say` lines `chain_deadline: ... (Timeout)`, one per request)."
  - "One cut request, 2026-11-09 17:51:42 UTC, lane `code`: `not opening code-fb6`, `not opening code-fb3`, `not opening code-fb4` (3 times), `not opening code-fb5` (2 times) plus the matching `Error doing the fallback` lines - eleven lines for one request."
  - "Counters that count journal lines containing `chain_deadline` (the operator's `gateway_errors` and `rig_status` read `journal.count(\"chain_deadline\")`) therefore report links, not requests: 2781 where 39 requests failed."
acceptance: "tests/chain-deadline-one-cut-line.py fails before the change and passes after it: a request the deadline cuts with five links left writes exactly one journal line containing `chain_deadline`, and the client still gets the last real error's class and status; tests/held-out-walk.py and tests/held-lane-last-resort.py stay green."
generated_by: agent
proposed_on: 2026-11-09
---

# A request chain_deadline cuts writes one journal line, not one per remaining link

One request the chain deadline cuts reads in the journal as six to eleven failures (evidence 2, 3): the cut's note is in the message of
every error raised for the links after the cut, and LiteLLM's router logs each of those errors. Anything that counts `chain_deadline` lines
counts links, not requests (evidence 4), so a status check reads 70 times more failures than there were.

## What changes

1. `tests/chain-deadline-one-cut-line.py` (new; plain assertions, no pytest, no litellm, the stub-router style of `tests/held-out-walk.py`):
   a stub router whose fallback walk prints every error it sees, as LiteLLM's `async_function_with_fallbacks` does; a request whose deadline
   is spent with five links left. Count the printed lines that contain `chain_deadline`: today more than one, after the change one.
2. `litellm/chain_deadline.py`, `_stopped` / `_clone` / `_make_call`: once a request is cut (`state["said"]` is set), the error raised for each
   later link carries the last real error's class, status and message WITHOUT the `chain_deadline:` note (keep `_rig_chain_stop` on it, so
   nothing cools down and lane_wait still sees the stop). The one `_say` line per request stays and says how many links were left unopened.
3. Keep the spend-log stamps (`rig_chain`, `rig_failed_links`, `rig_client_gone`) as they are.

## How to verify

`python3 tests/chain-deadline-one-cut-line.py` on a test host (never on the operator's machine): one line per cut request.
`tests/held-out-walk.py` and `tests/held-lane-last-resort.py` stay green.

## Out of scope

The deadline's figures (240 s, 20 s), lane_wait, quota_gate, the router's log level. The rig's counters live in the rig repository; once
the core writes one line per cut request they count requests without a change.
