---
id: rig-model-77-auto-router-tested-live-and-not-adopted
project: free-llm
source: measurement
severity: minor
evidence:
  - "Owner asked to look at LiteLLM's auto-router / routing-plugin features (auto_router docs, discussion
    #32168, routing_plugins, the auto-router-stall-escalation blog post) as a possible replacement for
    part of this rig's hand-built routing machinery. A subagent's documentation-vs-code comparison
    (26-row mapping table against `model-plan`, `providers.yaml`, `rpm_gate.py`, `strip_thinking.py`,
    `bridge.py`'s tier ladder) concluded: the auto-router classifies *requests*, this rig's machinery
    classifies *models* - free allowances, measured per-provider RPM, permanent-refusal codes (402 vs
    429), paused windows with a UTC return date, liveness-pruned chains, and the 70k-token tool-call
    probe all have no native equivalent and are not in scope for a routing plugin's narrow interface
    (stateless removal from `candidate_models`, async-only, cannot mutate the request)."
  - "That research's own recommended first step - Step 0, zero-risk, no config change - was then run for
    real, live on the gateway (LXC 104, LiteLLM 1.99.0, endpoints confirmed present via `/openapi.json`).
    `POST /auto_router/validate_complexity_router_config` accepted a candidate config wrapping our four
    real tiers (fast/code/plan/reasoning) as SIMPLE/MEDIUM/COMPLEX/REASONING: `{\"valid\": true}`."
  - "Planned measurement (mining real prompts from `LiteLLM_SpendLogs` to classify) turned out to be
    impossible on this gateway: every row's `messages` column is `{}` - confirmed with a direct count
    (`SELECT count(*) WHERE messages IS NOT NULL AND messages::text <> '{}'` → 0). This gateway does not
    persist prompt content in the spend log. Substituted synthetic prompts sized to what `providers.yaml`
    already measured for real (`request_tokens: 70000` on plan/code/review/reasoning - rig-model-68, p75
    of 15 415 real work calls; `6000` on fast) - not arbitrary text."
  - "**The measured result, on `/auto_router/test_routing` with real-scale synthetic prompts (four
    ~82 750-token agent-shaped prompts, one ~10-token question):** the short prompt landed correctly in
    SIMPLE (score -0.1, signal `short (10 tokens)`). All four long prompts - despite four genuinely
    different tasks (a bug fix, a migration plan, a branch review, a multi-cause investigation) - landed
    in the **same** tier, COMPLEX, routed to the same model (`plan`): scores 0.425-0.575, signals `long
    (~82.7k tokens)`, `code (...)`, `reasoning (step by step)` on every single one. `code`'s task wanted
    MEDIUM and got COMPLEX; `reasoning`'s task explicitly asked to 'work out, step by step, why', wanted
    REASONING and also got COMPLEX. 2 of 4 happened to match only because their expected tier was already
    COMPLEX."
  - "The cause is visible in the classifier's own signal output: at real agent-traffic length, the
    heuristic's `code`/`reasoning` keyword signals fire on generic vocabulary present in *any* multi-step
    agent prompt (`git`, `request`, `step by step`), and the bulk of the token count comes from mechanical
    tool output (file paths, grep-shaped lines) that carries no differentiating signal at all. The
    classifier distinguishes 'short' from 'long' correctly; it does not distinguish *what kind* of long
    request this rig actually sends, because our four real lanes share the same shape (a system prompt, a
    task description, one or two large tool results) and differ only in the task description - a small
    fraction of the total text once real tool output is present."
acceptance: "answered: the earlier research's 'no, with two real exceptions' verdict holds, sharpened by a
  live measurement rather than left as documentation analysis alone - the auto-router's heuristic
  classifier, run against this rig's own real request shape rather than short synthetic examples, cannot
  tell our four agent lanes apart. No further adoption work is planned unless the classifier type changes
  (llm or custom) or the request shape changes (task description first, tool output appended rather than
  interleaved) - both untried and not currently justified by anything this measurement found."
generated_by: measurement
---

# Tested for real, not just read about: the classifier cannot tell our four lanes apart

The documentation research (kept in full in this session's record) already gave the structural reason to
expect this: LiteLLM's complexity router scores a *request*, this rig's `model-plan` scores a *model*, and
nothing in the live `RequestComplexityRouterConfig` schema (`dimension_weights`, `token_thresholds`,
`keyword_tier_rules`) has a slot for "this account's free allowance is spent" or "this provider 413s at
13k despite advertising 131k". That was enough to recommend against adopting it for the machinery this rig
actually depends on.

What this task adds is the one measurement worth taking before calling that settled: run the classifier on
prompts shaped like what this rig actually sends, at the length it actually sends them, and see whether it
would even pick the *right kind* of lane, setting aside everything else. It would not. Four different real
tasks - a bug fix, a plan, a review, a hard multi-cause investigation - built at this rig's own measured
`request_tokens: 70000` floor, all landed on the same tier and the same model. The heuristic's keyword
signals fire on words any agent prompt contains (`git`, `request`, `step by step`); the actual
differentiator - what the task is - is a few hundred characters inside a 330 000-character prompt, and the
classifier never gets to it.

This does not contradict the earlier research; it closes the one gap that research honestly flagged as
untested ("if step 0 looks sane, add one lane" - step 0 does not look sane) and removes the classifier from
consideration for *tier selection on real agent traffic* specifically, on top of the structural reasons
already found for everything else. Escalation keywords and `plan_mode_min_tier` remain free, real, and
untested features this rig still has no equivalent of, and stall-escalation is still worth watching once
the gateway reaches 1.101.0 - neither of those depended on this measurement.

## The two free features, tested live after this task first closed

- **`escalation_keywords` works, and is not what it looks like.** `POST /auto_router/test_routing` with
  the literal string `LITELLM ESCALATE` in the prompt moved SIMPLE to MEDIUM on both a short and a
  ~2600-token prompt (`signals: [..., "escalation"]`). But it did this **identically in a config that
  declared no `escalation_keywords` field at all** - the marker is a hardcoded convention in the heuristic
  scorer itself; the config field most likely only *adds* keywords to that built-in one, rather than being
  required to enable escalation at all. Worth confirming before depending on it as "our own" channel.
- **`plan_mode_min_tier` did nothing, in every phrasing tried** ("Enter plan mode. …", "Make a plan
  before answering: …") - all three stayed at SIMPLE, score and signals identical to the plain baseline.
  Most likely explanation, not confirmed: this reads a structural field a specific client sends (Claude
  Code's own plan-mode protocol, plausibly), not a keyword match inside the prompt text - so
  `test_routing`'s bare `prompt` string cannot exercise it at all. Untested further; not a "no", just
  unresolved by this method.

## What would change the answer, if anyone wants to spend more time here

Not tried, and not currently justified: `classifier_type: llm` or `classifier_type: custom` (a model or a
plugin doing the classification instead of the keyword heuristic) might read task content correctly even
inside a large prompt - at the cost of an extra call per request, which is real money on lanes already
measured to the cent (`max_step_cost: 0.004`). Also not tried: restructuring what gets sent to the
classifier - task description first and unclassified, tool output appended only after a decision, rather
than interleaved as a real agent transcript is. Both are real follow-ups, not blockers; this task closes
because the specific thing asked - "would the native router replace what we do" - has a measured no.
