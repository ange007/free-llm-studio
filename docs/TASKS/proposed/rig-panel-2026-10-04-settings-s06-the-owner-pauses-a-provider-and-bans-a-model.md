---
id: rig-panel-2026-10-04-settings-s06-the-owner-pauses-a-provider-and-bans-a-model
project: free-llm-studio
source: measurement
severity: moderate
status: proposed
depends_on: [rig-model-2026-10-04-the-panel-shows-paused-providers-with-a-return-time]
evidence:
  - "providers.yaml `paused:` (provider, retry_after) and `deny:` (policy kind never auto-lifts) are written only by
    model-daily-cap, quota-replan, model-refusals, model-guard or by hand (docs/research/2026-09-27-pauses-and-cooldowns.md)."
  - "/providers action kinds today: apply, check, remove, set_base, signin_start, signin_forget. There is no pause
    or deny."
priority: P2
estimate_h: 4
triage: "no pause/deny_model/allow_model in provider-apply. Absorbs deny-list task (2026-10-13)"
---

# The owner pauses a provider until a date, and bans a model, from /providers

## What to do

1. Add `pause` (with `until`, at most 30 days), `resume`, `deny_model` (policy kind, owner-marked) and
   `allow_model` to `provider-apply`. Each is carried by the existing encrypted request with `--check`.
2. Add buttons on the provider card. Each asks for confirmation in one sentence ("провайдер не отримає
   жодного запиту до …").
3. Owner-made entries carry `by: owner`. The tools never lift them, and the owner's resume lifts only
   them.

## Acceptance

- Pausing groq until tomorrow from a phone removes groq from every lane on the next model-plan run.
- "Повернути зараз" puts it back.
- An owner deny survives one `model-daily-cap --recheck` pass.
- The card shows who paused it and until when.

## Merged from rig-panel-2026-09-15-the-deny-list-does-not-say-what-kind-of-ban-each-row-is.md (2026-10-13)

Source closed to `docs/TASKS/rejected/rig-panel-2026-09-15-the-deny-list-does-not-say-what-kind-of-ban-each-row-is.md` (full text preserved there).

Carry-over (verifier, safety requirement): s06 has `allow_model` but its rule is only 'the owner's resume lifts only owner entries'. Add: the apply handler REFUSES to lift a structural, capability or unclassified ban (proven by calling the handler directly), and ALLOWS lifting temporal and policy entries. Each deny row must say which kind of ban it is (structural / capability / temporal / policy / owner).

### Acceptance carried from the source

> A deny-lift action exists on the panel-to-gateway relay: the panel writes a request naming the deny key, `provider-request-carry` carries it to the gateway on its existing schedule, and `provider-apply` applies it through `policy_write()` the same way every other policy edit in that file goes. The apply-side handler reads the entry's own `kind` from the live policy before doing anything and refuses outright unless it is `temporal` or `policy` - proven by calling the handler directly (not through the UI) against a `structural` entry and getting a refusal, and against a real `temporal` and a real `policy` entry on the live gateway and having each actually disappear from `deny:` afterwards, with `providers.yaml` still parsing and the proxy still healthy. The card's own UI reflects the same split rather than one generic 'remove this ban' button: only rows whose `kind` is `temporal` or `policy` offer a lift action at all.
