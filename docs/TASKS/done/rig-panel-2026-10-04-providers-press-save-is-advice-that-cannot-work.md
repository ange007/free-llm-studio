---
severity: moderate
---

# /providers tells the owner "press Save" where Save cannot help

The owner asked on 2026-10-04 why Copilot and OpenCode say «потребує тебе, натисни зберегти».

`rigcore/panel/provider_state.py` rule 4 says: a key or login is present and 0 models are in the catalogue, so the chip is `needs` with `press_save`. Live `/api/dash/providers` on 2026-10-04 shows three rows on this rule, and in none of them does Save change anything:

| provider | what is really true |
|---|---|
| github_copilot | It is signed in, in `enabled` and `free_providers`. But `provider-discover` has no Copilot path at all (no match for `copilot` in it), so `model-catalog.json` has 0 Copilot models. Save runs apply and discover, which add nothing. It has been this way since 2026-09-15. |
| opencode (`opencode-go`) | It is a paid flat-rate subscription, deliberately off: `paid: false`, excluded from lanes for 0% reliability (providers.yaml), and managed by `opencode-usage`. It is off by choice, not waiting on the owner. |
| sambanova | It has a key and is in `free_providers`, but not in `enabled`. Save might enable it. Prove it, or word it as "off - switch it on". |

The other `needs_you` rows on the same day were these:
- `failing` with 0 calls in the window: cloudflare, cohere and groq. The chip reads "gave up" on the gateway's health state. Check that the state is current and not a stale mark. If it is stale, show "no traffic", not "gave up".
- nvidia_nim `degraded`, 2761 of 5192 failed. This is real: NIM 429s. See `docs/research/2026-10-04-gateway-no-stall-design.md`.

## Acceptance
- The `needs` chip and `needs_you` are set only when an owner action exists that would change the state. Each `needs` reason names that action, and a tier-2 test shows the action works for the case.
- New reason codes, each worded in Ukrainian in the page dictionary:
  - `not_supported`: signed in, but the rig cannot list its models yet. Link a task.
  - `off_by_choice`: paid or excluded, with the reason from providers.yaml.
  - `disabled`: has a key, not enabled, with a "switch on" action.
- A `failing` state older than the health window, with 0 calls in it, reads as `no_traffic` or `stale`, not `gaveup`.
- A unit test for each live row above, built from its live-shaped record.
- File the Copilot discovery (list its models through the signed-in token) as its own task, only if Copilot's free tier is worth routing. Check its monthly quota (providers.yaml: `github_copilot: 3` / `6`) first.

## Status 2026-10-04 (rig-model-2026-10-04-github-copilot-last-hope)
Done, in `rigcore/panel/provider_state.py`, `providers.py` and `pages/providers.html`, with unit tests built from the three live rows:
- `needs` + `press_save` only when Save would really add models: the provider is enabled and discovery can list it (`listable`, from the registry's class or its `discover` field). Copilot got a discovery path (`provider-discover`), so for it Save is now true.
- `off_by_choice` (OpenCode: a flat-rate subscription; any paid provider not in `free_providers`) and `disabled` (a free provider with a key that is not in `enabled`), both quiet chips, `needs_you` false, worded in Ukrainian and English.
- `not_supported`: enabled, but nothing in the rig can list its models.
- Copilot's plan and the calls left this month after the owner's reserve are on the card, and `quota_spent` says "until <date>".

Still open here: the `failing`-with-0-calls rows (cloudflare, cohere, groq) read as `gaveup` and nobody has checked whether the mark is stale; and the acceptance asks for a tier-2 test that Save really works for each `needs` case.

## Status 2026-10-04, panel batch 5

The rest is done.

- The gateway's `failing` with no call behind it is `provider-state`'s own probe, written at `written` of `providers-state.json`. Measured on 109: the file is
  rewritten every few minutes, and only cohere was failing then (`HTTP 429 - You are using a Trial key, which is limited to 1000 API calls / month`: real,
  not stale). cloudflare and groq had recovered by the time of the measure. So the rule is on the age: `provider_state` reads `state_age_h`
  (`providers.py` takes it from `written`); a failing mark with no calls older than `STALE_H` (6 h) is `stale_mark` (waiting, nothing asked of the owner), a fresh
  one stays `gaveup` with its error, and `HTTP 403 ... plan` is `plan_refused`, said plainly («акаунт відмовляє, це недоступно на його плані»).
- `tests/tier2/test_panel_batch_5_api.py`: for every provider the page says Save will list (`press_save`), the request Save writes is accepted and
  `provider-discover` reaches its network step (not a structural refusal); for every `disabled` provider, Save's `apply` is what puts it into `enabled`.
- Unit tests built from the three live rows: `tests/test_panel_batch_5.py`.

## Closed 2026-10-13 (triage): done

Evidence: provider_state._empty_catalogue_reason; its own Status sections say done; tests/test_panel_batch_5.py
