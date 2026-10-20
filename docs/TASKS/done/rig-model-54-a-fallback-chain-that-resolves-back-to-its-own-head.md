---
id: rig-model-54-a-fallback-chain-that-resolves-back-to-its-own-head
project: free-llm
source: measurement
severity: major
evidence:
  - "Found by an independent review agent auditing the gateway (LXC 104), verified against the live
    /etc/litellm/config.yaml (written 2026-09-13 20:06) and the installed litellm 1.99.0 source."
  - "model-plan's alias_stale_links() adds a `model_group_alias` entry `<lane>-fbN -> <lane>` for every
    fallback slot the current plan did not fill with a real deployment, so a caller asking for the empty
    slot still finds something. It adds these but never removes one once a later re-plan fills that slot
    with a real deployment again - chains are renumbered on every pause/deny, so old alias entries
    accumulate rather than getting cleaned up."
  - "Live config.yaml right now has 18 names that are simultaneously a real model_list group AND a
    model_group_alias key: code-fb2..5, plan-fb2..5, review-fb2..5, reasoning-fb1..6 - the entire tail of
    four lanes. litellm 1.99.0's router applies _get_model_from_alias() before it looks at real
    deployments (router.py::_common_checks_available_deployment, router_utils/common_utils.py::
    resolve_model_group_alias is a bare dict lookup with no check for whether the name is also real) -
    the code comment in alias_stale_links() claiming aliases are 'only consulted when the name is not a
    real group' does not match this version's behaviour. Reproduced offline against the installed
    router: a lane with both a real fb1 deployment and an alias entry for it resolves every request for
    fb1 back to the lane's own head deployment."
  - "Net effect: when reasoning (for example) is rate-limited and falls back through its chain, every one
    of the six hops that still carries a stale alias resolves back to reasoning itself and hits the same
    cooled-down deployments - the fallback chain exists in the file and does nothing for those hops.
    fast and bulk are not affected (no alias/group overlap currently). prune_chain_links() cannot catch
    this either: resolvable_names() counts alias keys as valid targets, so dangling head rows with no
    deployment behind them (code-fb1, plan-fb1, review-fb1) also survive every write undetected."
acceptance: "a lane whose plan places a real deployment at a fallback slot removes that slot's stale
  model_group_alias entry in the same write - proven by forcing a re-plan that fills a previously-aliased
  slot and confirming config.yaml no longer names that slot in both model_list and model_group_alias, and
  that a request to that alias reaches the real deployment rather than looping back to the lane head."
generated_by: measurement
---

# A fallback hop and its own alias cannot both be true

`model-plan`'s `alias_stale_links()` solves one problem (a caller asking for a fallback slot nobody has
filled yet gets *something* rather than a hard 404) by writing a `model_group_alias` entry, and creates a
second one it does not solve: once a later plan actually fills that slot with a real deployment, the old
alias entry is never removed, and on litellm 1.99.0 the alias wins over the real group unconditionally.
Measured live: this is not a rare edge case, it is the current state of every fallback slot behind
`code`, `plan`, `review` and `reasoning` - four of the rig's core lanes have fallback chains that are
present in the config and silently inert.

This directly touches the thing this rig has spent the most effort measuring tonight: RPM, not cost, is
the real constraint (`rig-model-46`, earlier this session), and a fallback chain is exactly the mechanism
meant to survive a rate-limited lane by moving to the next one. If four lanes' chains do nothing, every
rate-limit hit on those lanes is a real failure with no fallback happening, however healthy the file looks.

## What to check before fixing

Read `alias_stale_links()` and `resolvable_names()` in `model-plan` in full. The fix needs to remove a
`model_group_alias` entry the moment the plan places a real deployment at that same name, not merely stop
adding new ones - and `resolvable_names()` needs to stop counting an alias key as proof a name resolves,
so `prune_chain_links()` can see the dangling head rows (`code-fb1`, `plan-fb1`, `review-fb1`) this bug is
currently hiding from it too.

Verify the fix against the real litellm 1.99.0 router behaviour (alias-before-group, per
`router_utils/common_utils.py::resolve_model_group_alias`), not against the comment in the code that
currently describes the wrong version's behaviour - and confirm live, after a forced re-plan, that a
request to a previously-aliased-then-filled slot reaches the real deployment.

## Closed, 2026-09-13

The alias-shadowing bug is real, confirmed against the installed router source before touching anything:
`_common_checks_available_deployment` calls `_get_model_from_alias` and reassigns `model` to the alias
target *before* it looks at real deployments, unconditionally, and its own docstring states the
precedence plainly ("specific deployment > model id > model_group_alias > routing group > model_name >
..."). `alias_stale_links()` in `model-plan` now deletes a lane's `<lane>-fbN` alias entry the moment
that name is a real `model_list` group again, in the same pass that used to only skip re-adding it.
Returns `(added, removed)` instead of a single list; the one caller was updated to report both. Patch
script: `rig/.a-fallback-chain-that-resolves-back-to-its-own-head.py`, idempotent (guards on
`rig-model-54` in the function's own docstring), backs up to `model-plan.bak-fallback-alias-shadowing`
with mode preserved (755 live, 600 on the MEGA-synced mirror). Applied to both.

Verified live: patched `/usr/local/bin/model-plan`, then a normal `model-plan --apply --write` (no
`--tier` - this is how `model-autoroute`'s own weekly timer invokes it) installed a fresh plan.
`config.yaml`'s `model_list` names overlapping `model_group_alias` keys: **18 -> 0**. `litellm.service`
restarted and served real traffic immediately after (`journalctl` shows 200s within a second). Checked
the gateway's own record rather than trusting the client-visible JSON body (which free-tier providers can
override): `LiteLLM_SpendLogs.model_group` for a request naming `code-fb2` now logs verbatim as
`code-fb2` (not rewritten to `code`), resolved to `openai/qwen3.7-max` - `code-fb2`'s own configured
deployment, matching `config.yaml` exactly. Same for `plan-fb2`. Before the fix this would have logged as
`model_group=code` / `model_group=plan`, the alias winning. `code-fb1`, `plan-fb1`, `review-fb1` (still
not real this pass) correctly kept their aliases - the intended safety net for a caller still holding a
pre-renumbering name.

**Not changed, after checking rather than assuming**: `resolvable_names()` counting a
`model_group_alias` key as proof a name resolves. The task's own "what to check" section asked for this
too, framed as hiding dangling head rows (`code-fb1` etc.) from `prune_chain_links()`. Traced instead of
guessed: `Router.async_function_with_fallbacks_common_utils` reads
`original_model_group = kwargs.get("model")` from the caller's own request dict, captured before
`_common_checks_available_deployment` ever rewrites anything for *this* call's deployment selection - the
alias rewrite is local to picking a deployment, not to what the fallback machinery keys on when that call
later fails. A caller naming `code-fb1` directly - the exact scenario `alias_stale_links()` exists for -
is served via the alias, and if that also fails, the fallback row headed `code-fb1` is exactly what the
router consults next. It is reachable, not dead weight; pruning it would reproduce the regression
`rig-model-14` already measured and is the documented reason `resolvable_names()` counts aliases at all.
Left alone.

Also out of scope here, per the boundary already drawn in the assignment: `model-reliability`'s `#`-comment-
inside-`psql -c` syntax error and the mirror's lagging `now()` calls. Not investigated in this pass.
