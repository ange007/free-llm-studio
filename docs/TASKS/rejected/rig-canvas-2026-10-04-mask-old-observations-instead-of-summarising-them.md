---
id: rig-canvas-2026-10-04-mask-old-observations-instead-of-summarising-them
project: free-llm
source: research
severity: high
evidence:
  - "OR 2026-10-03 section 4: first agent call is 53-67k prompt tokens; the LLMSummarizingCondenser (max_size 320, max_tokens 70000, keep_first 6, llm litellm_proxy/plan) fires every few dozen steps, median 3.5 condensations per room, max 43; 'context exhausted' is the top failure class (21 of 71)."
  - "canvas-workspace/dedupe-reads.py header: 444 file reads over 42 paths in one conversation; the condenser drops file contents, the room reads them again; 'nothing can remove the old copies' and the SDK has no de-duplicating condenser."
  - "JetBrains, The Complexity Trap (arXiv 2508.21433): on SWE-bench Verified with SWE-agent and five model configurations, observation masking halves cost relative to the raw agent and matches or slightly exceeds the solve rate of LLM summarisation; a hybrid is 7% and 11% cheaper than masking or summarisation alone."
  - "SWE-agent ablation (arXiv 2405.15793): last 5 observations collapsed 18.0% against full history 15.0%."
  - "OpenHands blog: its LLM condenser halves per-turn cost but solves 54% against the baseline's 53%, i.e. no quality gain over doing less."
acceptance: "(1) A condenser class in the canvas image (subclass of the SDK CondenserBase, returning a NEW View, never mutating the input) replaces observation content older than the last N observations (N=5 to start, in rig.conf) with a one-line stub carrying tool name, path or command, and size. (2) Tool-call/result pairing is kept valid: a unit test, run in a 109/105 slot, builds a history with an unpaired tool call and with 50 observations and shows the view is accepted by the agent's next step with no KeyError (the bridge.py:2640 failure). (3) The LLM summariser is demoted to the last stage of a PipelineCondenser at a higher threshold, or removed; the condensation no longer needs the plan lane. (4) Measured on 6 stage rooms in a slot against the 6 most recent comparable rooms: median calls per room and median prompt tokens per call do not rise, condensation count per room falls, and the number of repeated reads of an unchanged file (dedupe-reads refusals) falls. (5) Code removed: canvas-workspace/dedupe-reads.py and its hook registration, condense_for_new_task in bridge.py, and the obs-cap-guard per-room pilot flag (or it becomes the default and its flag is deleted). (6) The first step of the work is to confirm in the pinned SDK version what a View's events can be replaced by; if observation events cannot be replaced, the task reports that and stops."
generated_by: rig-research
proposed_on: 2026-10-04
priority: P1
estimate_h: 8
triage: "no masking condenser class; still LLM summarizer; dedupe-reads.py still carries the load; needs SDK View check first (2026-10-13)"
---

# Mask old observations instead of summarising them

Source: `docs/research/2026-10-04-orchestration-projects-survey.md`, idea 2.

The room's own history is where the budget goes: an observation (a file, a test log) is read once and then carried at full
size until a model call summarises it away, after which the room reads it again. The only published comparison of the two
strategies (JetBrains, on SWE-bench Verified) found that simply hiding old observations is half the cost of keeping
everything and as good as summarising. Summarising costs a model call per condensation on a lane that rate-limits.

The SDK's `CondenserBase.condense(view, agent_llm) -> View | Condensation` is a documented extension point (see
`openhands-sdk/.../context/condenser/base.py` in OpenHands/software-agent-sdk). `PipelineCondenser` composes several.

## Notes

- Keep the model's own tool calls and its last N observations intact; stub only older observations.
- The stub should tell the model how to get the content back cheaply (path and the `outline.py`/`view_range` route), so a
  needed re-read is one targeted range, not a whole file.
- This task overlaps `rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window` (which cuts the prefix) and
  `rig-canvas-2026-09-27-pilot-trim-observations-and-cache-reads` (obs-cap). It should absorb the obs-cap pilot, not add a
  fourth mechanism beside it.

## Merged from rig-canvas-2026-09-27-half-a-rooms-steps-go-to-re-reading-files-it-already-read.md (2026-10-13)

Source closed to `docs/TASKS/rejected/rig-canvas-2026-09-27-half-a-rooms-steps-go-to-re-reading-files-it-already-read.md` (full text preserved there).

Target corrected by the verifier from sixteen-million to this task: its acceptance (4) measures 'repeated reads of an unchanged file'. dedupe-reads.py has been live since 2026-09-21; the remaining item from the source is a re-measured view share (share of steps spent re-reading) after trimming became default.

### Acceptance carried from the source

> for a fresh room dispatched after the fix, re-running the same six-room-style event classification (`view` share of `FileEditorAction` calls, and repeat count of identical `TerminalAction` commands) on that room's own event stream shows redundant re-reads of an already-open, unchanged file dropping by a measured amount (the specific mechanism - a hook that short-circuits a `view` on a path with an unchanged mtime/hash since the room's own last view of it, or a system-prompt instruction plus a scripted check that it is followed - is an implementation choice, not prescribed here); verified by the same event-pull script re-run against the new room's `cid` and reporting the new percentage next to the six measured here.

## Closed 2026-10-13: no-go by measurement

Built and reviewed on branch `p1-masking` (2ea3c866 (archive: «canvas: observation mask in blocks, review fixes (lever A)»), b6c62421 (archive: «canvas-agent-profiles: default points at the existing serverkit-app…»), a090b5f6 (archive: «docs: lever A design after review and the offline replay decision…»)). Not installed. An offline simulation over 70 rooms, 12k calls and 7 days, using the real masking code:

| variant | total tokens | uncached per call |
|---|---|---|
| none | 712.8M | 1,893 |
| per-turn | -8.0% | +112% |
| block of 8 | -4.7% | +12% |

Providers cache about 59% of room prompt tokens, so masking trades cached tokens for uncached ones. Condensations halve (404 to 196), but that does not pay for the extra uncached tokens. Revisit only if the providers stop caching, or if context exhaustion becomes the dominant failure.
