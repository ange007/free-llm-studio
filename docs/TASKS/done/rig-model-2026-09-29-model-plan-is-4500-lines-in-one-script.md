---
id: rig-model-2026-09-29-model-plan-is-4500-lines-in-one-script
project: free-llm
source: measurement
severity: minor
evidence:
  - "devtools-stacks/litellm/model-plan at origin/main: 4,502 lines, 241 KB. It is shared with free-llm-core (allow-listed as de-personalised), so every fix is ported by hand as a patch (2026-09-28: 65166fa (archive: «fix: model-plan selection tests stop reading the host's live files») -> core 0d4d66f; model-guard 5197f94 (archive: «fix: model-guard stops pausing the rig for a gateway that was only…») -> core 381d999)."
  - "free-llm-core already has lib/ (rating_match.py) for shared code."
acceptance: "model-plan is split into modules in core's lib/ (catalogue and eligibility, scoring, lane planning, config rendering, the verify/apply CLI). The rig's copy imports the same modules instead of carrying a patched fork, so a fix lands once and the parity test compares small modules. `model-plan --verify` output is byte-identical before and after on 104; tests green in both repos."
generated_by: measurement
proposed_on: 2026-09-29
---

# Model plan is 4500 lines in one script

Owner, 2026-09-29: which other files should be optimised and split. Found while sizing bridge.py (rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app). Start once that one is under way, and move one piece per commit.

## Closed 2026-10-13 (triage): done

Evidence: model-plan now 230 lines; logic in modelplan/ (22cd4f8f (archive: «model-plan split S6: eligibility and lane_rules (levels 4 and 5) move…»), S6)
