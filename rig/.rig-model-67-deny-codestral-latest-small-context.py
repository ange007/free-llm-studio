#!/usr/bin/env python3
"""rig-model-67: reasoning-fb5 (openai/codestral-latest, llm7, context 32000) was 4-30x smaller
than every other member of the reasoning chain (131072-1000000) and failed a completely ordinary
34411-token request with ContextWindowExceededError once the rest of the chain was rate-limited
(room pie-js-15, 2026-09-13 23:22-23:24). eligible() in model-plan only checks a model's context
against the single global min_context (25000), so nothing prevented a 32k-window model from being
picked for reasoning, code, plan, review or plan-paid - lanes whose real traffic runs to this
profile's 70000-token condensation threshold.

Denies codestral-latest (llm7) for those five tiers only, leaving it available in fast/bulk, whose
declared request_tokens (6000) sit comfortably inside its window, and leaving the separate
mistral/codestral-latest deployment (context 256000) untouched.

This script documents the change already applied live and re-planned (`model-plan --apply --write`)
on 2026-09-14 - it is not idempotent-installable against a fresh providers.yaml the way most of this
rig's patch scripts are, because providers.yaml is hand/auto-edited continuously and this repo's copy
of it is a periodic snapshot, not a template this script rewrites. Kept for the audit trail: the entry
below is what was added, verify it is still present (or superseded) rather than re-running this file.
"""

DENY_ENTRY = {
    "codestral-latest": {
        "reason": (
            "auto: context 32000 (llm7) is 4-30x smaller than every sibling in "
            "reasoning/code/plan/review (131072-1000000) - hit ContextWindowExceededError on an "
            "ordinary 34411-token request, room pie-js-15, 2026-09-13 23:22-23:24 (rig-model-67). "
            "Left available in fast/bulk, whose requests run ~6000 tokens - well inside this window."
        ),
        "providers": ["llm7"],
        "tiers": ["code", "review", "reasoning", "plan", "plan-paid"],
    }
}

if __name__ == "__main__":
    import json
    print(json.dumps(DENY_ENTRY, indent=2, ensure_ascii=False))
