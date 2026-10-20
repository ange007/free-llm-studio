---
severity: minor
priority: P2
estimate_h: 3
triage: "provider-state has no `marked_at`/`last_error_at`; provider-discover:631 writes only on success (2026-10-13)"
---

# providers-state.json cannot say how old a failing mark is, or that discovery already listed nothing

Found by the /providers card audit of 2026-10-05 (panel side fixed in the same turn, with fallbacks). The panel can only work around two
facts the gateway does not publish.

## 1. No time per provider

`provider-state` writes ONE `written` for the whole file and rewrites it every cycle (about every 2 minutes). A provider with
`state: failing` and `calls: 0` is a single probe (`probe()` in `provider-state`), but nothing in the row says when that probe ran or
whether it is the same failure as an hour ago. The panel used the age of the file (`providers.py` `state_age_h`), which is always
fresh, so its stale-mark rule never fired: OpenCode Zen read «не працює: HTTP 503» under «Потребує тебе» with 0 calls.

Panel fallback shipped: a failing mark with no call behind it (and no refused key) reads `probe_only`, waiting, nothing asked of the owner.
That loses nothing for a refused key (401/403 stay failures) but it also cannot tell "probe failed once" from "probe has failed for a day".

Ask of `provider-state` (litellm/, not touched here): per provider, `marked_at` (epoch of the last state CHANGE, kept from the previous
file when the state is unchanged) and `last_error_at` (when `last_error` was last seen), and `mark: "probe" | "calls"`. The panel then
restores an age rule: a probe mark older than a few hours with no call since is `stale_mark`.

## 2. No record that discovery came back empty

`provider-discover --write` writes `discovered[basket]` only on success; "the endpoint lists no models" or "every model it lists needs
paid requests" leaves no trace in `model-catalog.json` (`errors` is for the catalogue listers, empty here). SambaNova (enabled, key, 0
models) therefore read «натисни зберегти» though discovery had run and listed nothing.

Panel fallback shipped: the newest apply result for the provider carries a `discovery: ...` line and the catalogue is still empty, so
`discovery_empty` (waiting) instead of `press_save`. That is a text prefix of `provider-apply`'s own `did` line, and it only exists while a
result file survives in the 40 newest.

Ask of `provider-discover`: on a failed or empty listing, write `discovered[basket] = {"at": ..., "count": 0, "error": "<why>"}` (or
`errors[basket]`), so the panel can read it from the catalogue and stop depending on result files.

## Acceptance
- `providers-state.json` rows carry `marked_at` and `mark`; `model-catalog.json` carries an empty-discovery record per basket.
- The panel reads them (`provider_state.py`), keeps the fallbacks only for files that predate the fields, and a test per field.
