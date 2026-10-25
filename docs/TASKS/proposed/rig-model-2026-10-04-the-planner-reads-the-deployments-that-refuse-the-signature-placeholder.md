---
id: rig-model-2026-10-04-the-planner-reads-the-deployments-that-refuse-the-signature-placeholder
project: free-llm-studio
source: agent
severity: minor
status: proposed
depends_on: []
evidence:
  - "strip_thinking.py (rig/thought-signature-400-gateway.py) keeps /etc/litellm/continuation-signatures.json: a row per deployment that
    answered 400 'Function call is missing a thought_signature'. From then on its history is sent with Google's documented placeholder.
    A deployment that refuses even the placeholder gets `placeholder_rejected: true` in its row and is no longer given it."
  - "Measured 2026-10-04 with three real calls on LXC 104: both deployments that failed 37 times in 7 days (gemini-flash-lite-latest,
    gemini-robotics-er-2-preview) answer normally once the placeholder is in, so today no row is marked rejected and none is unfit."
  - "model-plan was being changed by another agent when this was written, so the planner side was not touched."
acceptance: "model-plan reads continuation-signatures.json and treats a row with placeholder_rejected as an agent_unfit verdict for
  that deployment (reason: 'refuses a tool call with no thought signature, placeholder included'), through the same verdict store as
  the other evidence-based unfit marks, with a test that a rejected row moves the model below the fit ones on an agent lane and a row
  without the flag does not."
generated_by: claude
proposed_on: 2026-10-04
priority: P2
estimate_h: 3
triage: "strip_thinking.py:349,384 write/read `placeholder_rejected`; nothing in modelplan/ reads continuation-signatures.json (2026-10-13)"
---

# The planner reads the deployments that refuse the signature placeholder

Why: the only deployments for which the placeholder is not enough are unfit for a multi-turn tool lane, and that is known from evidence
(the same 400 with the placeholder already in the history), not from a name. The gateway records it; the planner does not read it yet.
