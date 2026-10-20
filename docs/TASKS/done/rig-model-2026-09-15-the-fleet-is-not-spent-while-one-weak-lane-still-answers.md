---
id: rig-model-2026-09-15-the-fleet-is-not-spent-while-one-weak-lane-still-answers
project: free-llm
source: measurement
severity: major
evidence:
  - "Measured live on the gateway (LXC 104) at 18:49 UTC+3 on 2026-09-15, from `model-guard`'s own sweep:
    `code dead 75.0s timed out`, `review dead 30.2s Remote end closed connection`, `reasoning dead 75.1s
    timed out`, `plan ok 3.7s openrouter/inclusionai/ling-3.0-flash-vl:free tool call`. Three of the four
    agent lanes are dead. `guard.json` at that moment: `usable_lanes: ['plan']`, `recommended_lane: plan`,
    `recommended_unfit: false`, **`paused_until: 0`** - the fleet is not considered spent, and no hold is
    written, because one lane still answers."
  - "That one lane is the weakest thing in the fleet, and the rig had already proved it unfit that same
    day: `ling-3.0-flash-sante` was added to `agent_unfit` in `providers.yaml` after room a82e6190
    (pie-js-16) burned its entire 300-iteration budget on it with 51 file_editor calls, 25 of them
    completely malformed and zero successful edits (rig-model-2026-09-15-the-only-lane-standing-was-never-
    in-agent-unfit, done/). The safety net that flag exists to trigger - `recommended_unfit`, which makes
    `canvas-lane-follow` write the hold file - still did not fire afterward, because OpenRouter's free band
    had rotated the head to a sibling id (`ling-3.0-flash-vl`) that carries no measurement of its own."
  - "So the current logic has two independent ways to decide the fleet is fine when it is not: (a)
    `paused_until` keys off whether *any* lane answers, not whether the lanes that matter answer, and (b)
    `recommended_unfit` keys off an exact model id in a curated deny-list, which a provider can sidestep
    for free by rotating its free-band head to a new id - measured happening within the same hour."
  - "Downstream, both failure modes cost real work rather than being noticed: three of pie-js-16's rooms
    died in a row during exactly this condition, and each was dispatched *because* dispatch was never
    held - `dispatch_task()`'s own first check reads the hold file, which was never written."
acceptance: "the fleet counts as spent - `paused_until` set, the hold file written, dispatch refused - when
  the lanes that actually carry agent work are unusable, even if a lane outside that set still answers;
  and `recommended_unfit` is not defeatable by a provider rotating a free-band head to an unmeasured
  sibling id (an unmeasured head on a lane that is the *only* one standing should be treated as unproven
  rather than as fit, or the deny-list should match a family rather than an exact id - either resolution
  is acceptable if it is measured, not assumed). Proven by reproducing the 2026-09-15 18:49 state -
  three agent lanes dead, one weak lane answering - and showing dispatch is now held rather than allowed."
generated_by: measurement
proposed_on: 2026-09-15
---

# One lane answering is not the same as the fleet working

`model-guard`'s pause exists so nobody starts a room that will burn its iterations on 429s. It fires when
nothing is usable. The measured state on 2026-09-15 was three of four agent lanes dead and the fourth
served by a model the rig had, hours earlier, formally recorded as unable to carry an agent loop — and the
pause did not fire, because "nothing usable" was read literally.

Two separate holes produced that:

**The count, not the capability.** `usable_lanes` had one entry, so the fleet was not spent. But `code`,
`review` and `reasoning` are what agent rooms actually run on; `plan` answering does not make a refactor
task possible. The condition worth pausing on is "the lanes that carry work are gone", not "every lane is
gone".

**An exact model id as the unit of unfitness.** `agent_unfit` names `ling-3.0-flash-sante`. OpenRouter's
free band moved the head behind `plan` to `ling-3.0-flash-vl` within the same hour, and the entry stopped
matching. A curated list of exact ids is the right shape for "this specific model is bad" but the wrong
shape for a provider that renames its free tier as a matter of routine — and the rig already has the
evidence that it does.

## Why this is worth fixing rather than watching

The two holes compose: the fleet is "fine" because one lane answers, and that lane is "fit" because its id
changed. Dispatch stays open, rooms get created, and each one burns a full iteration budget discovering
what `model-guard` already measured. Three rooms went that way on the day this was written, on the owner's
own highest-priority task.

## What "the lanes that actually carry agent work" turned out to mean

Before changing `paused_until`, I checked whether the live agent-lane set is narrower than `code`/`review`/
`reasoning`/`plan` - the task's own acceptance line hedges with "check the current live set". It is not:
`canvas-lane-follow` (`devtools-stacks/host-scripts/canvas-lane-follow`) points every room-dispatch profile
(`default`/`backend`/`frontend`/`lite`) at whichever lane `model-guard` recommends, with no special case for
`plan`; `model-guard`'s own `LANES = ("code", "review", "reasoning", "plan")` docstring says `plan` "belongs
here and not in some reference role"; and the live `guard.json` at the time of this fix showed `plan`
carrying real room traffic ("2 live calls, 0 failed"), the same as `code`/`reasoning`. `docs/TASKS/done/
rig-model-02-agents-on-plan-lane.md` documents days of production room work on `plan`. So "plan answering
does not make a refactor task possible" is not a property of the `plan` role - it was a property of the one
model that happened to be behind it that hour. The real distinction the acceptance line needs is not "which
lane" but "is the head that answered proven to give up" - which `model-guard` already computes, via
`agent_unfit`, for the single recommended lane (`recommended_unfit`). This fix applies that same,
already-measured signal to the pause decision.

## The fix

`devtools-stacks/litellm/model-guard`:

* Added `fit_usable(rows)`: `usable(rows)` filtered to drop any lane whose head is in `agent_unfit`. A lane
  led by an `agent_unfit` model still answers every probe - `usable(rows)` still reports it honestly - but
  it cannot carry a room, which is exactly the condition `agent_unfit` exists to name.
* Changed the final "nothing usable" gate in `main()` from `if not usable(rows)` to `if not fit_usable(rows)`.
  When it fires, `best_lane(rows)` and the unfit lanes are computed and passed through, so `recommended_lane`
  and `recommended_unfit` stay honest (the recommended lane is still named, `recommended_unfit` is now
  correctly `true`) while `paused_until` is now set and a hold is written.
* Left the 429-check and floor-lowering gates (`only_quota`, the floor-step block) keyed on plain
  `usable(rows)`, unchanged - those are levers with real side effects (a quality-floor edit and a proxy
  restart) that the acceptance line does not ask for, and widening them was out of scope for this pass.

`devtools-stacks/litellm/providers.yaml` / `rig/.agent-unfit-ling-family.py` (idempotent, YAML-validated
before write, `.bak-ling-family` backup, mode preserved): renamed the `agent_unfit` entry from the exact id
`ling-3.0-flash-sante` to the family root `ling-3.0-flash`. `agent_unfit` is already matched by substring
everywhere it is read (`rig/.agent-unfit.py`'s own docstring: "substrings of model ids"), so this is not a
new matching rule - it is the existing mechanism given the correctly-scoped key. Measured, not assumed:
`config.yaml` still names `ling-3.0-flash-sante:free` for `plan`, but OpenRouter's own response reports
`ling-3.0-flash-vl:free` served it (this task's own evidence), and `ling-3.0-flash-fin:free` was separately
seen serving `code` in `rig-model-02`'s 2026-09-13 close notes - three ids behind one lane inside a week, all
sharing the `ling-3.0-flash` root and none of the other three `agent_unfit` entries. Considered and rejected:
treating an "unmeasured" head on the sole lane standing as unproven - the rig has no per-id record of
"completed a real room" (only `agent_unfit` itself, populated after the fact), and `ling-3.0-flash-vl`
already had passing tool-call probe records in `bench-big.json` from 2026-09-13, so "unmeasured" could not be
defined from existing data without either being vacuous (everything not yet in `agent_unfit` is "unmeasured")
or inventing a new tracked signal - a larger, separate change.

## Verification

No live ssh access to the gateway (192.168.1.162) or devtools host (192.168.1.232) from this sandboxed
session (TCP 22 reachable, no authorized key) - verified instead against this repo's tracked mirror of the
live files (`providers.yaml`, `model-catalog.json`, `bench-big.json`), whose content matches this task's own
quoted live evidence verbatim.

* `ast.parse` on `model-guard` after the edit: clean. `yaml.safe_load` round-trip on the patched
  `providers.yaml`: clean, and the diff touches only the one `agent_unfit` entry (`git diff --stat`: 1 file,
  +7/-3).
* Regression check: with all four lanes `ok` and none `agent_unfit`, `fit_usable(rows) == usable(rows) ==`
  all four lanes (unchanged). With all four lanes `dead`, both are `[]` (unchanged).
* Reproduced the 2026-09-15 18:49 state directly (`code`/`review`/`reasoning` `dead`, `plan` `ok` served by
  `openrouter/inclusionai/ling-3.0-flash-vl:free`) against the patched `model-guard` and the patched
  `providers.yaml`:
  * Before either fix: `lane_is_unfit(rows, "plan")` is `False` (`ling-3.0-flash-sante` is not a substring of
    the `-vl` id) and `usable(rows) == ["plan"]` keeps `paused_until` at `0`.
  * After both fixes: `lane_is_unfit(rows, "plan")` is `True`, `fit_usable(rows) == []`, and a full
    `write_state()` run produces `usable_lanes: ["plan"]`, `recommended_lane: "plan"`,
    `recommended_unfit: true`, `paused_until: 1789516800` (the next UTC reset), with a `paused_reason`
    naming all four lanes. `canvas-lane-follow` writes its hold file on either `paused_until` or
    `recommended_unfit`, and `dispatch_task()`'s first line checks that file - so a new dispatch is now
    refused in this exact reproduction, matching the acceptance line.

Not verified live because it could not be: that a real gateway restart (`model-guard`'s `replan()`/`settle()`
path) still completes cleanly with this change, and that `canvas-lane-follow` on 109 actually observes the
new `paused_until` on its next pass. Both are unchanged code paths (this fix only changes which boolean gates
the existing pause branch), but a person should watch one real `model-guard` sweep after deploy.
