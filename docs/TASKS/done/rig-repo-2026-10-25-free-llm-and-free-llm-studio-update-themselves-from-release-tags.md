---
id: rig-repo-2026-10-25-free-llm-and-free-llm-studio-update-themselves-from-release-tags
project: free-llm-studio
source: owner
severity: major
depends_on: [rig-repo-2026-10-23-the-agent-repo-is-free-llm-studio-and-the-core-is-free-llm]
evidence:
  - "The owner (2026-10-25): updating free-llm and free-llm-studio should be possible from the console or the panel, from git releases or tags, so a user never updates anything by hand."
  - "Today one operator updates the rig: `rig/rig-ship` runs from a WSL checkout and pushes files to four hosts, and `rig/core-pin` moves the core. Nothing on a host knows its own version, and no user without that checkout can update."
  - "Pieces that exist: docs/contract.md v1 (the seam between core and studio), state-backup (the rig's state), rig-ship's VERIFY (panel/gateway HTTP, tracebacks since the ship), rig-layout's journal with undo (a migration with a rollback), the installed line (`installed` branch)."
  - "Owner answers (2026-10-25): source = GitHub releases for everyone plus the own mirror (/srv/git on VM 105) that this rig reads, so an update works offline; default = a card 'an update is ready' - the rig fetches and verifies a new tag itself and installs only on the owner's press or in an owner-set window with no live room."
acceptance: "A design doc (docs/design/), reviewed by an independent reviewer before any code, covering: version tags and release notes for both repos; a version file on each host; the compatibility rule between core and studio (contract version); an update verb for the console (`free-llm update`, `free-llm-studio update`) and an Updates page in the panel (installed vs latest, the notes, the button, the owner's card); the order: verify the tag, back up state, install through the same installer rig-ship uses, verify health, roll back to the previous tag on failure; channels (stable tags, edge main) and the auto-update policy; migrations between versions as journaled steps with undo. Then the implementation steps with a proof per step."
generated_by: owner
proposed_on: 2026-10-25
priority: P2
estimate_h: 16
status: done
outcome: "The asked design doc exists: docs/design/2026-10-25-self-update-from-release-tags.md (47522d8b); its build tasks are filed separately (e065b3cb, free-llm-core-2026-10-26-release-lib-and-tools-release). Triage 2026-11-02."
---

# free-llm and free-llm-studio update themselves from release tags

A user should update both products from the panel or the console, the way an app updates: see what is new, press update, and get the
old version back by itself when the new one does not come up healthy. Today an update is the operator's `rig-ship` from a workstation.

The rig already has most of what an update needs: a backup of its state, an installer, a health check after install, and journaled steps
with undo. What is missing is versions, meaning tags and a version on each host; a source the hosts can pull from on their own; and
the update flow that ties these together. This waits for the rename (phase B) and the publication of the two repositories.
