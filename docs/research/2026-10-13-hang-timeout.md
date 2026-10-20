# Hang timeout: a link's timeout follows its own latency (2026-10-13)

Task: `docs/TASKS/rig-model-2026-10-13-a-fast-link-that-hangs-holds-the-chain-for-its-whole-timeout.md`.

## Data (gateway spend log, successful calls, last 72 h, deployments with at least 20 calls)

The share is the part of the SUCCESSFUL answers a rule would have cut, with p90 and p99 taken over the same 72 h.

| deployment (litellm model)         |    n | p50 s | p90 s | p99 s | max s | 2xp90 f30 | 3xp90 f45 | 3xp90 f60 | 1.5xp99 f60 |
|------------------------------------|-----:|------:|------:|------:|------:|----------:|----------:|----------:|------------:|
| nemotron-3-super-120b (nim)        | 3180 |   2.2 |   6.3 |  22.4 |   137 |     0.85% |     0.57% |     0.50% |       0.50% |
| glm-5.3 (nim)                      | 1259 |  19.7 | 201.4 | 668.1 |  1416 |     3.18% |     1.19% |     1.19% |       0.24% |
| nemotron-3-ultra-550b (nim)        |  938 |   5.2 |  23.2 |  64.4 |   138 |     2.45% |     0.96% |     0.96% |       0.32% |
| glm-5.3-flash (nim)                |  659 |   3.6 |  25.6 | 110.6 |   347 |     4.86% |     2.12% |     2.12% |       0.46% |
| gemini-3.1-flash-lite              |  635 |   1.7 |   7.4 |  26.1 |    59 |     0.79% |     0.16% |     0.00% |       0.00% |
| nemotron-3-ultra:free (openrouter) |  608 |   5.1 |  20.7 | 111.1 |   142 |     3.62% |     1.97% |     1.97% |       0.00% |
| gemini-3.5-flash-lite              |  550 |   1.3 |   2.9 |   9.0 |    27 |     0.00% |     0.00% |     0.00% |       0.00% |
| kimi-k3 (nim)                      |  545 | 105.8 | 201.5 | 260.0 |  1065 |     0.55% |     0.37% |     0.37% |       0.55% |
| nemotron-3-super:free (openrouter) |  366 |   7.0 |  11.5 |  37.8 |    94 |     1.37% |     0.82% |     0.55% |       0.27% |
| ling-3.1-flash (openrouter)        |  241 |   7.5 |  68.5 | 168.7 |   233 |     2.90% |     0.41% |     0.41% |       0.00% |
| deepseek-v4.1-flash (nim)          |  152 | 109.3 | 197.2 | 224.4 |   252 |     0.00% |     0.00% |     0.00% |       0.00% |
| laguna-xs-2.1 (nim)                |   91 |  19.1 |  83.0 | 179.7 |   213 |     2.20% |     0.00% |     0.00% |       0.00% |

Deployments with under 70 calls cut 0-3% under `2xp90 f30` and at most 0% to 0.0% under `3xp90`. Other variants: `2xp90 f60` cut up
to 3.3% (glm-5.3-flash 3.34%); `3xp90 f45` and `3xp90 f60` differ by under 0.3 point everywhere; `1.5xp99 f45` equals `f60` within 0.07 point.

Latency against output tokens (all deployments, 72 h):

| output tokens | n    | p50 s | p90 s | p99 s  | over 30 s | over 60 s |
|---------------|-----:|------:|------:|-------:|----------:|----------:|
| under 200     | 7479 |   2.6 |  26.8 |  195.9 |      9.5% |      6.7% |
| 200 - 1k      | 1956 |   7.9 | 134.8 |  517.4 |     20.8% |     16.5% |
| 1k - 3k       |  324 |  28.1 | 115.6 |  222.4 |     48.1% |     22.2% |
| 3k - 8k       |  116 |  86.5 | 184.2 |  230.6 |     92.2% |     74.1% |
| 8k and more   |   18 | 173.3 | 618.1 | 1011.9 |      100% |      100% |

Two facts. Output size explains little of the tail: answers under 200 tokens also reach 196 s at p99, so the tail is a link
stalling, not long generation. And a legitimate long answer (3k+ tokens) takes over a minute at p50, so it belongs to the
deployment's own p90, not to a fixed floor.

Timeouts per deployment. The spend log holds 530 Timeout rows in 72 h and every one is `rig_capped` (the chain budget cut it, not the
deployment's own timeout), so the log cannot say which link hung. The journal names only the model GROUP. Counting its error
lines per group over 72 h (several lines per failed request: a ranking, not a count): reasoning-fb2 1548, reasoning-fb4 508,
strong-fb1 496, reasoning-fb1 299, condense-fb7 271, strong-fb3 168. `strong-fb1` is `glm-5.3-flash` with `timeout: 120`: 72 h p90
25.6 s, 3.3% of its successes take over 60 s, and the task measured 76 timeouts in 6 h at 120 s each.

glm-5.3-flash success histogram (72 h, 659 calls): under 5 s 414, 5-10 s 90, 10-20 s 73, 20-30 s 25, 30-45 s 18, 45-60 s 17,
60-90 s 11, 90-120 s 4, 120-180 s 5, over 240 s 2. It is bimodal: it answers in seconds or it stalls.

## Chosen rule

`hang = max(HANG_FLOOR, HANG_K x p90)`. A row's timeout is capped at `hang` and may sit under its configured `base`.

* **Statistic: p90, not p99.** The p99 of a 30-minute window is its maximum, and the 72 h p99 of a heavy-tailed link is itself a stall
  (glm-5.3-flash p99 110 s, so 1.5 x p99 = 166 s: no better than today's 120 s for exactly the link in the task). p90 is stable on a
  few dozen calls and the stall sits above it.
* **p90 = the larger of the window's and the 24 h value.** The window follows load; the 24 h value stops a quiet half hour
  (p90 7.8 s) from setting a timeout that the link's ordinary tail then breaks.
* **K = 3.** `2 x p90` cuts up to 4.9% of successes, `3 x p90` at most 2.1%, the median deployment about 0.4%. The way up already
  uses `2 x p90`, so `3 x p90` is above it: a slowing link lifts its own timeout first.
* **FLOOR = 60 s.** 45 and 60 differ by under 0.3 point of cut answers, and 60 covers one long answer from a link that is usually fast
  (3k+ token answers take over a minute at p50). A deployment whose long answers run longer has a p90 that says so.
* **Few samples: today's behaviour.** The hang timeout needs `HANG_MIN_SAMPLES = 50` successes in the last 24 h IN THAT LANE (`LANE_SQL`).
  Five window samples are not enough to take a row UNDER its configured base. Without it `next_timeout` is unchanged.

* **Keyed per (lane, deployment), not per deployment (independent review, checked on live data).** One litellm model serves several
  lanes and is fast in one and slow in another. Over 72 h `nemotron-3-ultra-550b` in `lead` had p90 57 s and 11% of its answers over
  60 s, while its fast `strong` calls held its deployment-wide hang at 60: `lead-fb5` would have dropped from 300 s to 60 s; and
  `nemotron-3-super` as the `reasoning` head would have lost about 5% of its answers. So `adapt_cfg` takes p90 and the 24 h count from
  the spend log's `model_group` with `-fbN` stripped (`strong`, `strong-fb1` ... are lane `strong`), and a row uses its own lane's
  statistic (`stats[model]["lanes"][lane]`, `LANE_SQL`). Fewer than 50 samples in that lane: no hang timeout.
* **`lead` is excluded by a property, not a name.** `lane_hang` returns none when the lane's per-call ceiling (`ceiling_for`) is over the
  chain budget: `lead` has its own 900 s single-shot budget, its ceiling is the tier's 300 s, and a hang there is cheap.

Resulting hang cost for `glm-5.3-flash` (24 h p90 about 25 s): `max(60, 3 x 25.6) = 77 s` instead of 120 s; 60 s when its p90 is under 20 s.

## What it buys, and what it does not

The motivating link (`strong-fb1`, `glm-5.3-flash`): its median hang, uncensored (taking the calls the 120 s timeout cut at their
true length), is about 98 s. Cut at 60 s it saves about 22 s per hang, not the 43 s that 120 - 77 suggested. It does NOT address a chain
that dies after one 240 s attempt (a trickling stream on a head that keeps sending bytes inside every read timeout): that is a
different mechanism and this change leaves it as it is.

## Interactions

* **Chain budget (240 s).** The hang timeout only ever LOWERS a row (`low = min(base, hang)`; above `base` it changes nothing for
  the way up). A cut head leaves at least `240 - hang` for the rest, never less than today. `chain_deadline` still caps each call at
  the remaining budget; its contract and `live_timeout` are untouched.
* **GROWTH after a timeout.** Timeouts still multiply by 1.25, but the result is capped at `hang`: a hang is not slowness. A link that
  really slows raises its window p90 and so `hang` (3 x p90). Only a link with no successes at all stays at `hang`; it is flagged slow
  after two timeouts and moves later in the lane (never removed).
* **Decay.** Five clean successes step back by /1.25 as before, but only down to `min(base, hang)`.
* **`slow` flag, and the missing feedback loop.** Unchanged, and NOT fed by the cut. The first draft said a link cut at `hang`
  reaches TIMEOUTS_TO_DEMOTE sooner. It does not: the spend log holds one row per request, every Timeout row in it is `rig_capped`
  (the chain budget cut it; the query leaves those out), and a link cut at `hang` whose fallback then answers leaves no row at all.
  So neither GROWTH after a timeout nor timeout-based demotion ever sees a hang cut. The row's timeout moves only through the lane's
  p90 (which raises `hang` itself), and a link that only hangs stays at the cap until its p90 says otherwise.
* **Evidence instead: the `hang-cut:` journal line.** When an attempt times out under a row timeout that is below the row's
  `adapt.base` (and was not shortened by the chain's own remaining time), `chain_deadline` (and `stream_deadline` for a stream)
  writes `hang-cut: group=<model_group> model=<deployment> timeout=<s> base=<s>` to the gateway journal. `grep hang-cut:` counts the
  cuts per link; the 24 h check below reads it.
* **State.** `model_info.adapt.hang` records the lane's value, refreshed (or dropped) on every adapt pass in memory - only a real
  change makes `--adapt` write the file, so refreshing it forces no write - and `restore` keeps a row at it after the planner
  regenerates lane rows. No new file, no provider or model names.

## Risk to verify live

About 0.4% of successes (up to 2% on a heavy-tailed link) are cut and go to the next link. 24 h after install, count
`hang-cut:` lines per group and model in the journal against that deployment's successes in the same lane, and look at room turns
over 120 s. The spend log cannot show a cut whose fallback answered.
