---
id: rig-canvas-2026-09-24-the-implementer-fills-its-context-in-five-calls
project: free-llm-studio
source: measurement
severity: minor
depends_on: [rig-canvas-2026-09-24-a-subtask-with-a-fresh-context-and-its-own-test-loop]
evidence:
  - "measurements/subagent-lane-pilot-2026-09-24.md: 9 runs of `implementer` / `implementer-writes-tests` in arm E,
    first request 6,874-7,138 tokens, 0 finished. 7 were stopped by the router's pre-call check
    (`ContextWindowExceededError ... Max Input Tokens=20000, Got=20479` for rdp E) after 3-8 LLM calls; the step
    caps (15, 20) were never reached."
  - "What filled it, from the copied sub-conversation events: a `file_editor insert` observation of 22,376 chars and
    a `file_editor view` of the whole of path.ts at 10,512 chars (rdp E); `npx vitest run
    packages/core/src/utils/color.test.ts` returning 20,523 chars (color E) although the system prompt says to run
    tests as `<command> 2>&1 | tail -40`. Growth per call 2-9k tokens against the 1.5-3k the design assumed."
  - "The router's counter reads ~15% under the provider's: the refused request counted 20,479 after one mistral
    billed at 23,607."
acceptance: "on the same four pie-js jobs (harness and hidden tests in the pilot's measurement), an implementer
  variant finishes (`STATUS: done`, its test passing) in at least 3 of 4 delegations with every call under the lane
  cap, first request still <= 8k, and the calls served by providers other than nim and openrouter-free; the
  per-run steps/prompt-size distribution recorded so the step and context caps are set from its p90."
generated_by: measurement
proposed_on: 2026-09-24
owner_decision: "2026-09-28: do this first - measure output trimming and the read cache in ordinary rooms before any sub-agent work"
priority: P2
estimate_h: 3
triage: "oh-subagents/implementer.md:34 still relies on ignored tail -40; obs trim now default; no re-run (2026-10-13)"
---

# The implementer fills its context in five calls

The sub-agent starts small (~7k) and is stopped by its own cap before it finishes, because what it is handed
back is large: `file_editor` echoes a long slice of the file after each edit, whole-file views, and test runs
whose output the model does not trim. None of that is the job; all of it is re-sent on every later call.

Three shapes worth measuring, in this order because each is cheaper than the next:

1. **Trim at the source, not by instruction.** The main model's test command is run by the sub-agent verbatim,
   so the skill should make the room hand it over already cut (`... 2>&1 | tail -30`), or the definition should
   carry a tiny wrapper that prints only the summary and the failing assertions. Instructions alone were ignored
   in 3 of 3 rooms.
2. **Terminal only.** Without `file_editor` there is no edit echo and one tool schema less in the first
   request; edits go through a heredoc or a `python3 - <<'EOF'` replace, whose output is a line.
3. **A larger cap on the providers that take it.** mistral codestral-2508 and llm7 took 9.5k-23.6k requests
   in this pilot; groq does not (TPM 8,000). A 32k cap drops groq from the useful part of the chain.
