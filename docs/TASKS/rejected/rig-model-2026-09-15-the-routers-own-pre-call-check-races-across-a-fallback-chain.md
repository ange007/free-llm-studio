---
id: rig-model-2026-09-15-the-routers-own-pre-call-check-races-across-a-fallback-chain
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "`rig-model-63`'s own re-measurement (2026-09-15, after `rig-model-91` closed) of `cheap` (chain
    `cheap -> gemma26 -> flash-lite -> flash-lite-31`, each `rpm: 1`) at N=4 against N=2: 0/8 (0.0%) vs
    2/16 (12.5%) `RouterRateLimitErrorBasic`, cross-checked directly against `LiteLLM_SpendLogs` and the
    journal (not the client script's own undercounting classifier). Both failing rows carry
    `\"model\":\"cheap\"` (the alias, not a real deployment) - the whole chain was exhausted for that
    caller, even though `rpm_gate.py`'s `chain_admit` printed nothing (fast path, 'has budget') for every
    one of the four concurrent callers in the same round, and the other three each landed on a distinct
    real deployment (`gemma-4-26b-a4b-it`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`)."
  - "Read directly from litellm 1.99.0's own `router.py` on the gateway
    (`/root/.local/share/uv/tools/litellm/lib/python3.12/site-packages/litellm/router.py`, LXC 104):
    `run_async_fallback` (`router_utils/fallback_event_handlers.py:290`) always retries a caller's own
    fallback walk starting from the *original* model group (`cheap`), in the *same fixed order*
    (`gemma26`, `flash-lite`, `flash-lite-31`) declared in `router_settings.fallbacks`, for every caller -
    `rpm_gate.py`'s `chain_admit` reservation (which deployment *it* found free) is never read by the
    router and never changes which deployment a caller's real dispatch tries first. The two bookkeeping
    systems (the gate's reservations, the router's own `router.cache` counters) are entirely independent."
  - "The router's own per-hop admission check (`router.py::_pre_call_checks`, line 10701, a plain `def`,
    not `async def`) is a synchronous, lock-free read of `self.cache.get_cache(key=model_id,
    local_only=True)` for the declared `rpm` ceiling. It runs deep inside `async_get_healthy_deployments`
    (`router.py:11163`), itself preceded by several awaited calls (`_async_filter_health_check_unhealthy_deployments`,
    `_async_get_cooldown_deployments`, `async_callback_filter_deployments`, `get_deployments_for_tag`,
    and `_acount_pre_call_check_tokens` - awaited even though it feeds straight into `_pre_call_checks`)
    and followed by more (`_select_deployment_async` or `simple_shuffle`, back up through
    `async_get_available_deployment`). Only once all of that resolves does `_acompletion`
    (`router.py:2934`) call `self._track_deployment_metrics(...)` -> `_update_usage`
    (`router.py:7356`), which is the only thing that increments the same counter `_pre_call_checks` read.
    This is the identical shape of check-then-act gap `rig-model-91` fixed - but it lives entirely inside
    litellm's own vendored selection path, is invoked once per fallback hop (up to four times for one
    incoming request on this chain), and is never touched by `rpm_gate.py`'s `async_pre_call_hook`, which
    runs exactly once, before the router's internal multi-hop retry loop even starts."
  - "Each of the four deployments in this chain declares `rpm: 1` and no `max_parallel_requests`; per
    `litellm/utils.py::calculate_max_parallel_requests` (order: `max_parallel_requests > rpm > tpm/6 >
    default`), that gives each one an `asyncio.Semaphore(1)` gating real concurrent dispatch
    (`router_utils/client_initalization_utils.py::set_max_parallel_requests_client`) - a second,
    separate mechanism from the rpm-cache check, not investigated further this session (see 'Not chased
    down' below)."
acceptance: "A deterministic, no-network reproduction (a fake-router harness, the way
  `.rig-model-91-race-check.py` did it for the single-deployment case) shows N concurrent callers walking
  the *same* multi-link fallback chain in the *same* fixed order can leave a straggler with 'no deployment
  available' even though every individual per-hop rpm check was, in isolation, answered correctly at the
  moment it was asked - reproducing `rig-model-63`'s live 12.5% finding without live traffic. Then either:
  (a) a scoped, reviewed fix - most likely a lock inside litellm's own `_pre_call_checks` /
  `_track_deployment_metrics` sequence, scoped per `model_id` so it does not serialize unrelated deployments
  or lanes, verified not to change routing decisions for the overwhelmingly common uncontended case and not
  to measurably regress the fast-path cost `rig-model-63` measured (worst p95 121 us) - is designed,
  reviewed, and installed with a `.bak-` rollback path, exactly as `rig-model-91` did for the gate's own
  check; or (b) a written, evidence-backed decision that the residual risk is small enough (it requires N
  concurrent real callers at *exactly* a chain's own declared depth, which organic traffic on this rig has
  never once reached) to leave unfixed, with this file closed on that basis instead."
generated_by: measurement
proposed_on: 2026-09-15
status: "STILL OPEN, evidence corrected 2026-09-15. The deterministic repro this file's own acceptance line
  asked for was built (`.rig-model-2026-09-15-router-chain-race-check.py`) - Part 1 of it proves the
  load-bearing structural claim (the router's own check/write pair races exactly like `rpm_gate.py`'s did
  before `rig-model-91`, unreachable by that fix). But Part 2, built in good faith to reproduce the
  chain-wide 'straggler with no deployment available' claim this file and `rig-model-63` both hypothesized,
  could NOT reproduce it - across three independent, faithfully-modeled scenarios (closed system at N equal
  to total chain capacity, oversubscription at three ratios, and the live shared-hop topology
  `config.yaml` actually has), the race only ever over-admits (rescues a caller a synchronized system would
  have correctly rejected), never strands one a synchronized system would have accepted. See 'Corrected
  after this session's own reproduction attempt' below before picking this up again - the mechanism as
  described here is real but does not explain the live 12.5% finding, which most likely has a different
  cause this session did not chase down."
---

# A fallback chain's own retry order races against itself, one layer below the gate

`rig-model-63` built `rpm_gate.py` to make a lane wait its turn instead of refusing when it is genuinely
out of budget, and `rig-model-91` closed the check-then-act gap in the gate's *own* admission decision.
Both were the right fix for the layer they touched. Re-measuring `rig-model-63`'s own representative-lane
experiment (`cheap`, a real 4-link fallback chain) after both fixes were live still found a rise - 0%→12.5%
at N=4 - and traced it to a *different* race, one layer down, inside litellm's own vendored router code,
which neither prior fix reaches.

## The mechanism

`rpm_gate.py`'s `chain_admit` answers one question, once, per incoming request: "does anything in this
chain have room, and if so, reserve it." It is correct and race-free for that question (that is exactly
what `rig-model-91` proved). But it never changes `data["model"]` - by the module's own design, it decides
*when* a call proceeds, never *what* it does - so every caller's real dispatch, once admitted, still asks
the router for the chain's own head (`cheap`), not for whichever specific deployment the gate happened to
find free for it.

The router's own retry-on-fallback logic (`run_async_fallback`) then walks the *same fixed list* -
`gemma26`, `flash-lite`, `flash-lite-31`, in that order - for every caller that fails at the head, every
time. Which deployment a given caller actually lands on is decided entirely by the router's own per-hop
admission check (`_pre_call_checks`), independently, for each concurrent caller, with no lock. That check
reads `router.cache`'s per-deployment counter and is separated from the write that would tell a second
concurrent caller "no, that one is already taken" by several `await` points (health-check filtering,
cooldown filtering, callback filtering, tag filtering, token counting, deployment selection) - the same
class of gap `rig-model-91` fixed inside the gate, reproduced here inside litellm's own selection path,
where the gate cannot see or influence it at all.

When two callers' real, independent per-hop checks race and both read "room" for the same hop before
either's own write lands, that hop ends up serving (or believing it can serve) more than its declared
share, and the accounting for the *rest* of the chain shifts - occasionally leaving the last caller in the
walk order with a chain that looks, by the time it gets there, as if every link has already been spent,
even though `chain_admit` legitimately found a distinct free deployment for every one of the N concurrent
callers moments earlier at the gate.

## What is not this task

- `rig-model-91`'s fix is not implicated and was re-verified live and unregressed this session (`rpm_gate.py`
  md5 `1738fd049125b598e8e7c3eeba1078fb`, `chain_admit` still what `async_pre_call_hook` calls).
- The isolated single-deployment case (`flash-3`/`flash3`, `rig-model-63`'s experiment 1) is a different,
  structural, unfixable-by-any-gate story (one slot, no chain to spread across) and is out of scope here on
  purpose.
- The `asyncio.Semaphore(1)` per deployment that `rpm: 1` implies (`calculate_max_parallel_requests`,
  evidence above) was noticed but **not chased down** this session - it may or may not interact with the
  race above (e.g. by making an over-admitted hop's second caller queue rather than dispatch concurrently);
  it is flagged so whoever picks this up does not have to rediscover it, not because its role here is
  understood yet.

## Why this was sized rather than fixed here

Closing this at the source means adding synchronization inside `litellm/router.py`'s own
`_pre_call_checks` / `_track_deployment_metrics` pair - hot-path, vendored code invoked on every single
completion call for every lane on this gateway, not a small, scoped change like the Prisma engine-handle
fix (`rig-model-2026-09-14-prisma-engine-death-...`) or `rig-model-91`'s own gate-local lock. Getting the
lock scope wrong risks serializing unrelated deployments or lanes gateway-wide, on a live production
service. `rig-model-63`'s own instructions were explicit that a change of that shape should not be
attempted speculatively in the same pass that found it - this file is that split, in the same spirit
`rig-model-91` itself was split out of `rig-model-63`'s own experiment 1.

## Corrected after this session's own reproduction attempt (2026-09-15)

This session built the deterministic, no-network repro this file's own acceptance line asked for -
`devtools-stacks/litellm/.rig-model-2026-09-15-router-chain-race-check.py`, mirrored at
`/etc/litellm/.rig-model-2026-09-15-router-chain-race-check.py` (md5 `37c83940e514f3c08a58d828354b7f78` in
both places, no litellm import needed, no live traffic generated - it runs equally under a plain
interpreter or the gateway's own `/root/.local/share/uv/tools/litellm/bin/python`). It has two parts, and
they point in different directions.

**Part 1 - the structural claim - reproduces cleanly and is not in doubt.** A fake `_pre_call_checks` /
`_update_usage` pair, shaped exactly like the real router.py code cited in this file's own evidence (same
await-gap structure either side of a synchronous cache read, same synchronous later write), run against a
single `rpm: 1` fake deployment: 8 concurrent callers, unsynchronized, all 8 admitted (should be 1) - the
identical failure shape `.rig-model-91-race-check.py` found in `rpm_gate.py` before its own fix, now shown
to live inside litellm's own vendored selection path too, exactly where this file said it would. Locked
(the same per-`model_id` lock shape `rig-model-91`'s own `deployment_admit` uses, applied to the router's
pair instead of the gate's): exactly 1 of 8 admitted, correctly. This part of the file's own hypothesis
stands, fully evidenced, and is the reason `rpm_gate.py`'s fix genuinely cannot reach this gap: it checks
once per incoming request, before the router's own internal per-hop loop this race lives inside even
starts.

**Part 2 - the chain-wide "straggler exhausts the whole chain" claim - does NOT reproduce, and this
session now has three independent reasons to believe it cannot, mechanically, as described.** The same
check/write pair, walked across the real `cheap -> gemma26 -> flash-lite -> flash-lite-31` chain
(`config.yaml`'s own `router_settings.fallbacks`, each hop `rpm: 1`) in the fixed order
`run_async_fallback` actually uses, run thousands of times under randomized await-count interleaving so many
different race outcomes get explored rather than one lucky schedule:

  * **N equal to total chain capacity (4 callers, 4 hops):** 0 of 4000 trials stranded anyone. This is not
    a sample-size artifact - it is structurally guaranteed: `_update_usage`'s own read-and-increment is one
    synchronous call with no internal await, so every over-admission the race causes is a *real* extra
    write landing on *some* hop, which can only concentrate demand onto *fewer* distinct hops, never remove
    slack from ones nobody raced on. With at most 3 other callers able to have written anything by the time
    any 4th caller finishes its own walk, at least one of the 4 hops is mathematically guaranteed to still
    read empty for it.
  * **Oversubscription (N = 5, 6, 8 against the same 4 hops), 2000 trials each:** the locked version fails
    exactly `N - 4` callers every round, the unavoidable minimum. The unsynchronized version failed *fewer*
    in every case tested - never more. Racing here rescues a caller a correct system would have rejected
    (by over-subscribing a hop's real cap - a *real* second concurrent dispatch to a deployment declared
    `rpm: 1`), which is the already-documented, already out-of-scope "bare upstream 429" risk
    `rig-model-63`'s own docstring named, not a new way to strand a request that would otherwise have
    succeeded.
  * **The live shared-hop topology, not a hypothetical one:** `config.yaml`'s own fallbacks list `gemma26`
    as a target of *both* `cheap` (this chain) and the unrelated `critic` lane
    (`- critic: [fast, gemma26, minimax, agent]`). Modeled directly - 4 `cheap` callers plus 1 outside
    contender racing only for the shared `gemma26` hop, 3000 trials: the locked version fails exactly 1
    `cheap` caller every single round (5 real demanders, 4 real slots - unavoidable); the unsynchronized
    version failed a `cheap` caller in only 1 of 3000. Again fewer, never more.

**What this means.** The mechanism this file and `rig-model-63` both described - "some hop got
over-claimed in real terms by more than one caller's race, leaving the straggler walking into a chain that
reads, by the time it gets there, as fully spent" (`rig-model-63`'s own words) - is not what a faithful
model of that exact mechanism produces. It produces the opposite: rescued admissions, not stranded ones.
The live 12.5% finding `rig-model-63` measured is real and not being second-guessed here - only *this
file's proposed explanation for it* is. A more likely candidate this session did not chase down: the
task's own evidence notes the two live failures both carried `"model":"cheap"` while *every other* row in
the same round landed on a **fallback** deployment, meaning `cheap`'s own head was already unavailable to
*all four* callers going into that round - consistent with residual state carried across the 75 s
round-boundary gap (close to, but decisively inside, the rpm cache's own 60 s `ttl`) rather than a
same-round race. That is a genuinely different bug, with a genuinely different fix (if any), and is not
established here - flagged for whoever picks this up next, not guessed at.

**Disposition:** no fix to `router.py` is warranted on the evidence gathered this session - the structural
race is real (Part 1) but does not, by itself, cause the failure mode that would justify touching live,
hot-path vendored code (Part 2, three scenarios, none reproduced). This file stays open rather than closing
either way: not closed as "fixed" (nothing was fixed), and not closed as "acceptable residual risk" either,
since the residual risk as *originally described* (chain-wide exhaustion from this exact race) now looks
like it does not exist - closing on a corrected-but-still-unconfirmed theory would overstate what is known.
`rig-model-63` (the parent task) has a short pointer to this correction added to its own file rather than
being re-litigated in full there.

## Related, not merged (2026-09-16)

`rig-model-2026-09-15-a-fallback-chain-gives-up-after-two-hops-with-three-still-listed.md` (now in `done/`)
turned out to converge on this exact function - `_pre_call_checks`, and specifically the
`RouterRateLimitErrorBasic` it raises when every remaining candidate fails the rpm check - but from a
different angle and with a different, smaller fix. That file's live incident showed the fallback chain's
own error text losing track of which hop got rejected this way, because `RouterRateLimitErrorBasic` (and
`RouterRateLimitError`) are plain `ValueError`s with no `.message` attribute, and `router.py`'s own
context-enrichment code (`hasattr(original_exception, "message")`) silently skips them. The fix there
(`rig/.router-rate-limit-errors-drop-their-own-name.py`, installed and restart-verified live) adds
`self.message = _message` to both `__init__`s - purely additive, no control-flow change, so it does not
touch, prove, or disprove anything about the race this file describes. The two files are not the same bug:
this one is about *whether* a hop gets admitted under concurrent load; the other was about whether the
log can *say* which hop got rejected once it does. Both live in the same function; neither fix reaches the
other's question.

## Closed 2026-10-13 (triage): obsolete

Reason: rpm_gate.py deleted, replaced by lane_wait.py:45; race only over-admits; quota_gate.py filters held deployments
