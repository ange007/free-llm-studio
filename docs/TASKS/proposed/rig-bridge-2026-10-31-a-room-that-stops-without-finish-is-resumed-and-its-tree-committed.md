---
id: rig-bridge-2026-10-31-a-room-that-stops-without-finish-is-resumed-and-its-tree-committed
project: free-llm-studio
status: proposed
priority: P1
evidence:
  - "fb221094 (efi-dx-no-served-playground): the whole task (KitchenSink.vue, main.ts, index.html, vite.config.ts, spec, package.json, README) sat uncommitted in its tree for 3 days; its check and npm test exited 0; the task parked 'attempts: 6 rooms'"
  - "4b895b9d: 14 calls, 3 AgentErrorEvents 'terminal: command Field required', then an agent message with a plan and no tool call -> 'empty on the top rung' park; 2020406d and ebb293cb idle after the brief (1 call)"
acceptance: "(1) a room the rig declares stuck, gave-up or ended has its tree committed by git.git_commit_task before the record is marked; (2) a room whose last event is an agent message without finish, or that is idle with <= 2 calls, is resumed once with the finished-turn nudge on the next link of its lane before it counts as an attempt; (3) 'empty' and the attempts cap skip rooms ended that way; tests via rig/slot-test"
---

# A room that stops without finishing is resumed once and its tree is committed
