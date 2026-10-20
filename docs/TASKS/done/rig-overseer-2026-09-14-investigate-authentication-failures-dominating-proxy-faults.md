---
id: rig-overseer-2026-09-14-investigate-authentication-failures-dominating-proxy-faults
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "HTTPException 401 143"
  - "KeyNotFoundError 401 23"
  - "302 today, 64 in the window"
acceptance: "A task file documents which provider keys are failing and a rotation/validation check is added to the deploy pipeline."
generated_by: rig-overseer
proposed_on: 2026-09-14
---

# Investigate authentication failures dominating proxy faults

166 of 302 faults today (55%) are 401 errors (HTTPException 401: 143, KeyNotFoundError 401: 23). These fail before a deployment is chosen, so the model guard cannot route around them. This points to expired, rotated, or misconfigured API keys across multiple providers.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-09-14; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

---

# Closed 2026-09-15 ~21:07 UTC — same symptom as the 2026-09-12 file, and the real causes are named

## The premise this file wrote from does not hold

"Expired, rotated, or misconfigured API keys across multiple providers" was a guess from a digest, not a
measurement. Checked fresh tonight: `model-plan --check` on the gateway (104) reads `keys: 7 name(s) asked
for by the config, 7 in /etc/litellm/.env, 0 missing`. Every provider credential this rig configures is
present and has been throughout tonight's investigation. Nothing that failed with a 401 today was a
deployment key.

## What the 401s actually are, measured live

`health.json`'s `client_faults.reasons` right now: `HTTPException 401`: 61, `KeyNotFoundError 401`: 41 -
still real, still not the "rotation/validation check in the deploy pipeline" this file's acceptance asked
for, because there is nothing to validate at deploy time - both causes are runtime behaviour, not
configuration:

- **`HTTPException 401` (61/day), and the keyless share of the day's `Exception` count** - the
  `agent-canvas` container (OpenHands v1.46.0) constructs throwaway `LLM` objects inside its own
  `_candidate_vision_profiles()` with no API key, or with its own at-rest Fernet ciphertext, and every
  construction fires a `GET /v1/model/info` probe against the gateway. Reproduced on demand: a 20-minute
  empty pre-window, then one call producing exactly 12 ciphertext 401s and 8 keyless ones - the same shape
  as the day's own totals. A fix is designed (refuse to send a credential that cannot be a virtual key) but
  not deployed - it needs `agent-canvas` recreated with a bind-mounted patch while real rooms are running,
  correctly left for a maintenance window in
  `docs/TASKS/proposed/rig-canvas-2026-09-15-the-canvas-model-info-probe-fails-254-times-a-day-and-says-
  nothing.md`.
- **`KeyNotFoundError 401` (41/day)** - the room-key sweep deleting a room's own virtual key while the room
  was still calling with it, in the worst case 14.5 hours before anything noticed. Diagnosed and fixed in
  `docs/TASKS/done/rig-canvas-2026-09-15-a-room-key-is-deleted-while-the-room-is-still-using-it.md`
  (refetch-before-reap at 15:40 UTC, `REAP_MIN_AGE` grace deployed at 19:47 UTC). Re-ran that task's own
  acceptance query against `LiteLLM_SpendLogs` myself, scoped to `startTime > '2026-09-15 19:47:00'`: zero
  key hashes with a successful row followed by a `KeyNotFoundError` row in the roughly 80 minutes since -
  the 41 still counted in the rolling 24h window are hours predating the fix, not a recurrence.

## Verdict

Not closed as "essentially done" against its own acceptance - no rotation/validation check was added to
any deploy pipeline, because the failures are not a deploy-time problem. Closed because the symptom is now
fully attributed and one of its two causes is fixed and verified live, the other diagnosed with a designed
fix pending a maintenance window and tracked in its own file. This is the same underlying pattern as
`rig-overseer-2026-09-12-audit-deployment-keys-after-21-authentication-faults-in-24h.md`, closed alongside
this one for the same reason rather than duplicating the same digest a third time.
