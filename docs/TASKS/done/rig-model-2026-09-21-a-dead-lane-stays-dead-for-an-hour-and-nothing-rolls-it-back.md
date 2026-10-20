---
id: rig-model-2026-09-21-a-dead-lane-stays-dead-for-an-hour-and-nothing-rolls-it-back
project: free-llm
source: measurement
severity: major
evidence:
  - "two reviewer rooms died on 2026-09-21 with
    `litellm.BadRequestError: Invalid model name passed in model=review`. `LiteLLM_SpendLogs` holds four
    such calls - 16:55:05, 17:05:09, 17:15:26, 17:25:38 UTC (19:55-20:25 EEST) - every one carrying key
    alias `oh-telegram-1785886085`, whose `models` column is empty (= every model group). Not a permission"
  - "the same refusal the same day for `code` (19:04:30), `reasoning` (19:22:24, 20:07:24), `ministral8`
    (19:34:53), `ministral` (19:35:40), `fast` (19:38:12) - `journalctl -u litellm`, EEST"
  - "**the file and the running proxy disagreed.** `litellm-snapshot` committed `/etc/litellm/config.yaml`
    at 20:02:24 and 20:33:24 EEST and both commits hold every lane including `review`; the proxy refused
    `review` at 20:05:09 and 20:25:38 between them, on the same PID (94161) it had had since 19:28:26.
    `model-plan`'s own `install_atomically` docstring names the mechanism, measured earlier on this rig:
    *the proxy's scheduled `_update_llm_router` re-reads this file while it is running, and its
    `_delete_deployment` pass then removes every deployment the read did not mention*. A config that omits
    a lane is therefore applied to the live router within seconds and **without a restart** - and putting
    the lane back in the file does not put it back in the router, which needs one"
  - "`litellm-reload` then withheld that restart for 63 minutes. Journal: `model-repair` wrote a repaired
    config at 19:34:31 and 19:37:25 EEST and each `litellm-reload` answered
    `a room is working - deferring the restart 600s`; so did the callbacks at 19:45:14, 20:08:24 and
    20:28:21; the restart landed at 20:38:37 with
    `a room has been working for 63 min and the restart has waited long enough - applying now`. The four
    dead `review` calls all fall inside that window"
  - "the deferral did not even protect the rooms it cost. `litellm-reload.a_room_is_working()` counts
    spend-log rows whose `metadata->>'user_api_key_alias' LIKE 'room-%'`; the bridge's rooms carry
    `oh-telegram-<n>` (all four dead calls above). So the room that is dying is not the room the deferral
    is waiting for"
  - "`model-repair` - the one tool that rolls a bad config back - cannot act on this. Its `proxy_fault()`
    classifies `invalid model name` as *the proxy not having read the config yet*, so at 19:38:12 it
    printed `reasoning BAD 0.0s Invalid model name` and then
    `not a regression: the proxy did not answer, so reasoning was not asked`, for `reasoning` and for
    `fast`, and took the `regressed` branch for neither. `shutil.copy2(SNAPSHOT, CONFIG)` never ran"
  - "`opencode-go` is denied on measured evidence and still leads lanes. `/etc/litellm/providers.yaml`
    line 327: `opencode-go route: 100% failure on 6 of the last 8 measured days (2026-09-07..2026-09-14),
    all throttled or failed` for `minimax-m3`, plus `kimi-k3`, `qwen3.8-max`, `grok-4.5` denied on the
    same provider. Yet on 2026-09-21 the `review` group's only two deployments were both
    `https://opencode.ai/zen/go/v1`, and `policy-drift` reports `denied minimax-m3 is still routed as
    reasoning-paid-value` on every run. `model-plan` skips a deny that carries `tiers:` when it prunes
    `model_list` (\"about lanes, not about existence\") while `policy-drift` counts the same deny as
    violated - the two tools read the same rule differently"
acceptance: "for each of the three items below, a demonstration rather than a claim.
  (1) a config that puts a lane back is applied to the running proxy within one deferral window, or the
  deferral is not taken when the reason for the restart is a repair: shown by writing a config that
  restores a lane and timing how long `/v1/models` takes to list it.
  (2) `litellm-reload` counts the bridge's rooms as rooms, or stops claiming to wait for them: shown by
  `a_room_is_working()` returning True during a live `oh-telegram-*` room.
  (3) an owner's decision, written down, on whether `opencode-go` may lead an agent lane at all given the
  measured 100% failure - and if it may not, `model-plan` and `policy-drift` agreeing on what a
  `tiers:`-scoped deny means."
generated_by: analysis
---
# A dead lane stays dead for an hour, and nothing rolls it back

## What is already fixed

The half of this that needed no decision is done and installed
(`rig/.lane-never-empty.py`, commit on `main`): **`model-plan` now refuses to write a config in which a
lane the live config serves would have no deployment at all.** It says so, notifies, exits 1, and leaves
the previous config live; `policy-drift` can now see a lane with zero deployments, which by construction it
never could before, because every check it made walked the deployments the config holds.

That closes the door this incident came through. What follows is what it does not close, and each item
needs a judgement the owner has to make.

## 1. A repair that is written and not applied

The proxy applies a *bad* config in seconds, on its own re-read timer, without a restart. It applies a
*good* one only at a restart, because the re-read deletes and does not add. `litellm-reload` will hold that
restart for up to `RELOAD_DEFER_MAX_SECONDS` (3600) while it believes a room is working — and on
2026-09-21 it held it for 63 minutes while the rooms it was protecting were the ones dying.

The deferral was written for a real harm (`room 86ba2a06 errored one second after Stopped`, its own
comment), so removing it is not obviously right. The narrow fix is to distinguish *a restart that changes
the routing* from *a restart that restores a lane*: the second should never wait. `model-repair` already
passes its reason (`model-repair: review was re-planned`), so the information is there; nothing reads it.

**Recommendation:** `litellm-reload` skips the deferral when the reason names a repair, or when
`policy-drift` on the new file reports a lane the running proxy does not serve.

## 2. The deferral waits for rooms that are not the rooms

`a_room_is_working()` matches key aliases `LIKE 'room-%'`. Every room that died in this incident carried
`oh-telegram-1785886085`. The predicate is therefore both too narrow (it misses the bridge's rooms) and, in
this incident, exactly inverted in effect: it delayed the repair those rooms needed.

**Recommendation:** match the aliases the bridge actually issues as well, and decide deliberately whether
"a room is working" should still defer a restart whose reason is a repair (see 1).

## 3. `opencode-go`: paid for, denied on evidence, still leading lanes

This is the item only the owner can settle.

* `providers.yaml` has `paid: opencode-go: true` and `flat_rate_providers: [opencode-go]`; `model-plan`
  adds every `paid: true` provider to the planning set (`enabled |= paid_providers`). That is deliberate:
  `enabled` is the panel's list of *free* baskets, and `opencode-go` is a subscription. Nothing is wrong
  there, and `policy-drift` has been corrected to read it the same way.
* But four models on that provider are denied with measured evidence, including one at 100% failure over
  six of eight days, and the lanes are still led by it: on 2026-09-21 both `review` deployments and both
  `reasoning` heads were `opencode.ai/zen/go/v1`.
* And the two tools disagree about what those denies mean. `model-plan` keeps a deployment whose deny
  carries `tiers:` (its comment: *a deny scoped to particular tiers is a statement about lanes, not about
  the model existing*) and enforces the scope at selection time; `policy-drift` reports the same
  deployment as a live violation. One of the two is wrong and it is not obvious which.

**Recommendation:** decide whether a provider measured at 100% failure may head an agent lane at all. If
not, the mechanical half is a `paused:` entry for `opencode-go` with a `retry_after` — the planner already
honours that, and `review` would fall to its nim twin (`nvidia_nim/z-ai/glm-5.3-flash`, measured 99-100%
reliable on the same day). If it may, then the deny semantics need to be one rule written once and read by
both tools, rather than two readings of the same YAML.

## Done 2026-09-21: items 1 and 2

Both recommendations above were implemented the same evening (`rig/.deferring-a-repair-is-backwards.py`,
committed to `litellm-reload`):

* the deferral now asks the **running proxy's own `/v1/models`** whether every lane the config file names
  is actually served, before deciding to wait - not the reason text a caller passed. A lane missing from
  that answer restarts immediately, said so, and the previous deferral state is not consulted;
* `a_room_is_working()` now matches `oh-telegram%` aliases alongside `room-%`.

Proven against the live installed script by forcing both branches: a broken-router state with a room
"working" no longer defers (`would defer? False`); an ordinary healthy-router state with a room working
still defers exactly as before (`would defer? True`) - so routine churn (a daily cap pruning one model)
keeps the protection this was built for, and only the fault condition bypasses it.

Item 3 (`opencode-go`) is still the owner's call. Item 4 is still the bridge's, filed separately.

## 4. For the bridge (not this repo's file to change)

A room that receives `ProxyModelNotFoundError` dies permanently on the first one, while other transient
classes on this rig are retried. Given that a lane can be absent from the running router for as long as a
restart is deferred, this class is transient in exactly the same sense. The change belongs in
`/opt/stacks/oh-telegram/bridge.py`, which another agent owns; it is filed as
`rig-bridge-2026-09-21-a-room-dies-permanently-on-the-first-proxymodelnotfounderror.md`.

## Closed 2026-10-13 (triage): done

Evidence: Items 1-2 shipped (task Done section), `DEFER_MAX` litellm-reload:280 = 150 s; item 3 stale (providers.yaml:433-448)
