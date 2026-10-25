---
id: rig-canvas-2026-10-25-ai-command-reads-the-price-class-after-an-image-rebuild
project: free-llm-studio
source: operator
severity: minor
priority: P3
estimate_h: 1
depends_on: []
evidence:
  - "Core 4355eed5 (pinned 2026-10-25, rig 9fe33c74) stamps a `price_class` on every gateway row. The rig half (rig-model-2026-10-22-unstamped-gateway-rows-read-as-money, acceptance 3) was written and tested (84 passed) but rig-ship refused it: devtools-stacks/canvas-workspace/ai_command.py and ai-tasks.json are baked into the agent sandbox image (/usr/local/lib/rig)."
  - "The ready patch: docs/TASKS/evidence/2026-10-25-ai-command-price-class.patch (lane_is_priced reads model_info.price_class, a row without one falls back to its cost fields; `paid_lanes` removed from ai-tasks.json; tests/test_ai_command.py rewritten for it)."
acceptance: "The patch is applied, the agent sandbox image is rebuilt the way the rig documents for baked files (docs/OPERATOR.md, the image section), the new image's md5 of ai_command.py matches the repo, rooms keep working (one room dispatched end to end), and `ai.allow_paid` off refuses a lane with any non-free row live."
generated_by: operator
proposed_on: 2026-10-25
---

# ai_command reads the gateway's price class (needs an image rebuild)

The core now stamps every row with a price class; ai_command still decides "paid" from a hand-kept lane list plus cost fields.
The change is ready as a patch; it waits for a sandbox image rebuild, which rig-ship does not do.
