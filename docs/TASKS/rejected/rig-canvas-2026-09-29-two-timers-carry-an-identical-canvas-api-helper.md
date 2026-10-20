---
id: rig-canvas-2026-09-29-two-timers-carry-an-identical-canvas-api-helper
project: free-llm
source: measurement
severity: minor
evidence:
  - "devtools-stacks/host-scripts/oh-pending-flush:37-40 and oh-sandbox-reap:43-46 both define: def api(path): out = sh(\"docker\", \"exec\", \"openhands-app\", \"curl\", \"-s\", f\"http://localhost:3000/api/v1{path}\"); return json.loads(out) if out else None — identical, including the f-string and the fallback to None."
  - "Both hardcode the port 3000 and path /api/v1, which is the *legacy* canvas address per host-scripts/canvas-verify:29 (LEGACY = \"http://localhost:3000/api/v1/settings\"); the current canvas address is CANVAS_URL (default :8000, review-server.service:9)."
acceptance: "One shared api(path) helper (new devtools-stacks/host-scripts/canvas_client.py) is imported by both oh-pending-flush and oh-sandbox-reap; both scripts' next scheduled run on the devtools host returns the same conversations/search result as before the change, confirmed by comparing one run's output before and after."
generated_by: measurement
proposed_on: 2026-09-29
---

# Two timers carry an identical canvas API helper

## Why
Two unrelated systemd-timed scripts define the exact same five-line function for talking to the canvas
container's API. Any fix to how that call is made (timeout, retry, the legacy-port question noted below)
currently has to be applied twice, correctly, or the two scripts silently diverge.

## What changes
Extract `api(path)` into `devtools-stacks/host-scripts/canvas_client.py`; both scripts import it instead
of defining it locally. While extracting, leave the hardcoded legacy port (`:3000/api/v1`) as-is — this
task is the duplication fix, not a canvas-address migration, but the new shared module is the natural
place to fix the port once, later, instead of in two files.

## Out of scope
- Migrating `oh-pending-flush`/`oh-sandbox-reap` off the legacy `:3000` port onto `CANVAS_URL` — flagged
  in the audit's §3 config-sprawl section as a separate, not-yet-measured question (does the legacy port
  still answer on the current canvas image?).
- `snippet-mcp/server.py` and `conversation-mcp/server.py`, which read `CANVAS_BASE_URL` for a different
  purpose (a different API surface, not the `docker exec curl` pattern) — not part of this duplicate
  family.

## Depends on
None.

## Closed 2026-10-13 (triage): obsolete

Reason: both scripts call docker exec openhands-app (legacy container not running); installed on no host per docs/research/2026-10-03-independent-orchestration-review.md:357; delete dead scripts

Replaced by / see: dead-units cleanup
