---
id: rig-model-2026-10-01-the-planner-heads-room-lanes-with-weak-or-unrated-models
project: free-llm
source: measurement
severity: important
evidence:
  - "Operator, 2026-10-01, /etc/litellm/quality-index.json on LXC 104, agentic / coding: qwen3.8-27b 82.1 / 56.0;
    kimi-k3 82.1 / 72.9; glm-5.3 75.0 / 56.4; gemini-3.5-flash 72.2 / 48.5; kimi-k2.7-code 69.3 / 46.0;
    gpt-oss-120b 43.9 / 30.4; gpt-oss-20b 40.2 / 22.5. nemotron-3-super-120b-a12b, nemotron-3-ultra-550b-a55b,
    deepseek-v4-pro and deepseek-v4-flash are missing by exact key."
  - "Operator, /tmp/v3.txt (a `model-plan --verify` run): `strong` is headed by openrouter nemotron-3-super:free
    (unrated); the run says 'glm-5.3 had reached the head with less evidence (penalty 8 against 1)'.
    gpt-oss-20b heads reasoning/code and served 23 of 55 bad rooms in 14 days; nemotron-3-super served 19, with
    misreport 7 and test-red 9."
  - "Same run: `rejected qwen/qwen3.8-27b:free openrouter-free HTTP 429` while the OpenRouter :free daily band had
    41 of 1000 left. One transient 429 removed the best free model from every lane until the next re-plan."
  - "The 'proven but unrated' bypass (model-plan `eligible()`, the `proven` branch; `admit`; `min_quality`;
    `clears_strict_floor()` returning True for an unrated row; `chain_for()` putting rows with a tool verdict
    first; `one_head_per_provider()` choosing the head by `lead_penalty` alone) lets a heavily used unrated model
    beat a highly rated one on evidence. More use means more evidence: it feeds itself."
  - "kimi-k3 is denied after the 2026-09-29 proxy hang, recheck due 2026-10-02 (not changed here)."
  - "Reproduced 2026-10-01 on 104 against a copy of the live policy and catalogue (`model-plan --apply --verify`,
    every path redirected under /tmp/dry): plan = openrouter/free, code = nemotron-3-super (nim), review =
    nemotron-3-super:free, reasoning = nemotron-3-super (nim), strong = nemotron-3-super:free, with glm-5.3
    (agentic 75.0) second or third in each, and qwen/qwen3.8-27b:free `rejected ... HTTP 429` in strong."
  - "Operator correction: names are never matched across a size or a variant (super is not ultra is not nano;
    flash is not flash-lite is not pro; 20b is not 120b). Only noise is stripped. An id with no such match is
    unrated, and logged as such."
acceptance: "(1) on plan, code, review, reasoning and strong a model with an index score at or above the lane floor
  ranks before an unrated one, and an unrated model leads only when no rated candidate passes the probe; (2)
  `near_index_key` strips only provider directory, :free, precision and a flagship size tail, never crosses a
  variant word or a size, leaves a moving alias alone, and logs an ambiguous match instead of choosing one; (3) a
  429 / rate limit / quota in the probe marks the candidate busy and keeps it, with a different-provider link
  right behind it, while 404/410, no tools, a too-small context and money (401/402) still reject; (4) evidence
  (`lead_penalty`) orders only models within 5 points of the best rating and never lifts one across a 10+ point
  gap; (5) a dry run against a copy of the live policy and catalogue on 104 with a scratch output path reports the
  before and after head of every room lane, and the live config is untouched; (6) tests for items 1-4 pass on 109."
generated_by: operator brief to the planner-quality agent
proposed_on: 2026-10-01
---

# The planner heads room lanes with weak or unrated models

## Why

A room lane is only as good as its head. On the live data the heads of `code`, `review`, `reasoning` and `strong`
are models with no agentic rating or a rating twenty to forty points under the best that is available, because
the planner trusts what it has watched over what the index says. Watching is evidence; it is not the same as
being good, and it grows with use. Separately, a probe that hits a rate limit rejects a model for a minute's
busyness, which on a free band near its daily end removes the strongest free model from the whole fleet.

## What changes (`devtools-stacks/litellm/model-plan`)

- **Rating class.** Every candidate of a room lane (`AGENT_LANES`) is in class 0 (index score for the lane's
  category at or above its floor), 1 (rated, under the floor) or 2 (no index score; our own measurement is
  evidence, not a rating). The class is the first key of the candidate order, of the probe shortlist, and of the
  final chain order.
- **Head.** `head_order()` takes the best class present, keeps the rows within `TIE_WINDOW` (5) points of the best
  rating in it, and only then orders by `lead_penalty`, busy mark and latency tail. `one_head_per_provider()` uses
  the same set, so provider diversity cannot buy a head the rating would not.
- **Busy, not broken.** `probe_failure_kind()`: 429, rate limit, quota (also a 429 inside a 400, as Google sends
  it) is busy; 401/402/billing, 404/410, no tools and a too-small context are incapable; anything else (5xx,
  empty answer) is rejected as before. A busy candidate is kept with `_busy`, and `busy_fallback()` puts a
  not-busy link of another provider right behind a busy head.
- **Index matching.** `near_index_key()` / `backfill_ratings()` rate a row the catalogue left with no score at
  all, by stripping only noise; ambiguous matches are printed and left unrated.

## Out of scope

`rating_match.py` and `model-catalog` (the catalogue's own matcher is already strict and is not changed);
`model-outcomes` (another agent); kimi-k3's denial; the non-room lanes `fast`, `bulk`, `review-static`,
`arbiter`, `last-chance` (unchanged except that a busy probe no longer rejects).

## Outcome (2026-10-01)

Built and tested on the worktree branch `worktree-agent-a72a5b8cf920b6f7e`. **Not installed on any host and not
pushed**: `/usr/local/bin/model-plan` on 104 is still `8b286104...` (equal to origin/main), the live config was not
written. The change is `devtools-stacks/litellm/model-plan` plus the idempotent installer
`rig/.the-planner-heads-room-lanes-with-weak-or-unrated-models.py`.

The ranking rule. On plan, code, review, reasoning and strong a candidate's class comes first: index score for the
lane's category at or above the lane floor, then rated under it, then unrated (our own measurement is evidence, not
a rating). The head is chosen only among the best class present and within 5 points of the best rating in it; inside
that window `lead_penalty` (tool verdict, size, allowance), not-busy and the real latency tail decide, so evidence
can never lift a model across a gap. A probe answering 429 / rate limit / quota marks the model busy and keeps it,
with another provider's not-busy link right behind.

Acceptance:

1. **No head without a rating.** `quality_class`, `head_order`, `quality_order`, class keys in `chain_for` (probe
   shortlist, tool-verdict-first rule, final penalty sort) and in `one_head_per_provider`. Dry run: no room lane is
   headed by an unrated or under-floor model.
2. **Index matching.** `near_index_key` / `backfill_ratings`: provider directory, `:free`, precision tag and a
   flagship (3+ digit) size tail are stripped, nothing else. super != ultra, flash != flash-lite, pro != flash,
   20b != 120b, a moving alias (`-latest`, `~`) is left alone, two keys that disagree are logged
   (`fits more than one index key ... left unrated, not guessed`). `rating_match.py` and the catalogue are
   unchanged. On 104's data this rates no further row (the catalogue already matched the strict names; an early
   version took `gemini-pro-latest` for the 2023 Gemini Pro, which is why moving aliases are refused) and logs one
   row, nemotron-3.5-lightning, as ambiguous.
3. **429 is not a defect.** `probe_failure_kind` + `_busy` + `busy_fallback`. Dry run: `qwen/qwen3.8-27b:free` and
   `nemotron-3-ultra-550b-a55b:free` are `busy now, kept` instead of `rejected`; `qwen3.8-27b:free` heads `strong`
   with `glm-5.3` (nim) behind it. 404/410, no tools, a too-small context, 401/402 and 5xx still reject.
4. **Evidence is a tie-breaker.** `TIE_WINDOW = 5.0` in `head_order` and `banded`; tests for the 4-point and the
   12-point cases.
5. **Dry run on live data** (104, `/tmp/dry`, CONFIG/probe store/lock/notify/reload redirected, `--apply --verify`,
   the live `config.yaml` md5 `271f1b29...` and `model-plan` untouched). Head and first three links, before -> after:
   - plan: openrouter/free | glm-5.3 | space-bunny-alpha -> glm-5.3 | space-bunny-alpha | ministral-14b-latest
   - code: nemotron-3-super (nim) | nemotron-3-super:free | glm-5.3 -> glm-5.3 | nemotron-3-super:free | nemotron-3-super (nim)
   - review: nemotron-3-super:free | glm-5.3 | space-bunny-alpha -> glm-5.3 | nemotron-3-super:free | nemotron-3-super (nim)
   - reasoning: nemotron-3-super (nim) | nemotron-3-super:free | glm-5.3 -> glm-5.3 | nemotron-3-super:free | nemotron-3-super (nim)
   - strong: nemotron-3-super:free | glm-5.3 | space-bunny-alpha -> qwen3.8-27b:free | glm-5.3 | nemotron-3-ultra-550b-a55b:free
6. **Tests.** `tests/test_model_plan_quality_first.py` (16 tests, items 1-4; 13 of them fail against the pre-fix
   model-plan). Whole tier 1 on 109 (`rig-test-env 1 --slot planner-quality --load`): PASS, the 48 model-plan tests
   (this file and `test_model_plan_selection.py`) pass.

Known consequences, not hidden:

- Four room lanes (plan, code, review, reasoning) are now headed by `glm-5.3` on nim. It is the only candidate that
  clears the floor and the tie window there; `qwen3.8-27b` is not a candidate on code/review/reasoning/plan (the
  `auto: refuses our requests` deny on openrouter-free, groq's request-size cap, cloudflare excluded or capped).
  `glm-5.3` has p50 108.7 s on one probe/call in the latency record. The old penalty (8, `unproven`) is kept as
  the tie-breaker only. Provider diversity can no longer buy a head the rating would not (`... left alone`).
  Because nim now books four room heads, the fallbacks of `fast` and `bulk` shift (gemma-4-31b-it:free drops to
  "to the fallbacks" on tokens/min).
- Not exercised live: the installer on the real file (only a copy under /tmp), `--apply --write`, and a real 429
  with the live proxy in the loop. `kimi-k3` appears as `strong` fallback 3 in the dry run, before and after: its
  denial (recheck 2026-10-02) is not in `providers.yaml` and was not touched.

Operator steps: `md5sum /usr/local/bin/model-plan` (expect `8b286104...`), `python3 rig/.the-planner-heads-room-lanes-with-weak-or-unrated-models.py`
on 104, `model-plan --verify`, read the lane heads, `model-plan --apply --write`; then copy the live file back into
`devtools-stacks/litellm/model-plan` and compare md5. A gateway change also has to reach `free-llm-core`.
