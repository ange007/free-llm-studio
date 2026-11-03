---
status: done
closed: 2026-11-03
id: rig-model-2026-09-27-observation-and-test-log-compressors-have-no-lane-to-run-on
project: free-llm-studio
source: measurement
severity: minor
evidence:
  - "docs/research/2026-09-27-small-models-in-rooms.md (same day, same brief): options 2 (context/
    observation compressor) and 3 (test runner/log digester) are the top-ranked pilots (score 8.0/8.0,
    saving 4/4, effort 2/2), both scoped to 'a hard structural cap in the common case, a cheap model
    only on escalation' - which needs a model to escalate to, and none of `plan`/`code`/`review`/
    `reasoning`/`fast`/`bulk`/`snippet` is that model: the agent lanes are gated on agentic quality and
    tool-call proof this job does not need, and `fast`/`bulk` are sized and capacity-booked for the
    room's own traffic, not a second stream of one-observation-at-a-time calls riding underneath it."
  - "measurements/subagent-lane-pilot-2026-09-24.md: the concrete failure this lane would sit in front
    of - a single `file_editor insert` echo ran to 22,376 characters, an untrimmed `vitest run` to
    20,523; an in-prompt instruction to trim (`| tail -40`) was ignored in 3 of 3 rooms that hit the
    router's ~20k-token cap. Both logs are close to the 20k-character size this proposal's benchmark
    uses."
  - "Catalogue candidates already measured on this exact shape of request (short completion, no agent
    loop), live model-catalog.json pulled from 104 2026-09-27: groq qwen/qwen3.8-27b (quality 69, p50
    ~100 ms, already snippet lane's fastest measured head at 0.3 s in
    measurements/snippet-lane-bench-2026-09-23.md); mistral codestral-2508 (unrated but 10/10 in that
    same bench at 0.9 s, already `snippet`'s head); openrouter-free liquid/lfm-2.5-2.6b:free (quality
    39, 2.6B, p50 975 ms); nim openai/gpt-oss-20b (quality 51, p50 ~2.0 s, nim's 57,600/day capacity as
    a deep reserve); ollama granite4:tiny-h (local, zero rate limit, p50 ~11.3 s - slow but free of every
    provider's daily/per-minute ceiling, the same role it already plays as every chat lane's floor)."
  - "Every recommended pilot in the research doc defaults to no model call in the common case (a
    deterministic wrapper handles the size cap for free); a lane is needed only for the escalation path,
    which the research doc explicitly did not build or benchmark - this proposal is that missing design,
    not a redo of the research."
acceptance: "Not applicable yet - the acceptance condition is for the follow-up task this proposal
  hands off to: run the benchmark method below (Benchmark section) against at least 10 real logs of
  ~20k characters drawn from this repo's own rooms, and report, per candidate model, the fraction of
  logs whose ground-truth failure line(s) survive compression and the median latency. Only a model
  clearing the stated threshold may be written into `providers.yaml`/`model-plan` as a live `helper`
  tier; this file is not that change."
generated_by: measurement
proposed_on: 2026-09-27
priority: P2
estimate_h: 6
triage: "Proposal only; no helper/compressor lane in modelplan/; 20k-token failure not re-measured (unverified) (2026-10-13)"
---

# A lane for small helper models (observation/log compression), proposed but not built

## Why this is its own tier, not a reuse of `fast`, `bulk` or `snippet`

- **`fast`/`bulk`** are sized against the *room's own* traffic (`chain_for`'s `need` is `peak usage x
  1.5 x primary_share`, booked per provider in `BOOKED` so a later tier sees the budget already
  spent). A helper call fires once per large observation, inside the *same* room's step, on top of
  whatever `fast`/`bulk` are already carrying for that room's titles/bulk work - sharing the lane
  would silently shrink the budget `chain_for` computed for the room-facing job it was sized for.
- **`snippet`** is hand-written outside `model-plan` on purpose (see
  `rig-model-2026-09-23-small-jobs-go-to-small-providers`, "What was built" #1): its gates are for a
  one-shot *code-writing* completion (`max_tokens: 2048`, no tool schema, refused above 6,000 prompt
  tokens). A helper call is the opposite shape - the input is what is large (up to a 20k+-character
  observation), the output is small (the trimmed observation or a one-line digest) - so `snippet`'s
  own request-size gate would refuse the exact job this lane exists for.
- **None of the four agentic tiers** (`code`, `review`, `reasoning`, `plan`) fit either: they gate on
  `rating_category: agentic` and (on `require_tool_calls` lanes) a measured tool-call rate this job
  never uses a tool for at all.

So: a sixth kind of `want`, alongside `quality`/`balance`/`speed`/`throughput` - call it `helper` - is
the smallest change that does not misuse an existing tier's budget or gate.

## The objective

Not `speed` (a `fast`-lane request is itself a full agent turn awaiting an answer; a helper call is a
side channel a step is *not* blocked on returning fast, but should not add real wall-clock either) and
not `throughput` (no volume comparable to `bulk`'s room-facing traffic is expected). Proposed weights,
by the same shape as `DEFAULT_WEIGHTS` in `model-plan` (provisional - the benchmark below, not this
list, should set the final numbers):

```
"helper": {"rating": 0.2, "speed": 0.7, "capacity": 0.7, "price": 0.3, "reliability": 0.5}
```

Rating carries little weight on purpose: "can this model follow a short, mechanical instruction and
not throw away the one line that matters" is not what the catalogue's `quality`/`agentic` scores
measure, which is exactly why the benchmark below is a task-specific one rather than a reuse of the
published index. Speed and capacity both matter more than for `fast`/`bulk`'s own weights, in inverse
proportion to how often this fires: a room with several large observations a minute needs a helper
call cheap enough, and available enough, that it is never itself the bottleneck.

`request_tokens` should be set from the actual observation-size distribution once the wrapper (option
2/3 in the research doc) is built and measured, not guessed here; `min_quality` should likely be low
or absent - see "why this is its own tier" above.

## Candidate models (from the live catalogue, 2026-09-27)

| model | provider | quality | context | measured latency | notes |
|---|---|---:|---:|---:|---|
| `qwen/qwen3.8-27b` | groq | 69 | 131,072 | ~100 ms | fastest measured on this exact request shape (snippet bench); groq's 8,000 TPM / 1,000 rpd ceiling is the binding constraint, not the model |
| `codestral-2508` | mistral | unrated (10/10 our bench) | 256,000 | ~900 ms | already proven on short code-shaped completions as `snippet`'s head |
| `liquid/lfm-2.5-2.6b:free` | openrouter-free | 39 | 65,536 | ~975 ms | smallest (2.6B) - cheapest per call if it clears the benchmark, weakest quality floor of the five |
| `openai/gpt-oss-20b` | nim | 51 | 131,072 | ~2.0 s | nim's 57,600/day capacity as the deep reserve once groq/mistral/openrouter-free allowances are spent |
| `granite4:tiny-h` | ollama (local) | unrated | 1,048,576 | ~11.3 s | zero rate limit, zero cost - the floor of last resort, exactly the role it already plays on every other chat lane |

None of the five needs tool-calling for this job (compress/summarize is plain text in, plain text
out), matching the brief's "tool-capable not required."

## Benchmark method

1. **Corpus:** at least 10 real logs, ~20,000 characters each, drawn from this repo's own measured
   failures rather than synthesized - `measurements/subagent-lane-pilot-2026-09-24.md` already names
   two candidates in hand (a 22,376-character `file_editor insert` echo, a 20,523-character untrimmed
   `vitest run`); more can be pulled the same way `rig-canvas-2026-09-24-the-implementer-fills-its-
   context-in-five-calls.md` did, from `.openhands-canvas/.../events/` on 109.
2. **Ground truth, once per log, by hand:** the exact line(s) that carry the failure signal - a `FAIL`/
   `Error`/`Exception`/assertion line, or (for a `file_editor` echo) the line the next step actually
   needed. Recorded as a literal substring to match against, not a paraphrase.
3. **Compression call, per candidate model, per log:** a fixed prompt ("trim this tool output to at
   most 2,000 characters, keeping any failure, error, or assertion line verbatim; do not summarise or
   reword a failure line") at the log's full length as input.
4. **Score, per (model, log) pair:**
   - *survived* - the ground-truth substring (or a whitespace-normalised match of it) appears in the
     compressed output, unchanged;
   - *latency* - wall-clock for the call;
   - *output size* - characters returned, to confirm a real reduction happened at all (a model that
     "compresses" by returning the log almost unchanged passes the survival check for the wrong
     reason).
5. **Acceptance threshold, proposed:** a model is fit to lead the `helper` tier only if it keeps the
   ground-truth line verbatim on **at least 90% of the corpus**, at a **median latency under 1
   second**, and an **output at most 20% of the input's size** on the logs that were not already under
   the target cap. A model clearing survival but not latency (`granite4:tiny-h`, most likely, at ~11
   s) is a fallback-of-last-resort position, not a candidate for the head - the same place it already
   holds on every other chat lane.

## Out of scope here

- Building the deterministic wrapper (the hard byte/line cap) itself - that is a hook/wrapper change
  in `oh-hooks-apply`/the profile generator, not a gateway lane, and is most of options 2/3's saving
  on its own with zero model calls.
- Wiring the escalation path (when the wrapper's own cap would cut the one line that matters) to call
  this lane - that is a canvas/bridge change, gated on the benchmark above actually being run.
- Tuning the exact `helper` weights - the numbers above are a defensible starting point, not a
  measured conclusion; the benchmark's own latency/survival numbers should set them.
- Running the benchmark - this file proposes the method and the candidate pool; it does not execute
  either, per the brief that generated it ("propose, do not build").

## Outcome (2026-11-03)

Closed as stale: the problem it names, that a compressor has no lane to run on, is gone. A `condense` lane exists in core (`litellm/lane_roles.py:121`, a default lane, no tool-call gate), and the condenser summary runs on it (34f42cd8, see `rig-canvas-2026-10-04-the-weakest-model-decides-what-the-room-remembers`).

- Left: the benchmark and any model-based trimming of a single oversized observation or test log (the proposal's own acceptance) were never run; the hard byte cap (`obs-cap`) does that job without a model. If model-based trimming is wanted, it would run on `condense`; file a task then, with the 10-log benchmark as evidence.
