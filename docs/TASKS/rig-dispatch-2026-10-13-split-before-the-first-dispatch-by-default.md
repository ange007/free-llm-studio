---
status: open
project: free-llm-studio
area: dispatcher/split
filed: 2026-10-13
source: docs/research/2026-10-13-independent-improvement-audit.md §6
priority: P2
estimate_h: 6
triage: "Its follow-up rejects the default (Fisher p=0.37). The narrow rule (split only with no runnable check; release later stages after the stage-0 check; split after about 600 calls with no merge candidate) is not built. Blocked on th... (2026-10-13)"
---

# Split before the first dispatch, by default (low confidence: measure first)

Evidence, change, verification and risk: see the audit, section 6 ("Split before the first dispatch, by default").
Universal rules only (no provider/model names); tests run on CT 109 only; a replacement deletes what it replaces.

Acceptance: the "Effect / verify" bullets of section 6, measured live after install.

## Follow-up measurement (2026-10-13): do not build as a default

See the audit doc, section "Follow-up measurements". Counted from git rather than from the goal-record `merged` flag, whole tasks merged 5 of 9 and split tasks 3 of 10 (Fisher p = 0.37). Splitting up front does not help.

What does show up:
- Splitting after a failed whole attempt helped: 0 of 7 had merged whole; after the split, 2 merged fully and 2 more merged at least one stage.
- Every unmerged whole task had no runnable check.

Narrower rule to build instead:
- split only when the scout finds no runnable check;
- release the later stages only after the stage-0 check runs;
- split after ~600 calls with no merge candidate.

Prerequisite: [[rig-records-2026-10-13-the-merged-flag-misses-merges-made-outside-the-merge-step]].

## Triage note (2026-10-13)

Narrowed scope (triage 2026-10-13): Its follow-up rejects the default (Fisher p=0.37). The narrow rule (split only with no runnable check; release later stages after the stage-0 check; split after about 600 calls with no merge candidate) is not built. Blocked on the merged-flag task.
