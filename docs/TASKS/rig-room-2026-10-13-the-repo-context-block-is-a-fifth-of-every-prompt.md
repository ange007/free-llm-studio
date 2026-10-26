---
status: open
project: free-llm-studio
area: room prompt (dynamic_context)
filed: 2026-10-13
priority: P1
estimate_h: 4
triage: "2026-10-19: on installed (7b42b345 (archive: «Merge branch 'feat/prompt-prefix-cut' into ship/ppc»)): the workspace skill Reference section sits behind one pointer (prompts/workspace-rules-more.md, rooms.repo_context_on_demand), on_demand_sections.py. Open: project files (kontrl, vicus, libs) are not marked on-demand (the owner's edit), and the acceptance (-50 percent repo-context share on worker rooms, first-round ok-rate over 20 rooms) is not measured (measured block on a kontrl room: 5.0k tokens) - awaiting live proof"
---

# The repo context block is a fifth of every prompt

The `dynamic_context` block carries the project's AGENTS.md (about 8.5k chars), the workspace skill, memory and the operator rules. It is about 19.6% of all prompt tokens over 7 days and 70 rooms, and it is resent on every call.

Wanted:
- Measure which sections rooms actually use: their quotes and the actions that follow them.
- Move rarely needed sections behind a read-on-demand pointer, for example "full rules: `docs/AGENTS-full.md`, read when X".
- Keep the safety rules inline.
- The order must stay stable, for prompt caching.

Acceptance: `dynamic_context` share down by half on worker rooms, with no fall in the review first-round ok-rate over about 20 rooms.

## Audit 2026-10-26 (PARTLY)

Reference section behind one pointer (7b42b345, on_demand_sections.py). Remains: project files (kontrl, vicus, libs) not marked on-demand, and the -50 percent repo-context share measurement.
