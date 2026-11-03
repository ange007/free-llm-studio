---
status: done
closed: 2026-11-03
id: rig-model-2026-10-22-unstamped-gateway-rows-read-as-money
project: free-llm-studio
source: operator
severity: minor
priority: P2
estimate_h: 2
depends_on: []
evidence:
  - "Live 2026-10-25 evening: /model/info on 104 lists 167 rows, every one stamped (free 163, included 4) - point (4) holds; point (3) waits for the ai_command image rebuild (rig-canvas ai_command price-class task)."
  - "Read-only on LXC 104, `/etc/litellm/config.yaml` (2026-10-22, 123 deployments): `model_info.price_class` is on 77 rows (74 free, 3 included) and missing on 46: `fast` (7 rows), `snippet` (6), `last-chance` (8), and single-row aliases (`gemini`, `flash-25`, `flash-3`, `flash-lite*`, `gemma26`, `cheap`, `oss-groq`, `cloud-fast`, `critic`, `vision`, `auto`, `agent`, `image`, `image-pro`, `transcribe`, `minimax`, `smart-reserve`, `deep-review`, `*-local`, `*-was`, `nemotron-ultra-nim`, `gemini36`)."
  - "Since the bridge reads one price class (rig-bridge-2026-10-22-the-bridge-reads-a-lane-as-paid-from-provider-names) an unstamped row is `unknown`, which counts as money: an heir on `fast` is not inherited, `/tier paid` lists `fast` and `snippet`, `agent_lanes` offers them only with `allow_paid`."
  - "The old zero-cost rule read the pay-as-you-go `last-chance` rows (cost fields 0, no stamp) as free; the stamp is what tells it apart from a free row and from a subscription's included one."
acceptance: "(1) Every row the gateway lists carries `model_info.price_class`: the planner stamps the rows it writes, and the hand-written rows are either stamped by the same writer (`identity.price_class`) or dropped if nothing uses them. (2) `last-chance` reads `priced` (or `unknown`), never free. (3) `canvas-workspace/ai_command.lane_is_priced` reads `model_info.price_class` (a lane is priced unless every row is free) and `paid_lanes` is deleted from `ai-tasks.json`. (4) A read of /model/info on the live gateway: no row without a class."
generated_by: operator
proposed_on: 2026-10-22
---

# Unstamped gateway rows read as money

46 of 123 deployments in the live config have no `model_info.price_class`. They read as `unknown` (money) now, which is the safe direction but hides lanes the rig means to use freely (`fast`, `snippet`).
Stamp them where the planner writes them (or remove the unused ones), then let `ai_command` read the class and drop its list of lane names.

## Outcome (2026-11-03)

Closed as done for the core half, checked against core a848229. Acceptance (3), the `ai_command` half, is NOT done; it continues under its own task.

- (1), (2), (4): `litellm/modelplan/writer.py:467 stamp_price_class` (called from `modelplan/write.py:359`) stamps every row the planner did not generate, by `identity.price_class` from the catalogue row or the account and never from the row's own cost fields (so a pay-as-you-go `last-chance` row is not free); a row nothing can judge is `unknown`, counted as money. Core test `tests/price-class-every-row.py`. Live read in this file's own evidence: /model/info on 104, 2026-10-25, 167 rows, all stamped (free 163, included 4). Commits: baf8f55, 4355eed.
- Left: (3) `devtools-stacks/canvas-workspace/ai_command.py:142` `lane_is_priced` still reads `paid_lanes` from `ai-tasks.json:4`; both are baked into the sandbox image. Moved to `docs/TASKS/proposed/rig-canvas-2026-10-25-ai-command-reads-the-price-class-after-an-image-rebuild.md` (ready patch in docs/TASKS/evidence/).
