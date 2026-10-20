---
id: rig-model-2026-09-23-a-repair-pass-restarts-the-gateway-once-per-step
project: free-llm
source: measurement
severity: major
evidence:
  - "Journal of LXC 104, 2026-09-16..23: 87 `model-repair` passes. 48 restarted nothing, and 39 restarted
    `litellm.service` 145 times between them. Restarts per pass: 1 x9, 2 x7, 3 x7, 4 x5, 5 x1, 6 x5, 8 x1,
    9 x2, 10 x2. The 10-restart passes (2026-09-18 00:47 and 21:37) each ran about 21 minutes with all five
    tiers broken."
  - "Why: `main()` handles one broken tier at a time. For each tier it runs `replan(tier)`, then `settle()`
    (`litellm-reload --now`, so a restart), then a probe. If the tier is still dead it runs `pin()`,
    `replan()` and `settle()` again, which is a second restart. `model-plan` also calls `litellm-reload`
    itself, and outside the 180 s MIN_GAP that call restarts on its own. So N broken tiers cost about 2N
    restarts, each one 2-3 minutes after the last."
  - "Each restart now costs p50 87 s of drain (TimeoutStopSec=150 since 2026-09-22 21:05; 6 of 19 stops
    since then were killed at 150 s) plus about 15 s of startup. Nothing listens during that time."
  - "Pins onto 20-a-day models kept the loop going: gemini36 was chosen 13+ times, and the same tier was
    broken again by the next pass (2026-09-17 12:45 -> 14:46, 2026-09-18 04:47 -> 08:49, 12:49 -> 14:49).
    Another agent installed `a-repair-probes-what-cannot-carry-the-lane` on the host at 2026-09-23 03:02
    (MIN_SUBSTITUTE_PER_DAY). That change is not mirrored in the repo yet, so this task leaves
    model-repair alone."
acceptance: "A pass with N broken tiers restarts the proxy at most twice: once after all re-plans and once
  after all pins. Show it with `model-repair --assume-bad` on two tiers, counting
  `Started litellm.service` in the journal. The rollback still judges only a proxy that answered
  (`settle()` returned True)."
generated_by: measurement
proposed_on: 2026-09-23
---

# A repair pass restarts the gateway once per step

The work is batched by phase instead of by tier:

1. Re-plan every broken tier, then call `settle()` once, then probe every tier.
2. Find a substitute for each tier that is still dead, pin them all, re-plan, then call `settle()` once,
   then probe every tier.

For this to work, `model-plan`'s own `litellm-reload --why model-plan` has to wait while model-repair is
in the middle of a phase. The smallest way to do that is in `litellm-reload`, not `model-plan`:

- Add an environment variable, `LITELLM_RELOAD_HOLD=<holder>`. When it is set and the call has no `--now`,
  the reason goes into `pending` and the call returns without restarting.
- Arm a backstop callback, for example 600 s, so a holder that crashes cannot strand the change.

model-repair then sets the variable on its `replan()` subprocess. It must not set it on `settle()`.

Do not start this until the host's 03:02 model-repair change is mirrored in the repo. Two agents patching
one file on the host is the race `concurrent-agents-need-worktree-isolation` describes.

## Closed 2026-10-11

Fixed by 0f8b8314 (archive: «fix: model-repair asks the planner and never pins; one-shot removal…»): model-repair (devtools-stacks/litellm/model-repair, around line 336) now makes one request_plan for all broken tiers of the pass and one restart through the one door that waits, instead of one write and restart per tier (measured before the change: three restarts in three minutes on 2026-10-10 09:36-09:39).
