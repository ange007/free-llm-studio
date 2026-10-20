# Two lane liveness probes disagree

## Why
Measured on 104, 2026-10-07, right after the slow-is-not-dead fix:
- `model-guard` probes a lane with a 75 s patience. A timeout on a head that the planner saw answering inside its evidence window now counts as "slow" (2fa9bc56 (archive: «fix: a guard probe that times out on a head seen answering is slow…»)).
- `model-repair` probes the same lanes with its own 20 s timeout and logs `code BAD 20.1s timed out` (also review and reasoning) for the same head, z-ai/glm-5.3, rated 77.5, p95 about 205 s, seen answering.
- So two tools give two verdicts on one lane. It is harmless today only because model-repair sits a lane out for 2 h after a failed repair and the planner treats a timeout as a busy minute. Before 2fa9bc56 (archive: «fix: a guard probe that times out on a head seen answering is slow…») the guard's version of the same mistake held every room for 8 hours.

## Acceptance
- **One probe function and one verdict rule** decide whether a lane answers: dead / slow / prose / ok, with the slow-is-not-dead evidence rule. It lives in one module (`tool_probe` or `gateway_store`). `model-guard`, `model-repair` and any other liveness checker call it and keep no timeout or classification of their own.
- **The patience is one number, from data.** It comes from the lane's head bound and the measured p95, not a constant per tool.
- **Tests:** the same fixture gives the same verdict from every caller, and a slow head with evidence is "slow" everywhere.

## Closed 2026-10-11

Fixed by 924151a1 (archive) ('one lane probe and one verdict for guard and repair') with 2fa9bc56 (archive: «fix: a guard probe that times out on a head seen answering is slow…») (a probe that times out on a head seen answering is slow, not dead); tests/test_one_lane_probe_one_verdict.py.
