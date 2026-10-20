---
id: rig-core-2026-09-29-step-20-the-container-is-renamed-rig-core
project: free-llm
source: measurement
severity: minor
depends_on:
- rig-core-2026-09-29-step-19-tests-and-goal-watch-import-rigcore-directly
evidence:
- The umbrella task asks for the container to be renamed (rig-core) with the old name as an alias during the move;
  4 `docker exec oh-telegram` callers and 48 repo files mention oh-telegram (skills, SETUP-NEW-RIG.md, rig-ops logs,
  goal-watch.service).
acceptance: The stack is /opt/stacks/rig-core with container_name rig-core, a network alias oh-telegram for one
  release, every `docker exec oh-telegram` caller (goal-watch.service, rig-ops, oh-verify-infra, skills) and SETUP-NEW-RIG.md
  updated, and `rig/panel-smoke` plus one real room ending pass after the switch.
generated_by: measurement
proposed_on: 2026-09-29
---

# Step 20: The container is renamed rig core

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

Do it last, once nothing depends on the old paths. `/opt/stacks/oh-telegram/data` moves with the stack, and a symlink is left behind for one release.

## Closed 2026-10-13 (triage): merged into rig-core-2026-09-29-step-19-tests-and-goal-watch-import-rigcore-directly

Every requirement and acceptance item was carried to the target under `## Merged from rig-core-2026-09-29-step-20-the-container-is-renamed-rig-core.md (2026-10-13)`.
