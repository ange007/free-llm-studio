---
id: rig-canvas-2026-10-27-bridge-and-host-readers-still-read-one-page-of-rooms
project: free-llm-studio
source: measurement
severity: minor
priority: P3
estimate_h: 2
depends_on: [rig-state-2026-10-27-drive-the-shadow-to-zero]
evidence:
  - "2026-10-27: the canvas lists 126 conversations; the panel and the state model now read every page (`places.every_room`)."
  - "Still one page of 100: rigcore/canvas.py `conversations(limit=...)` as called by rigcore/admission.py:86 (running rooms for places) and rigcore/review/parkhold.py:98, rigcore/loop.py:91 (`oh_get('/conversations/search', limit=100)`), devtools-stacks/host-scripts/canvas-watch:115, rig-backup:27, oh-pending-flush:52 (`/app-conversations/search?limit=100`), room_keys.py:736 (`SEARCH_LIMIT`). rig-worktree-gc and rig-update already page."
acceptance: "Every reader that needs ALL rooms reads `places.every_room` (a host script with no rigcore on its path pages the same way and says why); a reader that only needs the active rooms says so in a comment and keeps one page (the canvas lists newest first). Check: `grep -rn 'conversations/search?limit=' devtools-stacks` lists only those."
generated_by: operator agent (one-state)
proposed_on: 2026-10-27
---

# Bridge-side and host readers still read one page of rooms

Left out of the shadow fix on purpose: these readers mostly want running rooms (always on the first page), and changing the bridge's
admission count is its own install. Past 100 rooms an old paused room is invisible to them, the same failure the task list had at 40.
