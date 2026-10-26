---
id: rig-ship-2026-10-26-a-procedure-file-already-live-still-refuses-the-ship
project: free-llm-studio
status: done
resolved_on: 2026-10-26
outcome: "rig-ship settles a compose-stack file and rig.conf whose live copy already holds the change as already live; the six files take the new name, PROCEDURE_PENDING is empty, the legacy skills are a skip, the three installed literals have table rows (the first ship needs a hand placement of three files)"
source: operator
severity: major
depends_on: []
evidence:
  - "2026-10-26, phase B: the rename commit cd2e3031 was REFUSED by rig-ship (nothing touched) for six files it installs by another procedure: devtools-stacks/host-scripts/rig.conf (per-host /etc/rig.conf), devtools-stacks/oh-telegram/compose.yaml (the stack, docker compose), devtools-stacks/openhands/skills/{00-defaults.md,cross-project-work/SKILL.md,project-selection/SKILL.md} (the legacy compose stack), devtools-stacks/systemd/openhands-serve.service (no destination). Their live state already held the change (rig-rename-kit set KIT_DIR on every host and rewrote the bridge's live compose binds), but any change to such a file refuses the whole ship."
  - "Workaround shipped as 8529ba5e: the six keep the old name; tests/test_rig_rename_kit_2026_10_25.py lists them as PROCEDURE_PENDING (a list that only shrinks). Gate B after the ship also showed three installed files still naming the old kit: /usr/local/bin/model-audit-report (serv1), /usr/local/bin/rig-inventory and /etc/systemd/system/openhands-serve.service (CT 109)."
acceptance: "rig-ship settles a procedure-class file whose every live copy already holds the new content (compose stack: md5 of /opt/stacks/<stack>/<file> equals the blob; rig.conf: every changed KEY=value line of the diff present in each host's /etc/rig.conf) as 'already live', named in the plan, instead of refusing; a file with no live destination (the legacy openhands stack, openhands-serve.service) is either given a destination or retired through the retired list. Then the six files take the new name and PROCEDURE_PENDING is empty, and the three installed literals are gone. Tests for each settlement on fixtures."
generated_by: operator
proposed_on: 2026-10-26
priority: P2
estimate_h: 3
---

# A procedure file that is already live still refuses the ship

rig-ship refuses any change to a file another procedure installs. That is right when the live copy is stale, but phase B had already
changed those copies through `rig-rename-kit`, and the ship still refused. rig-ship should check the live copy and settle the file as
"already live" when it matches, instead of refusing every ship that touches it.
