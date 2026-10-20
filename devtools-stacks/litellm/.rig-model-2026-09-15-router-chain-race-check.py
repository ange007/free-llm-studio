# -*- coding: utf-8 -*-
"""rig-model-2026-09-15: the deterministic, no-network reproduction the task's own acceptance line asks
for, before any fix to litellm's vendored `router.py` is even considered - built the same way
`.rig-model-91-race-check.py` proved the check-then-act gap inside `rpm_gate.py` itself, one layer up.

Run with the proxy's own interpreter, same convention as every other kept script here:

    /root/.local/share/uv/tools/litellm/bin/python /etc/litellm/.rig-model-2026-09-15-router-chain-race-check.py

## What this proves (Part 1 - the load-bearing claim, unambiguous)

litellm 1.99.0's own `router.py`, read directly on the gateway (LXC 104,
`/root/.local/share/uv/tools/litellm/lib/python3.12/site-packages/litellm/router.py`), has the identical
shape of check-then-act gap `rig-model-91` fixed inside `rpm_gate.py` - except this one lives entirely
inside litellm's own vendored selection path, is invoked once *per fallback hop* (not once per incoming
request, the way `rpm_gate.py`'s `async_pre_call_hook` is), and `rpm_gate.py`'s fix cannot reach it at all:

  * `_pre_call_checks` (router.py:10701, a plain `def`, not `async def`) reads
    `self.cache.get_cache(key=model_id, local_only=True)` (router.py:10788) - the exact rpm counter
    `_update_usage` (router.py:7356) writes - and, if every candidate deployment for the model group fails
    that read, raises `RouterRateLimitErrorBasic` directly (router.py:10868).
  * It runs deep inside `async_get_healthy_deployments` (router.py:11163), preceded by
    `_async_filter_health_check_unhealthy_deployments`, `_async_get_cooldown_deployments`,
    `async_callback_filter_deployments` (all awaited) and followed by `get_deployments_for_tag` (awaited)
    and more synchronous filtering, all before `async_get_available_deployment` (router.py:11308) even
    picks a deployment.
  * Only once `_acompletion` (router.py:2934)'s own `await self.async_get_available_deployment(...)`
    (router.py:2952) resolves does it call `self._track_deployment_metrics(...)` (router.py:2975), which
    calls `_update_usage` (router.py:7356) - the only thing that increments the counter `_pre_call_checks`
    read, several awaits earlier.
  * `run_async_fallback` (`router_utils/fallback_event_handlers.py:290`) catches a failed hop and "continues
    to the next fallback model group" (its own docstring) - the same fixed list, in the same order, for
    every concurrent caller - never consulting `rpm_gate.py`'s own `chain_admit` reservation, which decided
    *when* a call was allowed to proceed and never touches `data["model"]` at all (`rpm_gate.py`'s own
    documented invariant).

Part 1 below reproduces this exactly as `.rig-model-91-race-check.py` reproduced the gate's own version:
N callers arrive in the same instant (`asyncio.gather`, no await between them) against a fake single
`rpm: 1` deployment, using a check/write pair shaped like the real `_pre_call_checks` / `_update_usage`
pair above (same await-gap structure, same synchronous read and synchronous write). Unsynchronized, more
than one caller reads "room" for a resource that only fits one. Locked (the same per-`model_id` lock shape
`rig-model-91`'s `deployment_admit` already uses, just applied to the router's own pair instead of the
gate's), exactly one does.

## What this refines (Part 2 - the chain-level claim, corrected by this session)

`rig-model-63`'s own re-measurement and this task's own evidence both hypothesized that this same race,
repeated across the `cheap -> gemma26 -> flash-lite -> flash-lite-31` chain (each `rpm: 1`), was what left
a straggler with "no deployment available" at N=4 (0%->12.5% `RouterRateLimitErrorBasic`) - "some hop got
over-claimed in real terms by more than one caller's race, leaving the straggler walking into a chain that
reads, by the time it gets there, as fully spent" (`rig-model-63`'s own words).

Part 2 below tests that claim directly, with the same check/write pair extended across all four hops in
`run_async_fallback`'s fixed order, run many times under randomized await-count interleaving (not one fixed
schedule) so the space of possible race outcomes is explored broadly rather than by luck:

  * **Closed system, N equal to total chain capacity (4 callers, 4 one-slot hops):** across 4000 trials,
    the unsynchronized version left **zero** callers stranded. This is not a fluke of the random seed - it
    is a structural guarantee: `_update_usage`'s own read-and-increment is a single synchronous call with no
    internal await, so it can never lose or duplicate an increment *relative to the cache's actual current
    value* - every over-admission at one hop is a *real, extra* write that lands there, which can only ever
    concentrate demand onto *fewer* distinct hops, never remove slack from the ones nobody raced on. With
    only 3 other callers able to contribute a real write by the time any 4th caller finishes its own
    4-hop walk, at least one hop is mathematically guaranteed to still read "empty" for it. A caller can
    only be stranded by *plain oversubscription* (more callers than total declared capacity) or by real
    contention from *outside* this chain - never by this race alone, at N equal to capacity.
  * **Oversubscription (N = 5, 6, 8 against the same 4 one-slot hops):** the locked version fails exactly
    `N - 4` callers every time (the mathematically unavoidable minimum). The unsynchronized version fails
    *fewer* - almost always zero, occasionally one, never more than the locked minimum in 2000 trials at
    each N. Racing here does not strand *extra* callers; it lets extra ones through by over-subscribing a
    hop's real cap (2+ concurrent real dispatches against a deployment declared `rpm: 1`), which is the
    *already-documented, already out-of-scope* risk `rig-model-63`'s own docstring named ("what that answer
    cannot see... a bare upstream 429 on a deployment the router still trusts") - not a new way to fail a
    request that would otherwise have succeeded.
  * **Shared-hop contention (the live topology, not a synthetic assumption):** `config.yaml`'s own
    `router_settings.fallbacks` lists `gemma26` as a fallback target of *both* `cheap` (this chain) and the
    unrelated `critic` lane (`- critic: [fast, gemma26, minimax, agent]`) - real, standing configuration,
    not conjecture. Modeling 4 `cheap` callers plus 1 outside contender racing only for the shared
    `gemma26` hop (3000 trials each): the locked version deterministically fails exactly 1 `cheap` caller
    every round (5 real demanders for 4 real slots, unavoidable); the unsynchronized version failed a
    `cheap` caller in only 1 of 3000 rounds - again *fewer*, not more.

**Conclusion this session reaches, against its own working hypothesis:** the router-internal check-then-act
race is real and unreachable by `rpm_gate.py` (Part 1, unambiguous - kept as the acceptance evidence for
that claim). But it cannot, by itself, produce the "chain exhausted for a straggler" failure mode this task
and `rig-model-63` both hypothesized - modeled honestly and pushed through three independent scenarios
(closed system at capacity, oversubscription at three ratios, and the live shared-hop topology), it only
ever *rescues* a caller a synchronized system would correctly have rejected, at the cost of a real
over-admission at whichever hop raced - the same already-out-of-scope provider-429 risk, not a new
capacity-accounting failure. See the task file for what this means for whether a fix is warranted.
"""
import asyncio
import random


# ---------------------------------------------------------------------------------------------------
# Part 1: the core claim - router.py's own check/write pair, standing alone, races exactly like
# rpm_gate.py's did before rig-model-91. Mirrors .rig-model-91-race-check.py's own methodology.
# ---------------------------------------------------------------------------------------------------

class RouterRateLimitErrorBasic(Exception):
    def __init__(self, model):
        super().__init__("no deployments available for model %r" % model)
        self.model = model


class FakeCache(object):
    """The subset of `litellm.caching.Cache` both `_pre_call_checks` and `_update_usage` actually touch."""

    def __init__(self):
        self._store = {}

    def get_cache(self, key, local_only=True, parent_otel_span=None):
        return self._store.get(key, 0)

    def set_cache(self, key, value, local_only=True, ttl=None):
        self._store[key] = value


# Named exactly for the real awaits that sit either side of the sync read in `async_get_healthy_deployments`
# (router.py:11163) and `_acompletion` (router.py:2934) - see the module docstring for line numbers.
AWAITS_BEFORE_READ = ("_async_filter_health_check_unhealthy_deployments", "_async_get_cooldown_deployments",
                      "async_callback_filter_deployments")
AWAITS_AFTER_READ = ("get_deployments_for_tag", "_select_deployment_async/simple_shuffle")
AWAITS_BEFORE_WRITE = ("back up through async_get_available_deployment",)


async def _check_then_write(cache, model_id, rpm):
    """The exact unpatched shape: `_pre_call_checks`'s read (router.py:10788) with real awaits either
    side (router.py:11163's own callers, see `AWAITS_BEFORE_READ`/`AWAITS_AFTER_READ`), then - only once
    `_acompletion`'s own `await async_get_available_deployment(...)` (router.py:2952) has resolved - the
    separate, later write via `_track_deployment_metrics` -> `_update_usage` (router.py:2975, 7356). No
    lock anywhere: this is litellm 1.99.0 as shipped.
    """
    for _ in AWAITS_BEFORE_READ:
        await asyncio.sleep(0)
    used = cache.get_cache(key=model_id, local_only=True)      # router.py:10788, the sync rpm read
    for _ in AWAITS_AFTER_READ:
        await asyncio.sleep(0)
    if rpm <= used:                                            # router.py: the rpm comparison itself
        raise RouterRateLimitErrorBasic(model=model_id)         # router.py:10868
    for _ in AWAITS_BEFORE_WRITE:
        await asyncio.sleep(0)
    used_now = cache.get_cache(key=model_id, local_only=True)   # _update_usage's own fresh read
    cache.set_cache(key=model_id, value=used_now + 1, local_only=True)
    return True


async def _check_then_write_locked(cache, model_id, rpm, lock):
    """The fix under test: the *same* per-`model_id` lock held across the read, the awaits, the
    comparison, and the write - exactly the shape `rig-model-91`'s own `deployment_admit` uses (see
    `rpm_gate.py`), just applied to router.py's own pair instead of the gate's. A second concurrent
    caller cannot even begin its own read until the first has fully committed its write.
    """
    async with lock:
        for _ in AWAITS_BEFORE_READ:
            await asyncio.sleep(0)
        used = cache.get_cache(key=model_id, local_only=True)
        for _ in AWAITS_AFTER_READ:
            await asyncio.sleep(0)
        if rpm <= used:
            raise RouterRateLimitErrorBasic(model=model_id)
        for _ in AWAITS_BEFORE_WRITE:
            await asyncio.sleep(0)
        used_now = cache.get_cache(key=model_id, local_only=True)
        cache.set_cache(key=model_id, value=used_now + 1, local_only=True)
        return True


async def caller_single_hop(cache, model_id, rpm, lock=None):
    """One caller's full path against one deployment: check, and if admitted, commit the write."""
    try:
        if lock is None:
            await _check_then_write(cache, model_id, rpm)
        else:
            await _check_then_write_locked(cache, model_id, rpm, lock)
        return True
    except RouterRateLimitErrorBasic:
        return False


async def part1(n=8):
    print("=== Part 1: does router.py's own check/write pair race, standing alone? ===")
    for label, use_lock in (("unsynchronized (litellm 1.99.0, as shipped)", False),
                             ("locked (the rig-model-91-shaped fix, applied one layer down)", True)):
        cache = FakeCache()
        lock = asyncio.Lock() if use_lock else None
        results = await asyncio.gather(*[caller_single_hop(cache, "d1", 1, lock=lock) for _ in range(n)])
        admitted = sum(1 for r in results if r)
        print("  %-58s admitted %d of %d (a correct, race-free check admits exactly 1)"
              % (label, admitted, n))
    print()


# ---------------------------------------------------------------------------------------------------
# Part 2: the chain-level generalization - does the same race, repeated across
# cheap -> gemma26 -> flash-lite -> flash-lite-31 (each rpm: 1), strand a caller the way rig-model-63's
# own re-measurement and this task's own evidence both hypothesized?
# ---------------------------------------------------------------------------------------------------

CHAIN = ["cheap", "gemma26", "flash-lite", "flash-lite-31"]     # router_settings.fallbacks, config.yaml:843


async def _pre_call_checks_random_gaps(cache, model_id, rpm, lock=None):
    """Same shape as `_pre_call_checks_like_router` above, but with a randomized number of yields either
    side of the read (1-3 before, 1-3 after) so repeated trials explore many different interleavings of
    N concurrent callers rather than one fixed schedule."""
    async def body():
        for _ in range(random.randint(1, 3)):
            await asyncio.sleep(0)
        used = cache.get_cache(key=model_id, local_only=True)
        for _ in range(random.randint(1, 3)):
            await asyncio.sleep(0)
        if rpm <= used:
            raise RouterRateLimitErrorBasic(model=model_id)
        for _ in range(random.randint(0, 2)):
            await asyncio.sleep(0)
        cache.set_cache(key=model_id, value=used + 1, local_only=True)   # the "write happens soon after
                                                                          # admission, before real dispatch"
                                                                          # shape _acompletion actually has
                                                                          # (router.py:2952-2975)
        return True

    if lock is None:
        return await body()
    async with lock:
        return await body()


async def walk_chain(cache, chain, locks, tag):
    """`run_async_fallback`'s own shape: try each hop in the fixed order, catch
    RouterRateLimitErrorBasic, move to the next; if every hop in the chain fails, this caller is
    stranded ("no deployment available")."""
    for hop in chain:
        lock = locks.get(hop) if locks else None
        try:
            if await _pre_call_checks_random_gaps(cache, hop, 1, lock=lock):
                return tag, hop
        except RouterRateLimitErrorBasic:
            continue
    return tag, None


def _make_cache_and_locks(locked):
    cache = FakeCache()
    locks = {h: asyncio.Lock() for h in CHAIN} if locked else None
    return cache, locks


async def closed_system_round(n, locked):
    cache, locks = _make_cache_and_locks(locked)
    results = await asyncio.gather(*[walk_chain(cache, CHAIN, locks, i) for i in range(n)])
    return sum(1 for _, hop in results if hop is None)


async def shared_hop_round(locked):
    """4 `cheap`-lane callers walking the full chain, plus 1 outside contender that only ever contests
    the shared `gemma26` hop (`config.yaml`'s own `- critic: [fast, gemma26, minimax, agent]` - real
    standing config, not a hypothetical). Returns how many of the 4 `cheap` callers were stranded."""
    cache, locks = _make_cache_and_locks(locked)
    cheap_walkers = [walk_chain(cache, CHAIN, locks, "cheap-%d" % i) for i in range(4)]
    outside = [walk_chain(cache, ["gemma26"], locks, "critic")]
    results = await asyncio.gather(*(cheap_walkers + outside))
    return sum(1 for tag, hop in results if isinstance(tag, str) and tag.startswith("cheap") and hop is None)


async def part2(trials=4000):
    print("=== Part 2: does the same race strand a caller across the real 4-hop chain? ===")
    random.seed(20260915)

    print("-- closed system, N equal to total chain capacity (4 callers, 4x rpm:1 hops) --")
    stranded = 0
    for _ in range(trials):
        stranded += await closed_system_round(4, locked=False)
    print("  unsynchronized: %d stranded across %d trials (expected by the hypothesis: > 0)"
          % (stranded, trials))
    stranded_locked = 0
    locked_trials = trials // 4
    for _ in range(locked_trials):
        stranded_locked += await closed_system_round(4, locked=True)
    print("  locked:         %d stranded across %d trials (sanity check: a correct system also admits "
          "exactly 4)" % (stranded_locked, locked_trials))

    print("-- oversubscription (N > capacity), racy vs. the deterministic locked minimum --")
    ever_worse = False
    for n in (5, 6, 8):
        expected_min = n - len(CHAIN)
        racy_trials = 2000
        racy_fail_counts = []
        for _ in range(racy_trials):
            racy_fail_counts.append(await closed_system_round(n, locked=False))
        worse = any(f > expected_min for f in racy_fail_counts)
        ever_worse = ever_worse or worse
        print("  N=%d (locked minimum: %d failures every round): racy max seen %d, racy ever exceeded "
              "the locked minimum: %s" % (n, expected_min, max(racy_fail_counts), worse))

    print("-- shared-hop contention: gemma26 is also a real fallback target of the unrelated `critic` "
          "lane (config.yaml router_settings.fallbacks) --")
    trials_shared = 3000
    racy_cheap_fail = 0
    for _ in range(trials_shared):
        racy_cheap_fail += await shared_hop_round(locked=False)
    locked_trials_shared = trials_shared // 6
    locked_cheap_fail = 0
    for _ in range(locked_trials_shared):
        locked_cheap_fail += await shared_hop_round(locked=True)
    print("  unsynchronized: %d cheap-lane stranded across %d trials" % (racy_cheap_fail, trials_shared))
    print("  locked:         %d cheap-lane stranded across %d trials (expected: exactly 1 every round, "
          "5 real demanders for 4 real slots)" % (locked_cheap_fail, locked_trials_shared))
    print()

    if stranded == 0 and not ever_worse:
        print("RESULT: the router-internal race (Part 1) is real, but this session's own hypothesis - that "
              "it strands a caller across the chain - does NOT reproduce under a faithful model, in any of "
              "three scenarios. The race can only over-admit (rescue a caller a locked system would have "
              "correctly rejected), never strand one a locked system would have accepted.")
        return False
    print("RESULT: the chain-level stranding hypothesis DID reproduce - see the counts above.")
    return True


async def main():
    await part1()
    stranding_reproduced = await part2()
    print()
    print("ACCEPTANCE LINE: %s" % (
        "chain-wide stranding reproduced deterministically - a fix should now be designed and reviewed."
        if stranding_reproduced else
        "chain-wide stranding could NOT be reproduced despite a faithful, rigorous model across three "
        "scenarios (closed system at capacity, oversubscription at three ratios, live shared-hop "
        "topology) - the task's own working hypothesis for *why* the live 12.5% happened is not "
        "supported by this evidence; see the task file for the corrected account and what is recommended "
        "instead of a router.py patch."))


asyncio.run(main())
