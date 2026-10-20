---
id: rig-model-2026-09-15-a-tool-call-failure-is-never-recorded-only-forgotten
project: free-llm
source: measurement
severity: minor
evidence:
  - "Measured live on the gateway, `/etc/litellm/bench-big.json`, 2026-09-15: 190 rows, `tools_ok: true`
    on 74, `tools_ok: false` on **0**, `tools_ok: null` (unmeasured) on 116. A model that failed the
    tool-call gate is indistinguishable from a model nobody has ever asked."
  - "`model-widen`'s own docstring: it skips 'denied models, wrong-modality routes and anything already
    measured' when picking what to probe next - 'already measured' is read from the same `tools_ok`
    field. A model that failed once and was never written back as `false` looks, to the very tool that
    decides what to try next, exactly like a model nobody has tried yet - and so it is eligible to be
    picked again."
  - "The owner's own question this same day, about a different but related gap: 'якщо маршрут закінчився
    то чому ми не намагаємось знайти інші моделі' surfaced the sibling problem - here the risk runs the
    other way: without a stored failure, the nightly widen can spend its cheap-check budget re-trying a
    model that already failed the same gate, instead of reaching one still genuinely unmeasured."
  - "CORRECTION, measured 2026-09-15 while fixing this. The counts above are exact, but 'nothing ever
    writes false' is not what is broken. On the same 190 rows `tools_ok_direct` is `false` on **10**, so
    the negative verdict is computed and stored - in a field nothing on the eligibility path reads.
    `merge_record` (`devtools-stacks/litellm/model-context-bench:255-271`) writes `false` correctly, and a
    stub gate that answers prose three times and once more when forced lands as `tools_ok: false`
    end-to-end through `tool_probe.verdict` -> `merge_record` -> `tool_probe.update_store` (proved against
    a copy of the live store: false count 0 -> 1), while a stub that answers 429 four times is still
    correctly filed as no verdict at all."
  - "What is actually broken is the reader. `tools_ok` is the *gateway* verdict, and
    `model-context-bench.measure_tools` (`model-context-bench:301-311`) can only write it for a route that
    is a deployment in `config.yaml`; anything else gets `ok=None` and the note `unrouted: ...`. Of the 95
    candidates `model-widen --dry-run` queued on 2026-09-15, **5** are deployments. For the other 90 no
    outcome, positive or negative, can ever reach the only field `measured_names()`
    (`model-widen:49-51`, pre-change) reads - so they stayed 'never tried' however often they were tried:
    45 of the 95 already carried a bench row, and the three `cerebras` routes last probed 2026-09-10
    (`unrouted: no gateway address for cerebras`) stood 2nd, 5th and 6th in that night's queue."
  - "A second defect found in the same file: `model-widen`'s pass detection read
    `if \"ok\" in verdict and \"no call\" not in verdict` against a line `model-context-bench` has printed
    as `tool call: True  3/3  via proxy:<alias>` since 2026-09-13. The substring is present in neither
    outcome, so `passed` was always empty and the expensive 30k stage never ran for anything."
acceptance: "a model that fails the tool-call gate has that recorded as `tools_ok: false` (not left
  `null`), with enough detail (the failure note already computed at gate time) that a person or a future
  pass can tell 'tried and failed' from 'never tried' at a glance; `model-widen` treats `false` the same
  way it already treats a denied model - skipped, not re-spent - unless a bounded number of days have
  passed, so a model whose failure looks transient (a provider outage, not a real incapability) still gets
  a second look eventually rather than being permanently written off from one bad night."
generated_by: measurement
proposed_on: 2026-09-15
closed_on: 2026-09-15
closed_by: rig/.record-the-failed-gate.py
---

# Nothing distinguishes "failed once" from "never asked"

`bench-big.json` stores a tri-state (`true`/`false`/`null`) for `tools_ok`, and only two of the three
values are ever actually written: 74 models say `true`, zero say `false`, 116 say `null`. Whatever gate
produces `false` today - the same gate `agent_unfit`'s own evidence and `rig-model-91`'s own measurement
both name, the one that decides a model can lead a tier - is either never reached in a way that writes the
negative result, or writes it somewhere `model-widen`'s own read of "already measured" does not look.

The cost is not dramatic on its own - a wasted cheap probe here and there - but it compounds with the
exact gap the owner was already asking about this same day: when a chain runs dry and the fleet needs to
find something new, the pool of "candidates nobody has tried" is quietly smaller than it looks, because
some of what is counted as untried has actually already failed.

## Where the negative was going

The second horn of the original question turned out to be the right one, and the answer is sharper than
"somewhere the reader does not look".

There are three verdict fields on a record and they are not interchangeable: `tools_ok_guard` is the
gateway on a lane alias at the size a room actually sends, `tools_ok` is the gateway at a few hundred
tokens, `tools_ok_direct` is the provider's own endpoint with nothing in between. `model-plan` keeps them
apart on purpose - `model-plan:583-613` exists because two different kinds of `tools_ok` once lived under
one name. `model-widen` read exactly one of the three, and it read the one that is *structurally
unobtainable* for 90 of its own 95 candidates, because those routes are in no deployment and the gateway
answers `400 Invalid model name` for a string it does not route.

So the loop was: pick a model with no gateway verdict → probe it → obtain no gateway verdict, because
there is no gateway address → record nothing that changes eligibility → pick the same model tomorrow.
The ten `false`s sitting in `tools_ok_direct`, and the "виклику немає, лише текст" notes beside them, were
invisible to it the whole time.

## What was changed

`rig/.record-the-failed-gate.py` installs two things on LXC 104.

**`model-widen` now reads all three verdicts** (`known_verdict`, strongest path first) and builds a
`skip_map` with four reasons, only the first of which is permanent:

| reason | behaviour |
|---|---|
| measured and it *can* call tools | skipped; the cheap gate would add nothing |
| measured and it *cannot* | skipped for `RETRY_AFTER_DAYS`, then eligible again |
| the vendor declares no tool support | skipped, re-derived from the store every run |
| the last run could not ask at all | skipped for `RETRY_AFTER_DAYS` — not a verdict, but not free either |

**`RETRY_AFTER_DAYS = 21`**, chosen from this rig's own numbers rather than a feeling about providers: the
nightly run takes ten models from a queue 95 deep, so a full sweep is about ten nights, and twenty-one
days is two full sweeps — long enough that something written off never displaces a model nobody has tried,
short enough that a provider that fixed its tool support inside three weeks is asked again. It does not
have to absorb the ordinary bad night on its own either: `merge_record` already refuses to write `false`
for a transient note (429, timeout, 5xx), so anything reaching this clock survived that filter once.

**The gate's own outcome is now written down.** `model-context-bench` writes the verdict it *obtained*;
nothing wrote the outcome of a run that obtained nothing, which is exactly the run that kept repeating.
`model-widen.record_gate()` stamps `tools_widen_verdict` (`ok`/`failed`/`unaskable`), `tools_widen_note`,
`tools_widen_path` and `tools_widen_when` under the store lock. These never stand in for a verdict — no
reader of `tools_ok` can see them — they only date the attempt so the clock has something to run on.

**The pass detection now reads the store, not the printed line**, which also revives the 30k stage.

## Proof

Against a copy of the live store, with stubbed attempts and no request spent
(`rig/.record-the-failed-gate-fixture.py`):

```
copy of the live store: 190 rows, tools_ok=false on 0
a real negative  tool_probe.verdict -> ok=False  note='0/3: виклику немає, лише текст; ...'
                 merge_record       -> tools_ok=False
a bad night      tool_probe.verdict -> ok=False  note='0/3: HTTP 429 rate limit exceeded; ...'
                 merge_record       -> tools_ok=None   (the previous verdict was kept)
after: 192 rows, tools_ok=false on 1 (was 0)
PASS: a real negative lands as tools_ok=false; a 429 is still recorded as no verdict.
live store untouched: /etc/litellm/bench-big.json   (md5 unchanged either side)
```

Live, bounded to two routes (`model-widen --count 2`, 2026-09-15 21:36). Neither could be asked —
`opencode-go:grok-4.6` is in no deployment, `opencode-go:gpt-5.6-luna`'s gateway address answered 429 —
and both are now recorded as such and skipped by the next run instead of being picked again:

```
opencode-go|grok-4.6      tools_widen_verdict = unaskable   next run: could not be asked 0/21 days ago
opencode-go|gpt-5.6-luna  tools_widen_verdict = unaskable   next run: could not be asked 0/21 days ago
```

Queue size, measured by `model-widen --dry-run` on the live store: **95 → 84**. Routes skipped as already
known: **74 → 91**. The three `cerebras` routes that stood 2nd, 5th and 6th are gone from the queue.
`curl http://127.0.0.1:4000/health/liveliness` → 200 before and after.
