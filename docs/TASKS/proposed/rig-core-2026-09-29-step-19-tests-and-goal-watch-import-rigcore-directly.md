---
id: rig-core-2026-09-29-step-19-tests-and-goal-watch-import-rigcore-directly
project: free-llm-studio
source: measurement
severity: moderate
depends_on:
- rig-core-2026-09-29-step-18-the-events-loop-moves-and-bridge-py-becomes-an-entry-point
evidence:
- tests patch about 70 distinct bridge functions by attribute (canvas 15, conversation_status 14, sk_call 13, merge_allowed
  11, ...), today reaching their owners only through the forwarding shim.
- goal-watch.py (798 lines) uses 55 bridge names through `b.` and holds its own ending loop; the retire_gone_record
  docstring in bridge.py notes goal-watch is `docker exec oh-telegram python3 -u /data/tools/goal-watch.py` every
  five minutes.
acceptance: Every test stubs the owner module (rigcore.<m>.<name>) and none assigns a function on the bridge module,
  the forwarding class and the star re-exports are gone from bridge.py, goal-watch's pass lives in rigcore/ending.py
  with goal-watch.py a thin entry, and `rig/run-tests` tiers 1-3 are green on Linux with the parent's test count
  while the next five goal-watch runs exit 0 and one real room ends after the install.
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 6
triage: "Depends on 18; tests still patch bridge by attribute. (2026-10-13)"
---

# Step 19: Tests and goal watch import rigcore directly

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

Mechanical test edits, one test file per commit if that is easier to review. Later, `load_bridge` returns the rigcore package namespace.

## Merged from rig-core-2026-09-29-step-20-the-container-is-renamed-rig-core.md (2026-10-13)

Source closed to `docs/TASKS/rejected/rig-core-2026-09-29-step-20-the-container-is-renamed-rig-core.md` (full text preserved there).

Carry-over (verifier): add to this task's install step the rename of the container oh-telegram to rig-core (it touches 48 files that say oh-telegram), including the alias period - or drop the alias on purpose. The value is low; do it in the same install as the import change, not separately.

### Acceptance carried from the source

> The stack is /opt/stacks/rig-core with container_name rig-core, a network alias oh-telegram for one release, every `docker exec oh-telegram` caller (goal-watch.service, rig-ops, oh-verify-infra, skills) and SETUP-NEW-RIG.md updated, and `rig/panel-smoke` plus one real room ending pass after the switch.

### Source text

> # Step 20: The container is renamed rig core
>
> Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.
>
> Do it last, once nothing depends on the old paths. `/opt/stacks/oh-telegram/data` moves with the stack, and a symlink is left behind for one release.
