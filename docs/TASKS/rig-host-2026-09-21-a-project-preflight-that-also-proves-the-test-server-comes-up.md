---
id: rig-host-2026-09-21-a-project-preflight-that-also-proves-the-test-server-comes-up
project: free-llm-studio
source: analysis
severity: minor
evidence:
  - "`room_preflight()` (shipped 2026-09-21 in `review-server`) now checks, before a room is dispatched:
    a commit to branch from, a base branch, `.openhands/hooks.json` present and matching the source,
    `docs/TASKS/`, and files the container's uid cannot read."
  - "Run across all 22 projects on 2026-09-21 it found 8 directories that are not git repositories at all
    (`auctia`, `components/JQueryLogViewer`, `components/PosterGen`, `components/bludit-posters`,
    `components/ep-builder`, `components/html-visual-editor`, `dx12-probe`, `piaro-online`) and 4 with no
    `docs/TASKS/` - every one of which would have failed a dispatch the way `components/poster-gen` did
    four times."
  - "What it deliberately does not check: whether the project's application and test stack can actually
    come up. That is `sk-run`'s business, takes minutes rather than milliseconds, and cannot sit in the
    dispatch path."
  - "The gap is real: `kontrl-ssr-1` was found crash-looping on 2026-09-21 (`Cannot find module
    /app/dist/server/server-entry.js` - the SSR bundle was never built), and nothing would have stopped a
    room being dispatched to work against it."
acceptance: "A scheduled check, separate from dispatch, brings up each project's stack the way `sk-run`
  does, records which projects are actually runnable, and the dispatch preflight reports a project whose
  last stack check failed as a warning. Proven by breaking one project's build deliberately and showing
  the next dispatch into it says so up front instead of the room discovering it."
generated_by: analysis
proposed_on: 2026-09-21
priority: P1
estimate_h: 4
triage: "room_preflight (review-server:4672) is the cheap half only; no scheduled stack bring-up check, per-project verdict record or preflight warning that reads it exists in the repo (2026-10-18)"
---

# The cheap half of the preflight is done; the expensive half still belongs somewhere

The dispatch-time preflight answers "can this project hold a room" in milliseconds: a repository, a base
branch, a guard, a place to write the outcome, readable files. That is the right set for the dispatch
path, and it is now enforced.

The other half of the owner's question - is the test server up, does the stack build - cannot live there.
Bringing up `kontrl` or `vicus` takes minutes, and a dispatch that waited for it would be worse than one
that failed late. But it should not simply be missing either: `kontrl-ssr-1` was crash-looping on the
application host with a missing SSR bundle while nothing anywhere would have stopped a room being sent to
work against exactly that.

So: a scheduled stack check that records a per-project verdict, and a dispatch preflight that reads the
last verdict rather than producing one. A room then starts knowing the ground it stands on, and the
expensive part stays out of the request.

Related: the shipped half is in `room_preflight()`; see also
[[rig-model-2026-09-21-health-probes-burn-a-third-of-the-daily-quota-on-an-idle-rig]] for the same
principle applied to model probes - measure on a schedule, read the measurement at the moment of use.

## Audit 2026-10-26 (REAL)

Still open 2026-10-26: room_preflight is the cheap half; no scheduled stack bring-up check, per-project runnable record or preflight warning exists.
