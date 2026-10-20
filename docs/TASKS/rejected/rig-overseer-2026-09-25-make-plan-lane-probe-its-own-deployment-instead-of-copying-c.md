---
id: rig-overseer-2026-09-25-make-plan-lane-probe-its-own-deployment-instead-of-copying-c
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "LANES: plan ok 13.2s openrouter/qwen/qwen3.8-27b:free same head+params as code - not re-probed: tool call"
acceptance: "Plan lane shows a distinct deployment or probe result in LANES output"
generated_by: rig-overseer
proposed_on: 2026-09-25
status: rejected
closed_on: 2026-10-18
triage: "By design. model-guard fingerprints a lane by head model and litellm_params and probes each fingerprint once (fingerprint() docstring, 717d3303 (archive: «fix: model-guard probes each (model + params) once, not once per lane») 'probes each (model + params) once, not once per lane'); a second probe would send the identical request. The row is filed per lane with answered_by, and when a lane carries real calls those are the evidence (guard.json of 2026-10-18: code, review and reasoning evidence 'traffic', plan 'probe 46k'). The digest line that reads as a gap: rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults (2026-10-18)"
---

# Make plan lane probe its own deployment instead of copying code lane

The plan lane explicitly uses the same head+params as code lane and is marked "not re-probed", meaning it has no independent health signal. If code lane's deployment degrades for planning tasks, plan lane fails silently.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-09-25; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

> Seen again on 2026-09-26 - this is pass 1 that has reported the same fault.

> Seen again on 2026-09-28 - this is pass 2 that has reported the same fault.

> Seen again on 2026-10-13 - this is pass 3 that has reported the same fault (severity raised to major).

> Seen again on 2026-10-15 - this is pass 4 that has reported the same fault.

## Closed 2026-10-18 (triage): by design: one probe answers lanes with an identical request

By design. model-guard fingerprints a lane by head model and litellm_params and probes each fingerprint once (fingerprint() docstring, 717d3303 (archive: «fix: model-guard probes each (model + params) once, not once per lane») 'probes each (model + params) once, not once per lane'); a second probe would send the identical request. The row is filed per lane with answered_by, and when a lane carries real calls those are the evidence (guard.json of 2026-10-18: code, review and reasoning evidence 'traffic', plan 'probe 46k'). The digest line that reads as a gap: rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults
