---
status: open
project: free-llm-studio
area: gateway (modelplan ordering / chain_deadline / spend metadata)
filed: 2026-10-13
severity: major
source: independent review of the rejected chain-skip commit (0bd5d75e (archive «gateway - a link that cannot finish in the time left is not opened…»), reverted in 409a3ad1 (archive «revert - chain-skip (review rejected - the spend-log time is the whole…»))
priority: P1
estimate_h: 2.5
triage: "Head-bound half-budget rule (cb1463b8 (archive: «gateway: a head group may spend at most half the chain budget…»)) and per-link start in spend metadata (670c73f2 (archive: «gateway: record each link's own start in the spend log and read link…»)) are in with tests; TimeoutErrorRetries 0; chain-skip not built, live strong-death check not shown (2026-10-18)"
---

# A slow head and its timeout retry eat the whole chain

## Measured (2026-10-13, gateway)

- `strong` had 75 real deaths in 24 h. The journal line count says ~1186, about 15x too many, because each death is logged once per revisited link and retry.
- 39 of the 75 died with the head plus its own `TimeoutErrorRetries: 1` retry using the whole 240 s; no fallback was ever opened. That covers every death since 09:00.
- room-995bacdd re-sent one 30k-token request 26 times this way.

## Done already

`router_settings.retry_policy.TimeoutErrorRetries` is set to 0, live on 2026-10-13 12:40 (backup `config.yaml.bak-20261013-timeoutretry`) and in the repo. A timeout now moves the walk to the next link.

## Still open

1. **The planner puts a slow model at the head.** The `strong` role's `head_bound: long` is 2 × 120 = 240 s, which equals the whole chain budget (`ordering.py:46-57`, `lane_roles.py:54`). When no head passes, the quality order is kept (`ordering.py:670-675`). A model that is always slow is never marked `slow`.
   - Rule: the head group's worst cost (timeout × (1 + timeout retries)) must not exceed half of `budget_for(lane)`, unless the lane has its own budget (as `lead` does).
2. **Spend-log latency is the whole request, not the link.** `startTime` is set once per proxy request, so a fallback's latency includes every link before it. The same model measures p50 19 s as head and 155 s as fb3.
   - This biases the hang timeout too: kimi's `adapt.hang` is 601.
   - Fix: record each link's own time in `spend_logs_metadata`, as `rig_capped` is recorded; the attempt start is known in `chain_deadline._make_call`. Build the per-lane stats from it, keyed by link position.
3. **Chain-skip.** Only after (2) is fixed: skip a link whose own lane p50 is above the time left, with no p90 fallback. Log one `chain-skip:` line per (request, group).

## Acceptance

Measure on unique requests, not log lines:
- after (1): no `strong` death where the head alone spent the budget;
- after (2): fallback latency stats match each link's own time.

## Merged from rig-model-2026-10-13-a-link-that-cannot-finish-in-the-time-left-is-not-opened.md (2026-10-13)

Source closed to `docs/TASKS/rejected/rig-model-2026-10-13-a-link-that-cannot-finish-in-the-time-left-is-not-opened.md` (full text preserved there).

SUPERSEDED: chain-skip as written was rejected on review (the spend-log time is the whole request's, not the link's; the deaths are the head plus its own timeout retry) and reverted in 409a3ad1 (archive: «revert: chain-skip (review rejected: the spend-log time is the whole…»). Its chain-skip idea is item 3 of this task and is blocked on item 2 (per-link time recorded in `spend_logs_metadata`). Measured facts of the source: `chain_deadline` ended requests in 38 distinct minutes on `strong` in 6 h (review 7, reasoning 2, plan 1).

### Source text

> # A link that cannot finish in the time left is not opened
>
> ## Measured (2026-10-13, gateway)
>
> `chain_deadline` ended a request in 38 distinct minutes on `strong` over the last 6 h. Over the same 6 h the other lanes had: review 7, reasoning 2, plan 1.
>
> The `strong` chain is:
>
> | link | timeout | note |
> |---|---|---|
> | head | `hang` 60 s | |
> | fb1 | 120 s | no hang yet |
> | fb2 | — | a 20/day model that usually refuses at once |
> | fb3 | 240 s | a slow link: p90 ≈ 200 s, average 150–164 s |
>
> A head hang plus an fb1 hang spends 180 s. The fb3 link is then opened with about 60 s left, although it almost never answers in 60 s. The request dies on the deadline after spending another minute and a call. `hang-cut:` fired only 2 times in 24 h, so the hang timeout alone does not fix this lane.
>
> ## Wanted
>
> - In `chain_deadline` (or `lane_wait`, wherever the next link is chosen), do not open a link whose measured p50 latency in its lane is above the time left. Skip to the next link that can finish. If none can, end at once with the last real error. This is universal: it uses the per-lane latency stats the hang timeout already reads.
> - The planner may place slow-but-strong links earlier in a lane whose purpose is strength, so they get the full budget. Check whether `lane_roles` already says so.
>
> ## Acceptance
>
> - `chain_deadline` deaths on `strong` fall measurably over 24 h.
> - No rise in failures on the other lanes.
> - A unit test: a 60 s budget skips a link with p50 150 s.

## Audit 2026-10-26 (PARTLY)

Head-bound half-budget rule (cb1463b8) and per-link start in spend metadata (670c73f2) in with tests; 2026-10-26 5f11cae5 cut review/plan heads at 150 s first token with a 300 s chain budget. Remains: chain-skip and the live check that no strong death comes from the head alone spending the budget (24 h: Timeout 4912, chain_deadline 2196).
