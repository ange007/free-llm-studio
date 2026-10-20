---
severity: major
priority: P2
estimate_h: 3
triage: "ladder done (lanes.switch_and_verify lanes.py:296); open: proof switch sticks on a started room, skip throttled-head lane; absorbs switch_llm file (2026-10-13)"
---

# Escalation to `strong` never fired in 4 days, and in a 429 storm it would land on the same key

Measured 2026-10-04:
- The bridge has `stronger_tier` / `switch_profile` escalation in `bridge.py`. Three things trigger it:
  - three or more broken tool calls (`escalate_broken_tools`);
  - the loop advice not taking;
  - an early give-up with zero commits.
- `docker logs oh-telegram --since 96h` has 0 escalations.
- The 438 `strong` calls on 10-04 came from the small-model experiment's pinned runs and the `lead` lane, not from escalation.
- Provider overload does not trigger escalation: NIM 429 and router 'No deployments available', 30,986 in 24 h.
- `strong` is NIM-heavy: kimi-k3, glm-5.3, nemotron-ultra and nemotron-nano are all on NIM, and mistral is the only other provider. The room lanes start with glm-5.3 on NIM and have nemotron-120B on NIM. Escalating during a NIM 429 storm would move the room to the same exhausted key.
- The small-model experiment (`docs/research/2026-10-05-small-models-on-concrete-stages.md`) found that `switch_llm` after dispatch never sticks on a started room. If so, escalation may not take effect even when it fires.

## Acceptance
- Prove with a tier-2 test on a scratch room whether a `switch_profile` on a started room changes the model of its next call. If it does not, fix it so it does. The fix lives in `rigcore`, not in new bridge code.
- When escalation picks a target lane, it skips a lane whose head provider is the one currently throttling the room. It reads the gateway's per-key state from the no-stall pacing design (`docs/research/2026-10-04-gateway-no-stall-design.md`) instead of keeping its own copy.
- Provider overload is not a reason to escalate. That is the gateway's pacing job. Escalation stays for model capability failures only, and the bridge logs say which trigger fired.
- Each escalation shows in the panel's attempts list on the task page, with the reason, the model before and the model after.

## Status 2026-10-12 (owner's ladder, `docs/research/2026-10-12-rejected-task-ladder.md`)

Done by the ladder of a rejected task (`rigcore.common.ladder.next_step`, `lanes.rotate_worker`):
- Escalation now fires on evidence: the first counted `changes` verdict moves the next attempt (fix round or heir) from the code lane to `strong`; a rejected strong attempt splits the task into stages; a stage whose ladder ends is parked. The 2026-10-04 reading ("0 escalations in 96 h") came from the old rule of two failed rounds per rung plus the pay-as-you-go rung; both are gone. Provider overload is not a rejection: a `strong` lane that is down keeps the round where it is (`rung strong`, `lane ""`) instead of splitting or spending money.
- The `strong` rung waits as long as that lane needs: the room client's timeout is 1.5 x the slowest measured head (`gateway.lane_timeout`), not the constant 270 s.
- Acceptance 4: each attempt on the task page shows its rung and why (`ladder_state`: rung, lane, why, rejections).

Still open here (kept in this file):
- Acceptance 1: a tier-2 proof on a scratch room that `switch_profile` on a STARTED room changes the model of its next call (the ladder verifies every switch with `switch_and_verify` and falls back to a clean-round heir on the target lane when it does not stick, but the tier-2 proof is not written).
- Acceptance 2: skipping a target lane whose head provider is the one throttling the room, from the gateway's per-key state.

## Merged from rig-canvas-2026-09-22-switch-llm-answers-200-and-does-nothing.md (2026-10-13)

Source closed to `docs/TASKS/rejected/rig-canvas-2026-09-22-switch-llm-answers-200-and-does-nothing.md` (full text preserved there).

The bridge side is done (`lanes.switch_and_verify` reads the model back). What is left from the source is the live switch proof on a started room, which is exactly acceptance 1 of this task.
