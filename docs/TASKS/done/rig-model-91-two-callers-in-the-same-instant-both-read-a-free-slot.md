---
id: rig-model-91-two-callers-in-the-same-instant-both-read-a-free-slot
project: free-llm
source: measurement
severity: major
evidence:
  - "`rig-model-63`'s own closing measurement (2026-09-15, experiment 1): of 24 losing calls in a
    synthetic N=4 burst against the isolated `rpm: 1` deployment `flash-3`, only 10 were actually held
    by `rpm_gate.py`'s `_wait_for_budget` - the other 14 failed in 4-6 s with no `rpm_gate:` journal
    line at all, meaning the gate's own admission check had read \"has budget\" for a caller the router
    itself rejected moments later. Logged there as a new finding, left for its own follow-up task."
  - "Reproduced live again at the start of this task, before any change, same mechanism: three fresh
    rounds of N=4 against today's `flash-3` (re-verified still `rpm: 1`, still appearing exactly once in
    `config.yaml`, still nobody's fallback target) - 4 of 9 losers slipped through unheld (one round lost
    all three), confirmed against `journalctl -u litellm | grep rpm_gate:` for the exact aliases used."
  - "A deterministic proof with no network and no timing luck: 8 callers with distinct room-shaped key
    aliases arrive in the same instant (`asyncio.gather`) against a fake single `rpm: 1` deployment. Run
    through the pre-fix module: all 8 admitted immediately, 0 held. Run through the fixed module: exactly
    1 admitted, the other 7 correctly queued. Script: `.rig-model-91-race-check.py`."
  - "Root cause read from `litellm/router.py` (1.99.0) directly: `_acompletion` calls
    `await self.async_get_available_deployment(...)`, which can suspend on real awaits, and only *after*
    that resolves does `self._track_deployment_metrics(...)` call `_update_usage`, which is what actually
    increments `router.cache`'s per-deployment counter. `rpm_gate.py`'s own admission check
    (`deployment_has_budget`, called from `async_pre_call_hook` before the router has been asked
    anything at all) reads that exact same counter, strictly before any of that - so N callers arriving
    in the same instant can all read the same pre-increment value and all conclude \"has budget\" for a
    resource only one of them will actually get."
acceptance: "the same N=4 truly-simultaneous burst against an isolated rpm:1 deployment (or the
  deterministic fake-router equivalent) holds every losing call in the gate's own wait queue - visible as
  an `rpm_gate: ... waited ...` or `... stayed saturated ...` line for each loser - rather than letting
  any of them take the fast path unheld; 0 of N-1 losers slip through, compared to 14 of 24 (live) / 8 of 8
  (deterministic) before the fix, verified against both the live gateway and a fake router, with the fix
  installed on LXC 104 and the existing `.rpm-gate-test.py` suite still passing unmodified."
generated_by: measurement
---

# Two callers landing in the same instant could both read the same free slot

`rig-model-63` built `rpm_gate.py` to make a momentarily-out-of-budget call wait its turn instead of
refusing instantly. Its own closing measurement, while proving the gate worked for the general case,
found one thing it hadn't set out to check: under *genuinely simultaneous* arrival, the gate's own
admission check itself has a check-then-act gap, and more than half the calls that should have been held
raced straight past it instead. This task reproduces that live, explains the exact mechanism, fixes it,
and re-measures.

## The mechanism

`rpm_gate.py`'s fast-path check (`chain_has_budget`, called at the top of `async_pre_call_hook`, before
the router has been asked to do anything) reads `router.cache.get_cache(key=model_id, local_only=True)`
- the same counter `router.py::_update_usage` writes. The two are not synchronized, and they run at
different times relative to each other:

1. The gate's check runs *before* the router is asked to pick a deployment at all.
2. The router's `_acompletion` calls `await self.async_get_available_deployment(...)` - which can suspend
   on real `await`s - and only once that resolves does it call `_track_deployment_metrics(...)` ->
   `_update_usage`, incrementing the counter.

So the increment that would tell a second caller "no, that slot is taken" happens strictly *after* the
gate's own check for the first caller, not before. Two (or more) callers arriving in the same instant can
each read the same "0 used" snapshot - none of them has caused a write yet - and each independently
concludes "has budget" for a deployment that only has room for one. Only one of them will actually get it;
the router's own, later, real accounting correctly rejects the rest with `RouterRateLimitErrorBasic` - but
by then they have already skipped the gate's wait queue entirely, so they fail fast (4-6 s) instead of
being held.

## The fix

`devtools-stacks/litellm/rpm_gate.py` gets a second family of functions used only where a real admission
decision is made:

- `deployment_admit(router, deployment)` - takes a new per-deployment `asyncio.Lock` (`_deployment_lock`,
  keyed by `model_info["id"]` - the actual contended resource, not the alias, since two different aliases
  can share a deployment in their fallback chains) and, still holding it, checks the router's real count
  *plus* this gate's own outstanding reservations for that deployment. If there is room, it reserves one
  slot - recorded against the router's count at that moment, so a later read that finds the count has
  moved past it knows the reservation has been absorbed into the real number - before releasing the lock.
- `alias_admit` / `chain_admit` - same shape as the existing `alias_has_budget` / `chain_has_budget`, but
  stop at (and reserve) the first deployment with room instead of merely reporting one exists.

`async_pre_call_hook`'s top-level probe and `_wait_for_budget`'s poll loop now call `chain_admit` instead
of `chain_has_budget`. The pure reads (`deployment_has_budget`, `alias_has_budget`, `chain_has_budget`)
are untouched - still side-effect-free, still what `.rpm-gate-cost.py` and `.rpm-gate-test.py` call
directly, still safe to call any number of times without changing the answer. A reservation that is never
absorbed (the admitted call errored out before reaching the router) self-expires after `RPM_RESERVE_MAX`
(default: `RPM_WAIT_MAX`, 30 s) - a phantom reservation can never block a deployment longer than a real
waiter here would already be willing to wait for it.

## Verified

**`.rpm-gate-test.py`, the existing suite, unmodified, against the fixed module: every check still
passes** - the fix changes nothing about ordering, FIFO behaviour, the digest, or fail-safety.

**Deterministic, `.rig-model-91-race-check.py` (no network):** 8 callers arriving in the same instant
against a fake `rpm: 1` deployment.

| module | immediate admissions | held then correctly fell through |
|---|---|---|
| pre-fix (`git show HEAD` at task start) | 8 | 0 |
| fixed | **1** | **7** |

**Live, `.rig-model-91-concurrency-flash3.py` against `flash-3` on LXC 104 (re-verified `rpm: 1`, sole
occurrence in `config.yaml`, nobody's fallback target):**

Before the fix (3 rounds of N=4, this task's own reproduction): 9 losing calls, 5 held (visible in
`rpm_gate:` journal lines), **4 slipped through unheld** - one round lost all three of its losers this
way.

After the fix (2 rounds of N=4 completed; a third was cut short by this rig's own pre-existing,
unrelated Prisma-engine restart, `rig-model-2026-09-14-prisma-engine-death-...`, which recovered on its
own within its documented 15 s bound): 6 losing calls, **6 held, 0 slipped through**. In both rounds
exactly one caller took the fast path, as designed; that caller's own request then hit a genuine upstream
`429` from Google's Gemini API (`MaskedHTTPStatusError... 429 Too Many Requests`, confirmed in the
journal) - a real provider-side limit, unrelated to this gate and explicitly out of this module's stated
scope (its own docstring, "What that answer cannot see": a bare upstream 429 on a deployment the router
still trusts). It does not change the metric this task is about: zero losers slipped through the fast
path, versus 44% before.

## What is not this task

The upstream-429-on-the-winner behaviour observed in the live "after" run is the same, already-documented
gap `rig-model-63` described for `reasoning`/`plan` traffic - a provider's own limiter is invisible to
this gate until the router's `allowed_fails_policy` has learned about it. Not touched here; it is a
different, larger, already-tracked gap (`rig-model-63`'s own "finding that matters most" section), and
this task's fix does not make it better or worse.

## Deployed

`/etc/litellm/rpm_gate.py` on LXC 104 replaced via `rig/.rig-model-91-close-the-check-then-act-race.py`
(idempotent: `ast.parse`s the source first, refuses to install anything missing `deployment_admit`, backs
up the previous file as `rpm_gate.py.bak-rig-model-91-close-the-check-then-act-race` with its mode
preserved). `litellm` restarted, came back `{"status":"healthy","db":"connected"}`,
`litellm_settings.callbacks` unchanged (`[strip_thinking.handler, rpm_gate.handler]`) - only the module's
own contents changed, `config.yaml` was not touched. Live file confirmed byte-identical to the repo mirror
(md5 `1738fd049125b598e8e7c3eeba1078fb`) after install.

Two audit-trail scripts kept, mirrored at `/etc/litellm/` the same way `rig-model-63`'s own scripts are:
`devtools-stacks/litellm/.rig-model-91-concurrency-flash3.py` (the live reproduction) and
`devtools-stacks/litellm/.rig-model-91-race-check.py` (the deterministic one - point `RPM_GATE_DIR` at a
directory holding an older `rpm_gate.py` to see the before side reproduce, no live gateway required).

## Cleanup

All temporary keys from both live rounds deleted; verified afterward with a direct query against
`LiteLLM_VerificationToken` (`key_alias like 'room-%-rig-model-91-%'`) - zero rows left. Reached the
gateway via the pre-existing `ange007-wsl@desktop` key already trusted there (not a throwaway keypair - no
key was generated for this task, so there is nothing to remove from `authorized_keys`). Staging
directories (`/tmp/rpm-gate-stage*`, `/root/rig-model-91`) removed from the gateway after the install was
confirmed; the local copy of the private key used to reach it was deleted from this session's own scratch
space afterward.
