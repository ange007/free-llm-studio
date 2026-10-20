---
id: rig-apphost-2026-09-23-bridge-and-panel-still-read-only-rig-deploy
project: free-llm
source: measurement
severity: minor
status: proposed
depends_on: []
evidence:
  - "2026-09-23: the rig's project directory became `.freellm/` (sk-run and project-shapes read it
    first, `.rig/` after) and a project's demo is declared by `compose.demo.yaml`. pie-js and
    poster-gen were renamed on disk; `sk-run apps` prints `demo=` per app and a `deprecated=` line for
    each project still carrying `.rig/`."
  - "Not updated, because another agent was editing the bridge at the time:
    devtools-stacks/oh-telegram/bridge.py:1912 and :1955 describe and test for `.rig/deploy` when
    deciding a project is `deploy`-shaped; devtools-stacks/host-scripts/review-server:3672, :3778 and
    :3835 say `.rig/deploy` in the panel's explanation text. project-shapes (which both read) already
    publishes `deploy` for compose.demo.yaml and .freellm/deploy, so behaviour is right; the text and
    any direct file test are stale."
---

# The bridge and the panel still name `.rig/deploy`

## What to do

In bridge.py, wherever the `deploy` kind is decided or explained from files rather than taken from
project-shapes, accept `compose.demo.yaml` and `.freellm/deploy` (then `.rig/deploy`). In review-server,
replace the `.rig/deploy` wording with "a compose.demo.yaml or a .freellm/deploy declaration".

## Acceptance

- `grep -n "\.rig/deploy" bridge.py review-server` finds only fallback mentions.
- A project with only compose.demo.yaml gets the same profile choice as pie-js does today.

## Closed 2026-10-13 (triage): done

Evidence: bridge.py:4924 matches `.freellm/`, `compose.demo.yaml`; the bridge no longer names `.rig/deploy`; review-server:5356 and :5874 keep it only in comments
