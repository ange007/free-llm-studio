---
id: rig-overseer-2026-09-12-audit-deployment-keys-after-21-authentication-faults-in-24h
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "FAULTS THAT NEVER LEFT THE PROXY: 37 today... HTTPException 401 18, KeyNotFoundError 401 3"
  - "Re-checked live, 2026-09-15 ~19:40 UTC, `/etc/litellm/health.json`'s `client_faults`: 'day' (24h) =
    338 total, reasons `HTTPException 401`: 73, `KeyNotFoundError 401`: 46, `RouterRateLimitErrorBasic`:
    60, `Exception`: 159. The 401-class total is now 119 (up from 21 on 2026-09-12), so the underlying
    symptom this file named has not gone away and is worse, not better - this file's numbers are stale but
    its concern is still live."
acceptance: "401 faults drop below 5/day after key rotation and config validation."
generated_by: rig-overseer
proposed_on: 2026-09-12
---

# Audit deployment keys after 21 authentication faults in 24h

401 errors (18 HTTPException + 3 KeyNotFoundError) account for 57% of all proxy faults, indicating expired or misconfigured API keys across multiple deployments.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-09-12; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## 2026-09-15 triage note - overlaps in-flight work, not investigated further here

This is the same symptom (401/auth faults dominating the proxy's own fault log) as
`docs/TASKS/proposed/rig-overseer-2026-09-14-investigate-authentication-failures-dominating-proxy-faults.md`,
which is explicitly claimed by another agent working in parallel right now. Re-checking live numbers above
only to confirm the symptom is still real and current (119 401-class faults in the last 24h, not the 21
this file was written from) - no root-cause investigation was done here to avoid duplicating or colliding
with that agent's work. Left in `proposed/`; whoever closes the 2026-09-14 file should fold this one's
numbers in or close both together, since they are almost certainly the same underlying cause measured on
different days.

---

# Closed 2026-09-15 ~21:07 UTC — the hypothesis was wrong, and both real causes are now named

## Re-verified live, not assumed

`model-plan --check` on the gateway (104), run fresh for this closing: `keys: 7 name(s) asked for by the
config, 7 in /etc/litellm/.env, 0 missing`. There has never been a missing or expired *provider* deployment
key behind this file's numbers - tonight's full investigation traced every 401-class fault to two causes
internal to this rig, neither one a provider credential. "Audit deployment keys" is not a fix for what is
actually happening.

`health.json`'s `client_faults.reasons` right now: `HTTPException 401`: 61, `KeyNotFoundError 401`: 41 -
102 of a 292-fault day. Still above the 5/day this file's acceptance asked for, and will stay there until
the fix below is deployed - so the acceptance as literally written is not met, and is not being claimed
here.

## Where the 401s actually come from

- **`HTTPException 401` (61/day) and the keyless share of `Exception`** - one container, `agent-canvas`
  (OpenHands v1.46.0), builds throwaway `LLM` objects inside `_candidate_vision_profiles()` with no API key
  or with its own at-rest Fernet ciphertext, and every construction fires a `GET /v1/model/info` probe.
  Root-caused and reproduced on demand: a 20-minute empty pre-window, then one call producing exactly 12
  ciphertext 401s and 8 keyless ones, matching the day's totals. Fix designed, not yet deployed - it needs
  `agent-canvas` recreated with a bind-mounted patch while real rooms are running, which is a maintenance
  window, not a misconfiguration to correct blind. Tracked in
  `docs/TASKS/proposed/rig-canvas-2026-09-15-the-canvas-model-info-probe-fails-254-times-a-day-and-says-
  nothing.md`.
- **`KeyNotFoundError 401` (41/day)** - the room-key sweep deleting a room's virtual key while the room was
  still calling with it. Diagnosed and fixed:
  `docs/TASKS/done/rig-canvas-2026-09-15-a-room-key-is-deleted-while-the-room-is-still-using-it.md`
  (refetch-before-reap at 15:40 UTC, `REAP_MIN_AGE` grace deployed at 19:47 UTC). Re-ran that task's own
  acceptance query myself against `LiteLLM_SpendLogs`, scoped to `startTime > '2026-09-15 19:47:00'`: zero
  key hashes with a successful row followed by a `KeyNotFoundError` row in the ~80 minutes since. The 41
  still in the rolling-24h window are hours predating the fix, not a new occurrence.

## Verdict

Not closed as "essentially done" - 401s have not dropped below 5/day and no key was rotated, because no
provider key was ever the problem. Closed instead because the symptom this file measured is now fully
attributed: one cause is fixed and verified live, the other has a designed fix waiting on a maintenance
window and is tracked in its own file. Reopening this file a third time on the same digest would not add
anything the two files above do not already say more precisely. Folded together with
`rig-overseer-2026-09-14-investigate-authentication-failures-dominating-proxy-faults.md`, closed alongside
this one for the same reason.
