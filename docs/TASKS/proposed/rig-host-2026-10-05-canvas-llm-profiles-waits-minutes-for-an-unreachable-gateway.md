---
id: rig-host-2026-10-05-canvas-llm-profiles-waits-minutes-for-an-unreachable-gateway
project: free-llm-studio
source: audit
severity: minor
evidence:
  - "Rebuild drill of LXC 109 (docs/research/2026-10-05-rebuild-drill-devtools.md): `oh-provision` step 7
    (`oh-apply-config` -> `canvas-llm-profiles`) sat at '3. the canvas's LLM profiles: one per gateway lane' for
    about 4 minutes in the first run and 7 minutes in the second, with the gateway deliberately unreachable, and
    ended with `[!!] canvas-llm-profiles did not finish`. `canvas()` in the script has `timeout=90` per call, and the
    canvas holds the connection while it tries the model."
  - "The same restored state already held `profiles/` (the lane profiles), so the step had nothing to add."
acceptance: "`canvas-llm-profiles` run against a canvas whose `profiles/` already hold every lane in
  `CANVAS_LANES`, with the gateway unreachable, prints each lane as present and exits 0 in under 10 seconds;
  with a lane missing and the gateway unreachable it fails that lane in under 100 seconds and says the gateway
  was not reachable."
priority: P2
estimate_h: 1
triage: "canvas call has 90 s timeout, no skip-existing-profile or short gateway probe seen: unverified (2026-10-13)"
---

# `canvas-llm-profiles` waits minutes for a gateway that is not there

On a rebuild the gateway may not be up yet (it is rebuilt first, but a drill, or a gateway that is down, makes
the same case). The script should read the canvas's existing profiles first and skip a lane that has one, and
should check the gateway's address once, with a short timeout, before it asks the canvas to validate a model
through it.
