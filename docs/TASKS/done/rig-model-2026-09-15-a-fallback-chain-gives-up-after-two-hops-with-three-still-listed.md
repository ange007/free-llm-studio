---
id: rig-model-2026-09-15-a-fallback-chain-gives-up-after-two-hops-with-three-still-listed
project: free-llm
source: measurement
severity: major
evidence:
  - "The premise's own supporting evidence does not prove what it was read as proving. `Cooldown
    Deployments=[]` (both in the room's own log and re-confirmed live from
    `journalctl -u litellm.service --since '2026-09-15 07:25:25' --until '2026-09-15 07:26:05'`) only
    reports litellm's cooldown blacklist - deployments already benched after a real failure. It says
    nothing about the router's *separate*, silent rpm-ceiling check (`_pre_call_checks`, router.py), which
    is exactly the mechanism this file's own root cause turned out to be. An empty cooldown list does not
    mean `code-fb3`/`code-fb4`/`code-fb5` had 'nothing blocking them' - it only means none of them had
    already failed a real dispatch that night."
  - "Litellm 1.99.0 confirmed live on the gateway (LXC 104, 192.168.1.162,
    `/root/.local/share/uv/tools/litellm/bin/python -c 'import importlib.metadata as m;
    print(m.version(\"litellm\"))'` -> `1.99.0`). `_pre_call_checks` (router.py:10868) raises
    `RouterRateLimitErrorBasic` - message exactly `\"No deployments available for selected model.\"`,
    confirmed byte-for-byte against a freshly constructed live instance - whenever every remaining
    candidate for a model group fails the rpm check. This is a plain `ValueError` subclass (as is the
    richer `RouterRateLimitError`), and neither sets a `.message` attribute: confirmed live,
    `hasattr(RouterRateLimitErrorBasic(model='code-fb3'), 'message')` was `False` before this task's fix."
  - "`router.py`'s own `async_function_with_fallbacks_common_utils` gates every 'Received Model
    Group=X / Available Model Group Fallbacks=Y' append behind `hasattr(original_exception, 'message')`
    (confirmed by reading the live source at the exact call sites, router.py ~6530-6555). Litellm's own
    typed API errors (`NotFoundError`, `APIError`, `RateLimitError`, ...) *do* set `.message`, so their
    context survives being wrapped and re-raised through nested fallback frames. `RouterRateLimitErrorBasic`
    and `RouterRateLimitError` do not, so the instant a hop is rejected by the rpm check rather than by a
    real provider error, every frame further out in the fallback recursion permanently loses the ability to
    say which hop that was or what remained after it."
  - "The same incident's own log burst proves the enrichment mechanism works fine when the underlying
    exception qualifies: a different hop that night (`code-fb5`, whatever it resolved to before tonight's
    replans) failed with a real `litellm.APIError` ('hosted in China and requires explicit opt in') and
    correctly got `No fallback model group found for original model_group=code-fb5.
    Fallbacks=[<the router's entire self.fallbacks list>]` appended - the terminal, by-design message for
    reaching a chain's own last link. That message is fully intact. The one that stops naming anything
    (`Error doing the fallback: No deployments available for selected model.`, no model group, no
    remaining-fallbacks list) is the rpm-ceiling rejection, exactly where `.message` is absent. Read
    together, this is strong evidence the chain plausibly walked further than 'code, code-fb2' that night -
    the terse exception simply erased which hop(s) it walked through afterward, not a proof the walk
    stopped there. (The `Nvidia_nimException`-labeled-on-an-opencode-deployment anomaly this file originally
    flagged as a live lead was not chased further - it did not turn out to be the load-bearing mechanism
    and is not reproduced or explained by this fix.)"
  - "`config.yaml`'s own `router_settings` (re-confirmed live, unrelated to this fix and unchanged by it):
    `enable_pre_call_checks: true`, `routing_strategy: simple-shuffle`, no `max_fallbacks` override (so
    litellm's own default of 5, `litellm.ROUTER_MAX_FALLBACKS`, applies), `enable_weighted_failover` absent
    (defaults False, so the same-model-group weighted-retry path that also touches
    `RouterRateLimitErrorBasic` was not in play). `num_retries: 2` at the router-settings level, overridden
    to 1 for `RateLimitError` specifically by `retry_policy.RateLimitErrorRetries: 1` - matching the
    incident's own logged `LiteLLM Retried: 1 times, LiteLLM Max Retries: 1` tag exactly. None of these
    settings are a truncation mechanism on their own; they were checked and ruled out, not left unread."
  - "The fix: `RouterRateLimitErrorBasic.__init__` and `RouterRateLimitError.__init__`
    (`litellm/types/router.py`) each gain one line, `self.message = _message`, set immediately before the
    existing `super().__init__(_message)` call, using the exact string already passed to `ValueError`'s own
    constructor. Purely additive - `str(exception)` is byte-identical before and after; no control flow,
    retry count, fallback order, or exception type changes anywhere. Shipped as
    `rig/.router-rate-limit-errors-drop-their-own-name.py`. Live md5 of the pre-change file asserted equal
    to `ba124fd1aa05de7f11ff8ca1f6019927` before writing; built content asserted to contain both markers and
    to differ from what was live (the `.deploy-refuses-a-no-op.py` discipline, applied here too); `ast.parse`
    before install; mode preserved through `os.chmod` and an atomic `os.replace`; backup left at
    `router.py.bak-router-rate-limit-errors-drop-their-own-name` (md5 `ba124fd1...`, the pre-change
    content). Re-run is idempotent: it exits 0 with `already patched: both __init__s already set .message -
    nothing to do`."
  - "Proved live. Fresh import before the patch: `hasattr(RouterRateLimitErrorBasic(...), 'message')` ->
    `False`. After install and a `systemctl restart litellm.service` (needed - the running process already
    had the old module bytecode loaded; editing the file on disk alone does not reach it): same fresh-import
    check -> `True` for both `RouterRateLimitErrorBasic` and `RouterRateLimitError`, and
    `instance.message == str(instance)` for both. `litellm.service` came back `active`,
    `/health/liveliness` and `/health/readiness` both `200` within 12 seconds of the restart (normal startup
    time on this gateway - not the Prisma crash-loop `rig-model-2026-09-14` fixed)."
acceptance: "Met via the second branch this file's own acceptance line allowed for: 'the actual mechanism is
  found to be something else entirely ... and documented.' It is not a traversal-depth bug and not the
  exception-type-mismatch lead originally flagged - it is a message-erasure defect in
  `RouterRateLimitErrorBasic`/`RouterRateLimitError` (both plain `ValueError`s with no `.message`) that
  causes the router's own fallback-chain error-enrichment code to permanently lose which hop got legitimately
  rpm-rejected and what remained after it, the moment that happens instead of a real provider error. A
  small, precise, verified patch to installed litellm code fixes exactly that, live-confirmed both by a
  fresh-import `hasattr` check (False -> True) and by the gateway's own health endpoints after the required
  restart. Not proved, and not claimed: the exact number of hops genuinely dispatched for this one historical
  incident - `config.yaml`'s `code` chain has been re-planned multiple times since, so the exact shape it had
  at 07:25 that night cannot be fully reconstructed; the evidence above supports 'walked further than the
  log could say' over 'stopped dead at hop 2', not a confirmed hop count."
generated_by: measurement
proposed_on: 2026-09-15
completed_on: 2026-09-16
---

# The chain did not necessarily stop; its own error message stopped being able to say so

This file's own evidence - `Cooldown Deployments=[]` at the moment the chain gave up - was read as proof
nothing was blocking `code-fb3`/`code-fb4`/`code-fb5`. It is not: that debug line is litellm's cooldown
blacklist, a completely different bookkeeping system from the rpm-ceiling check
(`rig-model-2026-09-15-the-routers-own-pre-call-check-races-across-a-fallback-chain.md`'s own subject,
`_pre_call_checks` in `router.py`) that actually gates each hop. An empty cooldown list rules out one
mechanism and says nothing about the other - and the other is where this file's real mechanism lives.

## What was actually wrong

`_pre_call_checks` raises `RouterRateLimitErrorBasic` - message exactly `"No deployments available for
selected model."` - whenever every remaining candidate for a model group fails its rpm check. Both it and
its richer sibling `RouterRateLimitError` are plain `ValueError` subclasses; neither sets a `.message`
attribute. `router.py`'s own fallback-chain code (`async_function_with_fallbacks_common_utils`) only
appends "Received Model Group=X / Available Model Group Fallbacks=Y" to an exception's message when
`hasattr(original_exception, "message")` is true - true for litellm's own typed API errors, false for
these two. So the instant a hop is turned away by the rpm check instead of failing a real dispatch, every
outer frame in the fallback recursion permanently loses the ability to say which hop that was, or what was
left in the chain after it - producing exactly the room's own symptom: a chain that named three remaining
links one line, then gave up in the next with no name attached to any of them.

The same incident's own log burst is the control that proves this reading rather than assumes it: a
different hop that night failed with a genuine `litellm.APIError` (a China-hosting opt-in restriction) and
got its full context correctly appended - `No fallback model group found for original model_group=code-fb5.
Fallbacks=[...]` - because that exception type does carry `.message`. The one link in the same burst that
stops naming anything is exactly, and only, the rpm-ceiling rejection.

## What this does not settle

This is not the exception-type mismatch (`Nvidia_nimException` labeled on what should have been an opencode
deployment) originally flagged as a live lead in this file - that anomaly was not chased further and is not
explained by this fix. It is also not `rig-model-2026-09-15-the-routers-own-pre-call-check-races-across-a-
fallback-chain.md`'s own open question: that file's Part 1 (the check-then-act race inside this exact
`_pre_call_checks` function) is real and unaffected by this patch, and its Part 2 (whether that race causes
chain-wide stranding) was already shown, by that file's own reproduction, not to - unchanged here, since
this fix touches only what an exception says about itself, never which deployments get tried or in what
order. That file stays open on its own terms; a short pointer to this file was added there.

Nor is the *exact* depth this one historical chain reached settled - `config.yaml`'s `code` fallback
chain has been re-planned more than once since that night (`code-fb3`, at incident time, was not the model
currently sitting behind that name), so the precise mapping from names in the old log to today's
`model_list` cannot be reconstructed. What is settled is the mechanism that made the log unable to say -
and that mechanism, now fixed, will not recur the next time a narrow-rpm tail link is legitimately (or
by the race the sibling file describes) turned away mid-chain.
