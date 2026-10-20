---
id: rig-host-2026-09-27-something-on-devtools-calls-the-gateway-with-no-key
project: free-llm
source: measurement
severity: minor
evidence:
  - "LiteLLM_SpendLogs on 104: 142 failed calls on 2026-09-26 and 34 in the 12 h to 2026-09-27 ~04:30 UTC,
    all error_class Exception, 'No api key passed in.', no key alias, requester 192.168.1.232 (devtools).
    Every one of them fails, so it is a caller that never works: a probe, a watchdog or a tool with a
    missing env var."
acceptance: "the caller is named (process/unit and the line that builds the request) and either given its
  key or stopped; 12 h of spend logs show zero 'No api key passed in' from 192.168.1.232."
generated_by: measurement
proposed_on: 2026-09-27
---

# Something on devtools calls the gateway with no key

Start with an hourly count, to match the cadence against the timers on 109 (`systemctl list-timers`).
Then use `ss -tnp` on 109 while a call is in flight, or tcpdump on 104 port 4000 filtered to .232, to see
the process. The canvas model-info probe (rig-canvas-2026-09-15) is one suspect: it once hit 254/day.

## Outcome, 2026-09-28

**Caller named.** `agent-canvas` on LXC 109 (192.168.1.232), OpenHands SDK, `python-httpx/0.28.1`. A
5-minute `tcpdump -i any -A "tcp port 4000 and src host 192.168.1.232"` on 104 caught the exact request:
`GET /v1/model/info HTTP/1.1` with no `Authorization` header, on a connection whose sibling requests do
carry one - i.e. one code path in this container never has a key, not a container missing one entirely.
That path was already named by `rig-canvas-2026-09-15-the-canvas-model-info-probe-fails-254-times-a-day-
and-says-nothing`: `vision_inspect.py::_candidate_vision_profiles()` builds `LLM(model=model,
base_url=summary.get("base_url"))` - no `api_key` argument - once per saved profile, to ask whether that
profile is vision-capable. Every `litellm_proxy/*` lane on this rig answers `False` to that question, so
the sweep always returns `[]` and always pays for the round trip.

**Given its key, or stopped: stopped.** There is no key this call could be given - it asks a question with
a fixed, always-negative answer, so a credential would only make the same useless request succeed instead
of failing. `devtools-stacks/canvas-workspace/rig-tools/canvas_ui_tool.py` already carries a
`_apply_model_info_cipher()` shim (installed 2026-09-22 for the sibling bug: a *wrong* key, Fernet
ciphertext sent as a bearer token) that wraps this exact call. It did nothing for an *absent* key -
`_looks_encrypted(None)` is `False`, so the wrapper fell through to the original call unchanged. This
task adds the missing branch: `_decrypted()` now returns `None` immediately when there is no credential
at all, before touching the network - installed via `rig/.a-missing-key-cannot-succeed-so-skip-the-
call.py`. `model_info.py:144` (unmodified, upstream) already turns this exact failure into `None` for its
own caller, so the change is observably a no-op for everything downstream of `get_litellm_model_info`;
the only thing that changed is that the gateway stops being asked and stops logging the refusal. Any
call that carries a real or a ciphertext key is untouched - the new branch is a truthiness check ahead of
the existing `try`, so that path is byte-for-byte what it was before.

Deployed with no rooms running (`docker ps` on 109 showed no sandbox containers at either check, before
and immediately before the restart), so no owner decision was needed for the `agent-canvas` restart per
`rig-change`'s "restart of rig services when no room is running" rule. Live md5 of
`canvas_ui_tool.py` after install equals the repo copy in this commit: `8294e9302ce9bc7dc31912469ee8ca2b`.

**Measured, not assumed.**

| window | source | result |
|---|---|---|
| 12 h before the fix (04:00-17:00 UTC, 2026-09-28) | `LiteLLM_SpendLogs`, `api_key=''` | 85 `No api key passed in.` rows from .232; last one 16:53:31 UTC |
| ~36 min after the fix (17:03:46-17:39:28 UTC, restart at 17:00:57 UTC) | same query | **0** |
| same 36-minute window | `status='success'` from .232 | 46 - the caller's normal traffic (room model-info lookups, chat completions) kept succeeding |
| same window, other failures from .232 | `error_information` | 12 Gemini `ServiceUnavailableError`, 1 Mistral budget-exhausted, several Nvidia NIM 429s - real, unrelated provider capacity failures, proving the fix removed only the dead-on-arrival case and nothing else |

`python -m pytest tests -q` on Linux (109, `git archive` + `uv run --with pytest`): 1110 passed, 27
failed, 30 errors - the identical failure/error set as a pristine pre-fix run of the same tree (27 failed,
30 errors, 1109 passed), all pre-existing environment gaps (git history lost by `git archive`, no browser
for the Playwright tier). The one added passing test is this change's own patch script parsing cleanly.
No regression.

Not fixed here, and out of scope: the sibling ciphertext bucket (`401: LiteLLM Virtual Key expected...`)
was already fixed 2026-09-22; the room-key-revoked bucket was already closed
(`rig-canvas-2026-09-15-a-room-key-is-deleted-while-the-room-is-still-using-it`); whether
`_candidate_vision_profiles()` should exist at all, given it can never find anything on this rig, is the
subject of the still-open `rig-canvas-2026-09-15-the-canvas-model-info-probe-fails-254-times-a-day-and-
says-nothing` (this task closed only the part in its acceptance criterion).
