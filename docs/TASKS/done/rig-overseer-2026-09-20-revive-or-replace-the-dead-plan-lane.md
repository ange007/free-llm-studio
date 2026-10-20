---
id: rig-overseer-2026-09-20-revive-or-replace-the-dead-plan-lane
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "LANES: plan dead 75.0s groq/openai/gpt-oss-120b timed out"
  - "usable: code,review,reasoning (plan missing)"
acceptance: "Plan lane shows ok with a latency under the guard's timeout threshold and reappears in usable lanes."
generated_by: rig-overseer
proposed_on: 2026-09-20
---

# Revive or replace the dead plan lane

The plan lane has been marked dead after a 75 s timeout on groq/openai/gpt-oss-120b, removing it from usable and recommended lanes. Planning capability is now absent from the routing set.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-09-20; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## Folded in on 2026-09-21: 3 earlier drafts of the same fault

`rig-overseer` reported the agent lanes are reported dead on 4 separate nightly passes and, because its dedupe keyed on the title it had just written, filed a new file each time. Those files are merged here; their evidence follows so nothing is lost with them.

**rig-overseer-2026-09-17-revive-all-four-agent-lanes** - Revive all four agent lanes
  - LANES: code dead 75.1s openai/hy4-preview timed out
  - LANES: plan dead 75.0s openai/glm-5.1 timed out
  - LANES: reasoning dead 75.1s nvidia_nim/z-ai/glm-5.3-flash timed out
  - LANES: review dead 75.1s nvidia_nim/z-ai/glm-5.3-flash timed out
**rig-overseer-2026-09-18-restore-reasoning-lane-connectivity** - Restore reasoning lane connectivity
  - reasoning dead 0.0s nvidia_nim/z-ai/glm-5.3-flash <urlopen error [Errno 111] Connection refused>
**rig-overseer-2026-09-19-resolve-lane-pause-announcement-vs-actual-lane-state** - Resolve lane pause announcement vs actual lane state
  - canvas-lane-follow: a pause announced; agent lane last moved to review
  - LANES: code ... paused: no

Measured by hand 2026-09-21 with `llm-verify`, after these four passes: `plan` answers in 1.4s, `reasoning` 2.3s, `review` 1.1s, `code` 39.8s. **Only `plan-paid` fails** (timed out at 150s). So three of the four drafts describe a condition that no longer holds, and what survives of this fault is `plan-paid` alone - which is what this file is now about.

> Merged by hand 2026-09-21. The dedupe itself is fixed in `rig-overseer` as of the same
> day: the prompt now carries what is already filed and a recurrence appends a dated line
> instead of a new file.

## Closed 2026-10-11 - obsolete: the dead plan lane it names no longer exists

The plan lane it called dead was groq/openai/gpt-oss-120b after a 75 s timeout, with older drafts naming openai/glm-5.1. Checked 2026-10-11: plan is now headed by nvidia_nim/z-ai/glm-5.3 with five standby links (gateway_lanes), is in guard.json usable_lanes, and a slow head is no longer a dead one (2fa9bc56 (archive: «fix: a guard probe that times out on a head seen answering is slow…»), 924151a1 (archive: «model: one lane probe and one verdict for guard and repair»)). If the plan lane's latency (guard verdict 'slow', 183 s on the deepseek-v4.1-flash probe) needs work it belongs to the lane-latency tasks, not to a revive of the lane this draft described.
