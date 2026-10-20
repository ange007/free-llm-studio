---
id: rig-model-2026-10-04-a-presiding-service-for-planning-and-review
project: free-llm
source: owner
severity: important
evidence:
  - "Owner, 2026-10-04: 'we will have a strong (likely paid) model later; OpenCode is connected but its quota is
    spent now. For now get the most out of free models, but prepare the scaffold: a setting and logic like last
    chance, to pick a specific service that is the priority for these actions.'"
  - "docs/research/2026-10-04-design-review-of-the-next-changes.md recommends spending on single-shot planning,
    splitting and review - one good answer is worth a lot there - and not on coding rooms, which make hundreds
    of calls."
  - "Today the splitter (rigcore/split.py, installed 9d4d98d (archive: «docs: the check and the pre-dispatch split are built, with outcomes»)) asks `strong`; the reviewer choice
    (rigcore/review/independence.py) rotates over free lanes and never considers a paid one; a future scout would
    ask `strong` too. There is no way to say 'this service presides over these three jobs'."
  - "The model for the mechanism exists: `last-chance` (last_chance.py, last_chance_gate.py, last-chance-scrub,
    the planner lane `last-chance` in model-plan, the panel card fields in rigcore/panel/providers.py and
    review-panel/pages/providers.html, provider-apply). It is a provider mark with a queue place, a lane built from
    the marked providers, a gate that admits one caller, and a spend line."
  - "Owner correction, 2026-10-04 (via the operator): with no lead provider marked, `lead` must NOT simply alias
    `strong`. It is built from the strongest FREE models by rating, even slow ones, with a 300 s timeout per call:
    single-shot thinking (split, review, scout) tolerates minutes. Candidates today, by AA intelligence: glm-5.3
    (45) and kimi-k3 (44) on NIM, deepseek-v4-pro/flash (36/35) wherever served free, qwen3.8-27b (34) on
    openrouter :free. Order the chain by rating, different providers as fallbacks. Room-oriented denials (glm-5.3
    denied for slowness or refusal on room lanes) do not apply to `lead`; only real incapacity does (no tools,
    context too small, 404/410/401/402). A marked lead provider still goes first, the free chain follows it."
acceptance: "(1) Panel card: a provider gets a `lead: true` flag and an order number on its card, saved through the
  same request path as `last_chance`, with a status line; a provider may be both lead and last-chance only if the
  owner sets both, and the card shows a warning. (2) Lane: model-plan builds lane `lead` (with -fbN) from the lead
  providers' tool-capable models in the configured order, with a request cap fit for single-shot planning (about 80k
  input) and a step timeout of 300 s. (3) Fallback: with no lead provider marked, `lead` is built from the
  strongest free models by rating (slow ones included, 300 s, only real incapacity rejects, different providers as
  fallbacks) - not an alias of `strong`; a marked provider goes first and the free chain follows. (4) Callers use
  `lead`: the splitter, the reviewer choice (lead counts as a candidate reviewer lane, its model known from the
  lead lane's head) and a future scout; rooms that write code never get it. (5) Gate: a gateway check like
  last_chance_gate allows lane `lead` only for the rig's single-shot callers (its own key or key alias); room keys
  are refused and logged. (6) Money guard: a paid lead provider spends under its own `usd_day` cap and the existing
  openrouter-watch / opencode-usage purse logic applies; the panel shows the lane's spend per caller kind (split,
  review, scout). (7) Tests: no lead marked gives a lead chain headed by the highest-rated free model with timeout
  300 and leaves every other lane's routing unchanged; lead marked: split and review use it; a room key is refused
  on `lead`; the order is respected; lead + last-chance shows the warning. Idempotent anchored install scripts in
  rig/ with backups and drift checks."
generated_by: owner
proposed_on: 2026-10-04
---

# A presiding service for planning, splitting and review

Scaffold only. No provider is marked lead by this task: the owner does it on the panel when the strong model is
there. Until then `lead` is the strongest free models, which already improves the three single-shot jobs over
`strong` (a 90 s step budget, a room-shaped pool) without spending anything.

Design notes written before the build:

- Policy shape: `lead: {basket: place}` in providers.yaml, exactly like `last_chance:` (basket name or registry id,
  `false` is off, a bare `true` goes to the back, ties by name). `last_chance.queue/baskets/names_of` take the block
  name so both blocks are read by one parser.
- Lane `lead` is planned beside the room lanes but not by their pipeline: no twin reordering, no pin, no probe (a
  probe of a paid lead model is a purchase), no standby weight. Eligibility is `lead_eligible`, which asks
  `denied()` with the lane's own name (so a deny scoped to the room lanes stays silent) and then only real
  incapacity.
- A lead-only provider (marked lead, not otherwise enabled) is kept out of every room lane. A provider that is
  already enabled keeps today's room-lane behaviour; the lead mark adds the lane, it does not take anything away.
- The gate refuses any key but `oh-telegram-*` (the bridge key, which rig-autodispatch also uses - measured in the
  spend log: 52 `bridge` and 9 `rig-autodispatch-split` rows under `oh-telegram-1785886085`), `rig-lead` and
  `LEAD_CALLER_ALIASES`. The reviewer therefore runs a review on `lead` as the one-completion static review on the
  bridge key, never as an agent room (a room key would be refused); the agent-room fallback pool excludes `lead`.
- `chain_deadline` gives a request for `lead`/`lead-fbN` 900 s instead of the room's 240 s: three 300 s links.

## Outcome (rig, 2026-10-04)

Built on branch `worktree-agent-ab9e4f4b7b4cd18c4` (based on origin/main 9d4d98d (archive: «docs: the check and the pre-dispatch split are built, with outcomes»); code commit 909515a (archive: «feat: the presiding service - a lead lane for single-shot planning…»)), not yet installed.
No provider is marked lead.

- **Policy and lane.** `lead: {basket: place}` in providers.yaml, parsed by the same `last_chance.queue/baskets/names_of`
  (they take the block name). `model-plan` plans the lane `lead` (+ `-fbN`) beside the room lanes: marked lead providers first
  in the owner's order (3 models each, best first), then the strongest FREE models by rating (2 per provider, neighbours on
  different providers, chain of at most 8), 80000-token requests, 300 s timeout on every row of the lane. With nothing marked the
  lane is the free chain alone - headed today by whichever free model rates highest, not an alias of `strong`. `lead_eligible`
  asks `denied()` with the lane's own name (a deny scoped to the room lanes stays silent) and then only real incapacity: no
  tools, context or provider request cap under 80k, 404/410/401/402 probe or triage verdicts, no key, wrong modality. Never
  probed (a probe of a paid lead model is a purchase), no twin/pin/standby reordering. A lead-only provider is kept out of every
  room lane. A priced lead row is offered only while the provider's `paid:` switch is on (openrouter-watch / opencode-usage turn
  it off at the cap or a spent purse) and never when its purse is spent.
- **Both marks.** A provider may be lead and last chance only if the owner sets both; `last_chance._offenders` lets such a
  provider sit in `lead` too and still flags it everywhere else. The card shows the warning (`data-leadwarn`) and provider-apply
  says it in the saved sentence.
- **Panel.** Card: switch, place, status line, per-caller-kind spend line (split / review / scout), both-marked warning. Saved
  by the same button in the same request (`lead`, `lead_order`) through `provider_request` and `provider-apply.set_lead`
  (comments kept, an unmarked "off" save writes nothing). `usage.json` gains `lead` (queue + spend per provider and caller,
  day and week).
- **Gate.** `lead_gate.py` (callback listed first): `oh-telegram-*` (the bridge key rig-autodispatch also uses; measured in the
  spend log), `rig-lead`, and aliases in `LEAD_CALLER_ALIASES` are admitted; room keys, the last-chance rung key, the master
  key and keyless callers get a 403, a journal line and a line in `/var/lib/litellm/lead-refusals.jsonl`. Fail-closed for
  `lead`. `chain_deadline` gives `lead`/`lead-fbN` a 900 s chain budget (three 300 s links) instead of the room's 240 s.
- **Callers.** `rigcore.split.LANE = "lead"`, one retry on `strong` for a 400/403/404 (lane not installed or key refused),
  caller names `rig-autodispatch-split` and `lead-scout` in the spend log. The reviewer: `lead` heads `REVIEW_POOL`, wins
  among independent, at-least-as-capable lanes, may be paid; a review on `lead` is the one-completion static review on the bridge
  key (`run_static_review(lane=...)`, caller `lead-review`, 600 s); the agent-room fallback pool (`AGENT_POOL`) excludes it.
  Coding rooms keep their own lanes and keys.
- **Tests.** `tests/test_lead_lane.py` (32), `tests/test_lead_install.py` (8), `tests/tier3/test_lead_card_rendering.py`
  (4 x 2 viewports), one assertion in `test_task_split.py` (plan record lane `lead`). Tier 1 on 109 (slot `lead`): whole suite
  passes; tier 2: 32 passed; tier 3 once, directly in the slot: 72 passed, 2 skipped. Against the pre-change sources 31 of the
  32 `test_lead_lane.py` tests fail (21 failed, 10 errors); the one that passes is the "no lead lane means the reviewer is
  unchanged" guard.
- **Install.** `rig/.presiding-service-for-planning-and-review-gateway.py` (104) and `...-devtools.py` (109): anchored hunks,
  `.bak-<slug>` copies, live md5 printed against origin/main, exit before writing on any missed hunk. Live md5 of every target
  matched origin/main 9d4d98d (archive: «docs: the check and the pre-dispatch split are built, with outcomes») when written.
