---
id: rig-core-2026-11-21-telegram-transport-star-is-cut
project: free-llm-studio
source: measurement
severity: minor
depends_on: rig-core-2026-11-21-gate-ring-base-check-hygiene-rounds-is-cut
evidence:
  - "Module-level import edges inside the cycle (rigcore, origin/future, 2026-11-21): telegram/ask.py:28, telegram/stream.py:21, telegram/topics.py:24 each -> telegram.transport; telegram/transport.py:27-29 -> telegram.topics, telegram.stream, telegram.ask."
acceptance: "tests/test_rigcore_import_cycles_2026_11_21.py passes with this cycle's entry deleted from tests/rigcore-import-cycles-ratchet.json (and fails with it kept), and the tests that import the changed modules stay green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 4
files: devtools-stacks/rig-core/rigcore/telegram/transport.py, devtools-stacks/rig-core/rigcore/telegram/ask.py
new_files: devtools-stacks/rig-core/rigcore/telegram/sink.py
---

# telegram.transport no longer imports ask, stream and topics that import it

## Why

The modules telegram.ask, telegram.stream, telegram.topics, telegram.transport import each other at module level (edges below, measured 2026-11-21). Such a ring works only through import order.

## What changes

1. Read the edges below. For the back edge, open the importing module and list every name it uses from the other module (`grep -n '<alias>\.' <file>`). Write the list into your notes.
2. Create devtools-stacks/rig-core/rigcore/telegram/sink.py: the shared leaf. Move into it exactly those definitions (functions, constants, small classes), unchanged, and give the leaf NO import of any module of the cycle.
3. In both modules replace the use by the leaf's name (`import rigcore.<pkg>.<leaf> as _<leaf>`); keep the old name re-exported in the module that owned it if another module of rigcore imports it from there (grep the whole of devtools-stacks and tests/ for the moved names before deleting any).
4. Delete this cycle's entry from tests/rigcore-import-cycles-ratchet.json. The three imports at transport.py:27-29 are the back edges: what transport calls in ask/stream/topics (probably the handlers of an incoming update) moves to a new dispatch module that imports all four, so transport becomes a leaf the three modules import. If more than 3 files must change, do ask and transport only and leave stream and topics to the next task.

## How to verify

Run tests/test_rigcore_import_cycles_2026_11_21.py (it fails until the entry is deleted and the cycle really is gone), then every tests/ file that imports one of the changed modules (grep -l 'rigcore.telegram' tests/).

## Out of scope

Behaviour changes, renames of public names, other cycles, formatting.

