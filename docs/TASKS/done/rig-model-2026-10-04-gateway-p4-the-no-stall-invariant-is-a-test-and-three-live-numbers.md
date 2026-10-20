---
id: rig-model-2026-10-04-gateway-p4-the-no-stall-invariant-is-a-test-and-three-live-numbers
project: free-llm
source: operator
severity: major
status: done
depends_on: []
evidence:
  - "No test stated what a lane owes a caller when every link is cooling or slow; chain_deadline.py has
    tests/test_chain_deadline_overrun.py for the clock only, quota_gate.py has tests/test_quota_gate.py."
  - "The spend log cannot supply request-level failure (rows are attempts; 8,431 of 8,508 failure rows have endTime = startTime).
    The litellm access log can. custom_llm_provider='nvidia_nim' also tags 189 rows that are not NIM (gemini 127,
    openrouter 40, mistral 20): group by split_part(model,'/',1) and model."
  - "Baselines (review, 2026-10-04): flood night 3,125 of 7,950 /chat/completions answered 429 (39.3%); after widen_lane
    (10:06) 22 of 968 (2.3%) - the '<5%' target was met before any piece shipped; nemotron-super 3,600 provider 429s out of
    5,676 attempts, the other NIM models 3 provider 429s in 24 h. router.py:6538 lines (11,095) are per fallback level, not
    per request."
  - "Review: docs/research/2026-10-04-gateway-no-stall-design-review.md section 2 (P4). Both seam errors of the design are
    invisible to a stand-in Router: tier 1b is the gate, not an extra."
acceptance: "(1) tier 1b (tests/test_gateway_no_stall_router.py, the REAL litellm 1.99.0 Router with a local HTTP stub behind the
  real openai handler, `rig/run-tests --tier 1b`, skipped where litellm is not installed, run in the 109 slot) states the
  invariant: with every link cooling or slow the request gets an answer inside the bound, or one clear 'out of quota until T'
  error - never the bare 'No deployments ... try again in 60 s' and never a hang past the chain budget; scenarios: all cooling
  (one counted wait), earliest return past the bound, a lead request never waits past 220 s, a stream / non-room / master key
  never waits, hang-up cancels, 20 waiters released one per tick, a link at its rpm, every link slow, a slow head and a fast
  later link; scenarios (e) started stream, (g) pacing, (h)/(i) lane_adapt are gone with the dropped designs; (2) tier 1 states
  the same decisions with a fake router and a fake clock (tests/test_lane_wait.py); (3) `llm-stats --stall [hours]` prints
  metric 1 (access-log 429s per hour with the lane_wait waited / gave-up counts; router.py:6538 only as 'per fallback level'),
  metric 2 (429 share per model prefix and model, > 20% flagged) and metric 3 (access-log 429 share of /chat/completions per
  hour), saying 'no lines' rather than 0%; (4) the baselines above are pasted here for the first week after rollout; (5) no
  test is run on the operator's workstation: slots 109/105 only, at most two agents."
generated_by: claude
proposed_on: 2026-10-04
built_on: 2026-10-04
---

# The no-stall invariant is a test, and three numbers watch it live

## What was built

- `tests/test_gateway_no_stall_router.py` (tier 1b, 12 tests) and `rig/run-tests --tier 1b` (+ `rig-test-env` accepts `1b`; the
  copy on 109 needs the new script before `rig-test-env 1b` works there - until then run the file with
  `uv run --with litellm==1.99.0 ...` in the slot, as done here). `pytest.importorskip("litellm.router")` because the repo's
  own `devtools-stacks/litellm` directory is a namespace package named litellm.
- `tests/test_lane_wait.py` (tier 1, 19 tests) with a fake router, a fake clock and a fake sleep.
- `llm-stats --stall [hours]` (read-only: journal + spend log). First live run (3 h, 2026-10-04 12:10): 1,837 completions, 30
  answered 429 (1.6%); per hour 09h 1.7%, 10h 0.0%, 11h 2.6%; one pool over 20% (gemini-3.8-flash 28.6% of 21 attempts).
- The baselines are in the frontmatter evidence above.

## Outcome

Built and tested on 109 (slot `gw-nostall`), NOT installed. Tier 1b 12 passed against litellm 1.99.0 (python 3.13, uv). The
live proof is a log line, not a number that must fall: after install, during the next all-cooling episode every caller 429 on a
room key is preceded by a `lane_wait: gave up ... out of quota until <ISO T>` line.
