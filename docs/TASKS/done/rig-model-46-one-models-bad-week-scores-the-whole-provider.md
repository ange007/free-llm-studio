---
id: rig-model-46-one-models-bad-week-scores-the-whole-provider
project: free-llm
source: measurement
severity: major
evidence:
  - "`reliability.json` today reads `openrouter {calls: 10033, ok_rate: 0.407}` - and that number is five
    days stale as a description of anything. Day by day from the spend log: 09-05 100.0%, 09-06 93.3%,
    **09-07 40.8%**, **09-08 18.3%**, 09-09 97.9%, 09-10 92.0%, 09-11 100.0%, 09-12 97.1%, 09-13 100.0%.
    OpenRouter has been healthy for five consecutive days; the 7-day mean is almost entirely one two-day
    incident."
  - "The incident was **one model, across two providers** - not a provider fault at all.
    `nemotron-3-ultra-550b` failures in that window: openrouter 364 (09-07) + 3262 (09-08), nvidia_nim 49 +
    77 the same two days. A rate limit at one vendor cannot break the same model at another; both resell the
    same upstream. Failure counts by model over 7 days: nemotron-3-ultra 3203, gemma-4-26b 1352,
    ling-3.0-flash-fin 641 - three models carry 5196 of openrouter's 5913 failures."
  - "`model-plan` consumes it directly and per-provider: `reliability_of(provider)` (model-plan:289-296)
    returns `ok_rate` straight from the file, fed into the pool at line 609, and weighted **0.4 to 0.6**
    depending on tier profile (`quality` 0.4, `balance` 0.6, `speed` 0.5, `throughput` 0.6). So every
    deployment on a provider inherits the worst thing any other deployment on it did within the window."
  - "The rig's own machinery already reacted correctly to the incident - openrouter traffic fell from
    ~1000 calls/day (09-06..09-10) to 55-81/day from 09-11 on, i.e. the deployments were demoted. The
    reliability figure did not follow: the provider is still being scored on failures from deployments that
    are no longer being used."
  - "Measured cost of the confusion, on a human: reading `ok_rate 0.407` as a current condition produced a
    wrong recommendation (\"the biggest lever is openrouter's 40%\") within five minutes, retracted only
    after querying the spend log day by day. The same shape as `rig-overseer-29` (a bench stamp read as an
    outage) and `rig-model-36` (`guard.json` still listing a dead lane as usable)."
acceptance: "a provider whose deployments have served normally for several days is not scored on an
  incident that is over - demonstrated by the openrouter case specifically: with the fix in place, its score
  reflects the last several healthy days rather than the 09-07/09-08 window, and a deployment that has since
  been demoted stops dragging the score of deployments that were never involved."
generated_by: measurement
---

# One model's bad week is scored against every model its provider sells

`reliability_of()` is per-provider, over a flat 7-day window, with no decay and no attribution. Those three
properties combine badly: a single deployment failing hard for two days pins its provider's score for five
more, and every unrelated deployment on that provider is ranked as if it had failed too.

The openrouter case is the clean demonstration, because the counter-evidence is unusually strong. The
provider has run at 92-100% for five straight days. The model at the centre of the incident
(`nemotron-3-ultra-550b`) failed on **nvidia_nim at the same time**, so it was never an openrouter property
at all. And the rig had already stopped using the failing deployments - traffic dropped 14-fold on 09-11 and
stayed down. Everything about the situation says "resolved", and the number says 0.407.

## What to weigh when fixing it

Three directions, and the right answer is probably a combination rather than a choice:

* **Attribution.** The spend log already carries `model` alongside `custom_llm_provider`, so failure can be
  attributed per deployment as easily as per provider - the evidence table above was built that way. A
  per-deployment rate, with the provider's own rate kept only as a fallback for deployments with too little
  traffic to judge, removes the blast radius entirely.
* **Recency.** A flat 7-day mean gives a two-day-old outage the same weight as yesterday. Either a shorter
  window or a decay would have let openrouter recover on its own. Note the tension: too short a window and a
  provider with genuinely intermittent failures looks fine between episodes, which is the failure mode the
  7-day window was presumably chosen to avoid. Say which trade you took and why.
* **Already-acted-upon failures.** When a deployment has been denied or demoted, its historical failures are
  arguably spent - they already had their effect. Counting them again in the provider's score is double
  punishment. This one needs care: do not build something that lets a provider launder a bad record by
  having its worst deployment quietly dropped.

## What not to do

Do not simply shorten the window to make openrouter look better. The number was not wrong about the past -
it was wrong about *when*. A fix that only moves the boundary will produce the identical failure the first
time a two-day outage lands one day before the boundary instead of five.

## Related, same class

`rig-overseer-29` (a digest counting a stamp the bench cannot write, read as an outage two nights running)
and `rig-model-36` (`guard.json` listing a lane as usable after it had gone dead). All three are the same
defect wearing different clothes: **a stored aggregate presented as a current fact, with nothing in the
presentation saying how old it is or what it is an average of.** Whatever is done here, consider whether the
figure should carry its own window and freshness alongside it, so the next reader - human or overseer - cannot
make this mistake in the first place.

---

## Done — 2026-09-13

Installed on LXC 104 by `rig/.reliability-by-deployment-and-recency.py` onto `/usr/local/bin/model-plan`
and `/usr/local/bin/model-reliability`, and onto the repo mirror. Backups
`.bak-reliability-by-deployment-and-recency` beside each; both files kept mode 755.

Every figure in the evidence block above was re-run before anything was changed and all of it still held:
openrouter day by day 09-05 98.7 / 09-06 93.3 / **09-07 40.8** / **09-08 18.3** / 09-09 97.9 / 09-10 92.0 /
09-11 100 / 09-12 97.1 / 09-13 100, and `nemotron-3-ultra` failing 364 + 3262 at openrouter against 49 + 77
at nvidia_nim on the same two days.

### The trade taken, and why

The task offers three directions. Two were taken, one was deliberately refused, and a fourth — the one that
actually did the work — is not in the list.

**A day is one observation, not `calls` of them.** This is the decisive change and the data insisted on it.
A failing route *retries*, so failures manufacture their own weight: openrouter took 5,321 calls on 09-08 at
18% against 55–81 a day once it was healthy. Decaying the calls was measured and was **not enough** — at a
two-day half-life openrouter still reads 0.494, an outage. Weighting *days* reads 0.902. The same change
moves other providers the other way, which is the evidence that it is not a thumb on openrouter's scale:

| provider | flat 7d | per-day, half-life 2d | what the days say |
|---|---|---|---|
| openrouter | 0.395 | **0.902** | incident over, five clean days |
| nvidia_nim | 0.853 | 0.936 | recovered |
| openai | 0.930 | **0.833** | a bad 09-10 (45/159) that 09-07's 1,889 clean calls had hidden |
| ollama | 0.944 | **0.696** | broke on 09-11 and 09-12, on days too quiet to outvote 09-07 |

`ollama` is the answer to the task's own warning about intermittent failure. Its two broken days carried 8
and 11 calls against 253 clean ones on 09-07, so a call-weighted mean buried them. Per-day weighting makes
an intermittent provider **more** visible, not less — which is precisely why this fix does not need, and
does not use, a shorter window.

**Recency by decay, not by a shorter boundary.** The window says which evidence is admissible; the half-life
says how fast it stops being about *now*. A shorter window only relocates the cliff, and the identical
failure returns the first time an outage lands one day inside it. The window stays at 7 days; the half-life
is 2 days, so yesterday keeps 71% of its weight, five days back 18%, seven days back 8%. The window's own
edge is then harmless, because a day reaching it is already worth 8% — decay is what makes a boundary safe.

**Attribution per deployment, with the provider as the prior rather than the verdict.** A deployment's own
record decides where it has one; the provider's record is what an unknown route inherits. Rather than
switching at a threshold, the deployment's rate is *shrunk* toward its provider's by how little is known
about the route itself (`RELIABILITY_PRIOR_WEIGHT`), so nothing jumps as a route crosses a line.

**Discounting failures already acted upon was refused, and that is the interesting part.** The double
punishment the task worried about existed *only because the figure was pooled*. Once each deployment is
scored on its own record, a denied route's failures count against that route and against nothing else —
attribution once, not punishment twice. So nothing is subtracted from the provider's prior: openrouter's
prior still contains every one of nemotron's 3,203 failures, merely faded by five days. **There is nothing
to launder because nothing was removed**, which satisfies the constraint by construction rather than by a
counter-mechanism that would itself need guarding.

Two corrections fell out of reading the log instead of trusting its columns:

* Only rows carrying a `model_id` are counted. The spend log holds two shapes — router rows, which name a
  real deployment and can fail, and alias-level rows with no `model_id`, which are all-or-nothing: an alias
  that never reached a deployment (`reasoning-fb1`, 812 of 812 failed) or a bare model name
  (`codestral-2508`, 1294 of 1294 succeeded). Mixing them biased **every** provider upward; groq reads 0.989
  that way and 0.864 on deployment rows alone.
* The provider is the routed prefix, not `custom_llm_provider`. That column is wrong on failures: 423 rows
  naming the `nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b` deployment are filed under `openrouter`, every
  one of them a failure. Those rows were part of what made openrouter's number look worse than its own
  routes deserved.

### The figure now carries its window and its freshness

Three places, because the task is right that this is the durable part.

`reliability.json` puts the day-by-day next to the mean, so the query whose absence caused the misreading
is already in the file:

```json
"openrouter": {
 "calls": 9777,
 "ok_rate": 0.395,
 "ok_rate_means": "a flat 7-day mean over every logged row: a description of the window, not of now. Read by_day before quoting it.",
 "by_day": "09-06 2% 09-07 26% 09-08 13% 09-09 94% 09-10 93% 09-11 100% 09-12 97% 09-13 100%",
 "as_of": "2026-09-13"
}
```

`model-plan --check` now prints a legend and a *rate* rather than a rank. The old `reliab NN%` was the
pool-normalised value — a position inside that tier's spread, not a rate at all, with no units:

```
Reliability: per deployment where the route has its own record (`d`), else its provider (`p`);
             7-day window, half-life 2 days, spend log read to 2026-09-13
```

And the days are weighted at **read** time, not write time. A number decayed when it is written freezes
silently if the collector stops; weighted on reading, a stale file has every day older, every weight
smaller, and the figure falls under `RELIABILITY_MIN_EVIDENCE` and goes quiet instead of lying. Freshness
needs no separate staleness rule — it is the same arithmetic.

### Acceptance, clause by clause

**"a provider whose deployments have served normally for several days is not scored on an incident that is
over — demonstrated by the openrouter case specifically"** — `reliability_record()` read straight out of the
installed `model-plan`:

| provider | route | reliab | evidence | basis | |
|---|---|---|---|---|---|
| openrouter-free | `poolside/laguna-s-2.1:free` | **0.895** | 0.51 | deployment | healthy throughout |
| openrouter-free | `inclusionai/ling-3.0-flash-vl:free` | **0.918** | 0.78 | deployment | healthy, still running |
| openrouter-free | `inclusionai/ling-3.0-flash-fin:free` | 0.863 | 2.46 | deployment | the third-worst offender |
| openrouter-free | `nvidia/nemotron-3-ultra-550b-a55b:free` | **0.584** | 0.30 | provider | the incident itself, since denied |
| openrouter-free | `google/gemma-4-26b-a4b-it:free` | 0.534 | 0.32 | provider | the second offender, since denied |
| openrouter-free | `minimax/minimax-m3:free` | 0.859 | 0.07 | provider | no record of its own — the prior |
| nim | `nvidia/nemotron-3-ultra-550b-a55b` | 0.953 | 2.59 | deployment | the same model at the other provider |
| nim | `minimaxai/minimax-m3` | **0.439** | 0.55 | deployment | a broken route on a healthy provider |
| mistral | `codestral-2508` | 0.992 | 3.20 | deployment | healthy |
| ollama | `qwen3:4b` | 0.711 | 0.91 | deployment | the intermittent one |

Against the old behaviour, where every one of those openrouter rows read **0.407**.

**"a deployment that has since been demoted stops dragging the score of deployments that were never
involved"** — the two demoted offenders sit at 0.584 and 0.534 while their untouched siblings read 0.895 and
0.918. They are below the provider's own prior, so the fix does not reward them either. The blast radius
also closes in the other direction, which the task did not ask for: `nim/minimaxai/minimax-m3` reads 0.439
on its own record where before it inherited nvidia_nim's 0.853 and hid behind it.

**Before / after in `model-plan --check`**, same flap state (`sq-o2` against `sq-p1`):

```
before  reasoning: primary  poolside/laguna-s-2.1:free  openrouter-free  score 0.33 | ... reliab    0% free
after   reasoning: primary  poolside/laguna-s-2.1:free  openrouter-free  score 0.54 | ... reliab  90%d free

before  review:    primary  z-ai/glm-5.3-flash          nim              score 0.77 | ... reliab   78% free
after   review:    primary  z-ai/glm-5.3-flash          nim              score 0.82 | ... reliab  98%d free
```

### Does this change which model leads a lane? No — and here is the proof

**No primary changes on any of the seven lanes.** What moves is three fallback positions, in both flap
states identically:

```
reasoning  + fallback 5  deepseek-ai/deepseek-v4-pro-0813 (nim)      — a link the chain did not have
bulk         fallback 2  inclusionai/ling-3.0-flash-vl:free (openrouter)  up from 3, past codestral-latest (llm7)
fast         fallback 2  inclusionai/ling-3.0-flash-vl:free (openrouter)  up from 3, past muse-glimmer-30b (nim)
```

That is the routing change, and it is the intended one: an openrouter route with a 92% record of its own
stops being ranked on a two-day incident in a model it is not.

Establishing that took care, because **`model-plan --check` already flaps run to run**, swapping which of
`reasoning` and `code` is led by `opencode-go` and which by `openrouter-free`. Six consecutive runs of each
binary:

```
original  o1 B  o2 A  o3 A  o4 B  o5 B  o6 A
patched   p1 A  p2 A  p3 B  p4 A  p5 B  p6 A        (A = reasoning:openrouter-free, B = the swap)
```

Both binaries flap, in the same two states, so it is pre-existing and untouched by this change — tier order
follows live `usage.json`, which moves while the planner runs. There is already an open proposed task for
gateway automation flapping. The comparisons above are therefore drawn between runs **in the same state**;
chains within a state are byte-identical apart from the three lines quoted.

**`llm-verify` — 13 of 13 green:**

```
plan 43.7s  plan-paid 13.1s  reasoning 15.4s  review 10.6s  bulk 15.4s  mistral 7.2s  devstral 10.0s
agent 1.5s  fast 0.4s  code 1.0s  gemini 8.1s  vision 6.5s  smart-reserve 71.2s
```

Honest note: the first two runs had `plan FAIL … HTTP Error 429`. It is spent allowance, not a new failure
class — `/etc/litellm/config.yaml` was last written at **16:01**, over an hour before this task began, and
nothing here writes it; the spend log shows the `plan` lane already carrying 11 failures against 166
successes earlier the same day, before any of this was installed. A minute's pause and the lane answered.

### Found on the way, not fixed here

* **`model-reliability`'s first query has never run.** Its human-readable "provider reliability over N days"
  section carries a `#` comment *inside* the SQL string, and the backticks in it are command substitution to
  the shell: `line 20: startTime: command not found`, then `ERROR: syntax error at or near "#"`. Confirmed
  pre-existing by running the unpatched binary. This is already filed as
  `overseer-opus-2026-09-13-model-reliability-has-a-hash-comment-inside-its-sql` and was left alone to keep
  this diff isolated. The machine-readable output the planner depends on is a separate query and was
  unaffected.
* **The repo mirror's `model-reliability` was one change behind the gateway** — byte-identical to the live
  box's `.bak-utc`, i.e. missing the naive-UTC window fix, which `SETUP-NEW-RIG.md` would have installed on
  a new rig. This patch was applied to the mirror in place rather than by copying the live file, so the
  committed diff stays isolated; the UTC drift is still owed and is worth its own line.
* **`custom_llm_provider` is unreliable on failure rows.** 423 of them name one provider's deployment and
  are filed under another. Nothing else that reads the spend log per provider has been checked for this.
