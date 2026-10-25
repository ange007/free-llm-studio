---
id: rig-host-2026-10-26-a-quiesce-waits-for-rooms-the-bridge-keeps-starting
project: free-llm-studio
source: operator
severity: major
depends_on: []
status: done
resolved_on: 2026-10-26
outcome: "quiesce sets one rig-wide hold file (/var/lib/rig/quiesce-hold.json, read at admission.may_start and dispatch.create_room) and pauses live rooms through the panel stop; unquiesce lifts it first, then continues exactly the journaled rooms. INSTALL PENDING (not shipped)."
evidence:
  - "2026-10-25 23:40-00:44, phase B window (~/rename-window.sh): rig/rig-layout quiesce --apply stopped and masked rig-autodispatch.timer, then reported 'wait N live room(s)' on every 5-min pass for an hour. N went 2, 2, 2, 2, 3, 3, 2, 2, 3, 3, 3, 3, 4: it rose with autodispatch off, because the bridge keeps starting reviewers, fix rounds and resolvers on its own. The window never reached zero, the owner reopened VS Code, the operator stopped the script and ran unquiesce (autodispatch restored)."
  - "rig-layout's quiesce contract (design 2026-10-25 project sources and sync, B1): autodispatch off, then wait for no live room. Nothing tells the bridge to start nothing new, and nothing pauses a live room."
acceptance: "quiesce --apply puts the rig on a hold the bridge reads: no new room of any kind starts (dispatch, reviewer, fix round, resolver, heir), and every live room is paused at its next step boundary (the panel's stop, resumable), journaled with its undo; unquiesce lifts the hold and continues exactly the rooms it paused. A fixture test holds both; a live dry run on 109 lists the rooms it would pause. A window then needs minutes, not 'until the rooms end'."
generated_by: operator
proposed_on: 2026-10-26
priority: P1
estimate_h: 3
---

# A quiesce waits for rooms the bridge keeps starting

A window quiesces the rig by turning autodispatch off and waiting for no live room. The bridge does not stop starting reviewers, fix rounds
and resolvers by itself, so the live count can rise during the wait and the window never starts. The quiesce needs a hold the bridge obeys,
and it should pause the rooms that are already live and continue them afterwards, rather than wait for them to finish.
