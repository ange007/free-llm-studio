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

## Measurement 2026-10-27 (full tables: rig-room-2026-10-13-shrink-the-fixed-prompt-prefix)

The pointer is in 74 of 78 rooms since 2026-10-19, yet `dynamic_context` is not smaller: p50 14.7k chars since 10-19 against 11.3k (10-14..10-18) and
19.6k (before 10-14, a different project mix). Same project, before and after: pie-js 10.8k -> 12.9k, kontrl 18.7k -> 18.2k. A worker-lib room's
block (16.3k chars, about 4.0k tokens): project AGENTS 2.8k chars, workspace skill 4.3k, user memory 5.9k (1,601 tokens, the largest part, written by
the rooms themselves into `~/.openhands/memory/MEMORY.md`, 8.2k bytes and growing, with the specifics of three other projects in every room),
secrets 1.9k. So the next cut is the memory file, not the project files: the SDK loads it whole (`AgentContext.load_memory`, `load_memory(working_dir)`);
a cap or an on-demand index (heading plus one line plus the file path) would take about 1,000-1,600 tokens off every call. Simulated effect of 1,600
tokens: -3.7% of all uncached tokens (-5.3% with the non-reporting routes counted as uncached), nothing lost from the cached prefix because the file
is read once at room start. The share target (-50 percent on worker rooms) is not met and is not reachable by marking project files: they are 704
tokens. Stays open.

## Audit 2026-10-26 (PARTLY)

Reference section behind one pointer (7b42b345, on_demand_sections.py). Remains: project files (kontrl, vicus, libs) not marked on-demand, and the -50 percent repo-context share measurement.
