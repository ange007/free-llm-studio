---
id: rig-review-2026-10-22-a-cheap-per-file-pass-finds-the-improvements-so-the-agent-reviewer-keeps-its-calls-for-blocking-questions
project: free-llm-studio
source: analysis
severity: minor
priority: P3
estimate_h: 5
depends_on: []
parent: rig-review-2026-10-22-non-blocking-findings-become-improvement-tasks
evidence:
  - "Acceptance (4) of the parent: an optional cheap per-file single-shot pass on a review-capable lane finds improvements, so the agentic reviewer spends its steps on blocking questions. Not built: the agent reviewer now lists improvements from what it reads anyway (brief.IMPROVEMENT_RULE: no call is spent looking for one), and the static one has the same key."
  - "The packet (rigcore/review/packet.py) already holds every changed file with line numbers, so a per-file pass has its input ready; its output would be `findings.improvement_findings` items, which the landing already keeps."
  - "Measure first: after a week read review_dropped.improvements_kept per merged task. If agent reviewers already give a few useful items per task, this pass is not worth its calls."
acceptance: "Measured: over the first 14 days after the improvements shipped, the share of merged tasks with at least one kept improvement, and how many of the improvement tasks the owner queued instead of rejecting. If that share is under half, a per-file pass (one completion per changed file of at most 400 lines, on a review-capable lane the gateway reports as free, its items tagged kind and fed to the landing as the static reviewer's are) is built and shown to raise it; if not, this task is closed with the numbers."
generated_by: operator
proposed_on: 2026-10-22
---

# A cheap per-file pass finds the improvements

Build it only if the agent and static reviewers leave the improvements list too thin; decide by the measurement above.
