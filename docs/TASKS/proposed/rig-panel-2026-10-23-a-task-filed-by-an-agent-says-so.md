---
id: rig-panel-2026-10-23-a-task-filed-by-an-agent-says-so
project: free-llm-studio
source: review
severity: minor
depends_on: []
evidence:
  - "devtools-stacks/rig-core/rigcore/panel/taskwrite.py: the add-task door writes generated_by: owner for every task it files; on 2026-10-23 the vue-block-builder release agent filed three tasks through the panel and had to correct them to generated_by: agent by hand (vue-block-builder commit 03bef1f)."
acceptance: "The add-task door takes a generated_by (owner, agent, review, overseer) and the caller identity decides the default: a request with the panel token from rig-ops task_propose or an agent says agent, the owner signed in on the panel says owner; tests in tests/tier2/test_task_readiness_api.py (extend) cover both; run: rig/slot-test <slot> tests/tier2/test_task_readiness_api.py."
generated_by: review
proposed_on: 2026-10-23
priority: P3
estimate_h: 1
---

# A task filed by an agent says it was filed by an agent

The source of a task matters when the owner triages proposals; the door should not sign every task as the owner.
