---
id: rig-repo-2026-10-26-the-bridge-is-studio-bridge
project: free-llm-studio
source: owner
severity: minor
depends_on: [rig-repo-2026-10-23-the-agent-repo-is-free-llm-studio-and-the-core-is-free-llm]
evidence:
  - "The owner (2026-10-26): rename the oh-telegram container; name chosen: studio-bridge. It long ago stopped being only Telegram: it runs rooms, reviews, merges and the panel's decisions."
  - "Blast radius (2026-10-26, git grep outside history): 275 files, 763 mentions of oh-telegram; live: /opt/stacks/oh-telegram on CT 109 (compose, .env, data/), container_name oh-telegram, `docker exec oh-telegram` in host scripts, rig-ship's stack rows and verify ('Tracebacks since ship: oh-telegram'), rig-stack-env's stack key, devtools-stacks/oh-telegram/ in the repo."
acceptance: "After phase B, one journaled window (the rig-rename-kit pattern: check, move --apply, rollback) renames the stack directory, the compose service/container and the repo folder to studio-bridge; rig-stack-env, rig-ship, rig-layout and every host script read the name from one place (a rigconf setting, default studio-bridge); data/ (state.json, notices) moves with the stack; the old name stays only as an alias list for one release; a full suite and one room end to end pass after."
generated_by: owner
proposed_on: 2026-10-26
priority: P3
estimate_h: 4
status: done
outcome: "devtools-stacks/studio-bridge/ is the stack, container and default name; landed in a2aad91b (the bridge is studio-bridge: default name, every live literal, the stack folder). Triage 2026-11-02."
---

# The bridge is studio-bridge

The container and stack called `oh-telegram` become `studio-bridge`, in its own window after phase B. It uses the same tools and the
same journal-with-undo pattern, and the name is read from one setting, so a later rename is a change of one value.
