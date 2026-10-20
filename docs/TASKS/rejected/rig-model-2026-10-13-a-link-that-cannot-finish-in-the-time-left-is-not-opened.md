---
status: superseded by rig-model-2026-10-13-a-slow-head-and-its-timeout-retry-eat-the-whole-chain.md (chain-skip rejected, reverted 409a3ad1 (archive «revert - chain-skip (review rejected - the spend-log time is the whole…»))
project: free-llm
area: gateway (chain_deadline / lane order)
filed: 2026-10-13
severity: major
---

# A link that cannot finish in the time left is not opened

## Measured (2026-10-13, gateway)

`chain_deadline` ended a request in 38 distinct minutes on `strong` over the last 6 h. Over the same 6 h the other lanes had: review 7, reasoning 2, plan 1.

The `strong` chain is:

| link | timeout | note |
|---|---|---|
| head | `hang` 60 s | |
| fb1 | 120 s | no hang yet |
| fb2 | — | a 20/day model that usually refuses at once |
| fb3 | 240 s | a slow link: p90 ≈ 200 s, average 150–164 s |

A head hang plus an fb1 hang spends 180 s. The fb3 link is then opened with about 60 s left, although it almost never answers in 60 s. The request dies on the deadline after spending another minute and a call. `hang-cut:` fired only 2 times in 24 h, so the hang timeout alone does not fix this lane.

## Wanted

- In `chain_deadline` (or `lane_wait`, wherever the next link is chosen), do not open a link whose measured p50 latency in its lane is above the time left. Skip to the next link that can finish. If none can, end at once with the last real error. This is universal: it uses the per-lane latency stats the hang timeout already reads.
- The planner may place slow-but-strong links earlier in a lane whose purpose is strength, so they get the full budget. Check whether `lane_roles` already says so.

## Acceptance

- `chain_deadline` deaths on `strong` fall measurably over 24 h.
- No rise in failures on the other lanes.
- A unit test: a 60 s budget skips a link with p50 150 s.

## Closed 2026-10-13 (triage): merged into rig-model-2026-10-13-a-slow-head-and-its-timeout-retry-eat-the-whole-chain

Every requirement and acceptance item was carried to the target under `## Merged from rig-model-2026-10-13-a-link-that-cannot-finish-in-the-time-left-is-not-opened.md (2026-10-13)`.
