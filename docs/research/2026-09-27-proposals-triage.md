---
title: 2026-09-27 proposals-backlog triage
generated_by: claude-opus-5.5
proposed_on: 2026-09-27
---

# 2026-09-27 proposals-backlog triage

A pass over `docs/TASKS/proposed/` per the owner's 2026-09-27 approval, following the `rig-proposals`
skill. Worktree rebased onto `origin/main` throughout; no rebase was ever needed (this checkout stayed
current commit-to-commit). Two other agents pushed to `main` during this pass (a panel review-list
feature and a bridge fix); neither touched a file this pass read or closed.

Live-host access this session was narrower than the skill assumes: from this Windows sandbox, direct
ssh reached only the app host (VM 105, `192.168.1.247`) and, via the Windows OpenSSH binary, the
hypervisor (`serv1`, `.152`). The gateway (LXC 104, `.162`) and devtools host (LXC 109, `.232`) refused
this session's key directly and via every jump tried. The hypervisor **could** reach the local-model
host (`.112`) by ssh, and could `curl` the gateway's health endpoint and the panel's dashboard API
(`:8099`) over the LAN, which supplied some live facts (panel room/task state) but not `config.yaml`,
`providers.yaml` or gateway journals directly. Every close below rests on one of the two methods the
skill allows: a commit on `origin/main` whose diff was read, or the current repo state of a file that
is regularly synced from the live host (noted explicitly where that is the evidence). No close in this
pass rests on a live-today gateway/devtools measurement, because this session had no route to take one.

## Counts

- Drafts present in `proposed/` at the start of this pass: 158, plus 2 filed by other agents during it (160 total encountered)
- Closed as **done**: **20**
- Closed as **superseded**: 0
- Closed as **rejected**: 0
- Left open in `proposed/`: **140**

Zero rejections/supersedes is a real finding, not an oversight: nothing this pass read was a stale
duplicate or a wrong hypothesis worth actively closing that way. The backlog's own writers (mostly
`measurement`/`analysis` passes, each reading the live system before filing) are accurate more often
than they are wrong; the waste in this backlog is drafts sitting past their own documented fix, not
drafts that were never true.

## Closed as done (20)

Each carries its own `outcome:` field with the specific commit or re-read fact; only the one-line
summary is repeated here.

| id | why |
|---|---|
| `rig-model-2026-09-15-mistral-large-2512-is-not-in-our-subscription-tier` | config.yaml re-plan (`ceaafe4` (archive: «fix: the gateway's limits are the providers' own, per model»), 09-24) removed the model; re-verified absent |
| `rig-model-2026-09-15-reasoning-paid-value-is-outside-the-minimax-m3-deny` | same commit removed the whole `reasoning-paid-value` block |
| `room-delegation-02-the-bridge-ships-subagent-definitions-that-cannot-run` | `room-delegation-04`'s 09-22 live proof satisfies its acceptance |
| `room-delegation-04-the-subagent-runs-and-gets-the-encrypted-key` | already `status: resolved` in-file with a live 09-22 proof; just never moved |
| `rig-autodispatch-2026-09-22-the-budget-gate-cannot-refuse-and-never-learns-which-lane` | file's own "Fixed, 2026-09-22" section, dry-run proofs, `e6bbcdd` (archive: «fix: the budget gate refuses per lane, and can refuse at all»)/`a936bb0` (archive: «fix: two small, safe pieces of the budget-gate finding») |
| `rig-bridge-2026-09-22-a-lane-that-dies-inside-a-fallback-chain-is-never-waited-for` | `4a42c3d` (archive: «fix: two more wordings for a lane that cannot answer, split by what…») added both wordings, one to lane-wait, one to quota-switch, deliberately |
| `rig-canvas-2026-09-21-a-room-cut-off-mid-call-stays-running-and-cannot-be-revived` | `stall_watch()` installed and proven live, per the file's own record |
| `rig-canvas-2026-09-22-the-model-list-call-sends-the-encrypted-key` | `feb7f8e` (archive: «fix: the model-info call decrypts its key too») + `6388f65` (archive: «canvas 1.18.0 -› 1.21.0, and the model-info cipher shim is live») activation: 401s 265/day → 0, measured |
| `rig-canvas-2026-09-16-a-room-can-run-13-hours-and-315-calls-with-no-commit-and-nothing-notices` | scoped to analysis-only by its own acceptance; delivered and acted on the same night |
| `rig-autodispatch-2026-09-22-the-purse-guard-blocks-free-work-too` | fixed same day, `7fc99d3` (archive: «fix: the purse only blocks when free capacity is gone too»), still the current behaviour on re-read |
| `rig-apphost-2026-09-22-a-demo-stack-answers-on-its-port-and-not-through-traefik` | file's own "Status" section: fixed, proven with matching status/bytes/md5 on the LAN |
| `rig-model-2026-09-22-six-subscription-routes-outlive-the-step-off-paid` | fixed and proven on the real 2026-09-22 step-off |
| `rig-model-2026-09-23-two-hundred-rated-models-are-lost-to-name-matching` | fixed and proven on 104; 201/210 rated vs a 150 threshold |
| `rig-model-2026-09-24-openrouter-free-suffixed-deployments-hang-the-router-on-a-mapping-error` | `b529159` (archive: «patch: three gateway fixes, proven against real litellm, not yet…») installed 09-26, repo synced by `d56037f` (archive: «sync: the repo copies of three gateway files catch up with what…») 09-27 |
| `rig-portability-2026-09-22-five-scripts-bypass-etc-rig-conf` | file's own "Status" section: all five fixed, md5 parity on three live hosts |
| `overseer-opus-2026-09-13-the-401s-are-the-panels-own-key-blob-not-a-deployment-credential` | same root cause as the canvas close above |
| `overseer-opus-2026-09-13-the-weekly-replan-ran-on-a-post-reboot-view-and-pinned-two-lanes-to-a-paid-provider` | resolved same day, `07bba1b` (archive: «rig-model-36: the weekly plan refuses a catalogue it knows is…») |
| `overseer-opus-2026-09-13-00-summary-this-pass-against-the-rig-overseer-drafts` | its adjudications are all resolved; its process ask is what this triage pass and the new panel review page now do |
| `rig-tools-01-rooms-are-told-about-code-index` | `8a56319` (archive: «rooms are told about code-index, and thirty steps is now a fair ask»), DISPATCH_NOTES carries the text, still present today |
| `rig-tools-2026-09-22-nothing-can-answer-where-is-this-class` | `code-index` is built exactly to this analysis's spec |

## Recommended for the queue

Ranked by severity, then by how much they unblock. Each line names the fact behind it; these are the
drafts this pass actually read in depth and judged still true.

**Critical**

1. **`rig-bridge-2026-09-22-a-reviewer-is-watched-by-nothing`** — the respawn cap landed and is proven
   (`rig/.reviewer-respawn-cap.py`), but a reviewer still has no binding (no lane-wait, no quota
   tier-switch, no condense) and no minted room key. Blocks: any review that dies on a missing lane gets
   no recovery at all.
2. **`rig-bridge-2026-09-24-the-bridge-does-no-room-work-without-a-bot-token`** — partly covered
   (`d0724a9` (archive: «fix: the panel is where a room's card lives, and a merge says what…»)): a tokenless rig now merges/refuses from the panel and shows the result. Comments, the
   Rooms-tab review button, `mergeok` reaching `close_task_on_verdict()`, the conflict collector and
   stale-decision visibility are all still unproven per the file's own "Status" note.
3. **`rig-bridge-2026-09-27-a-running-room-has-no-ceiling-once-given-more-steps`** — fresh finding
   (today): `maybe_auto_handover()` only fires on `finished`/`error`; a room given more steps once and
   still running past a second threshold has no re-check at all. Named live example (`af4b7d15`, 65.6h,
   385/300 iterations) is presumably still running or was handled by hand.
4. **`rig-host-2026-09-22-a-vhost-worker-in-nfs-reclaim-deadlocks-the-app-host`** — detection, alerting
   and a guarded recovery script are installed and proven; the structural fix (stop `serv1` mounting VM
   105's own NFS export, or `vers=3`) needs a maintenance window with every room stopped, which the file
   itself says has not happened. Blocks: the only known lever against a full-hypervisor deadlock.
5. **`rig-host-2026-09-22-the-canvas-can-start-bound-to-an-empty-directory`** — no fix found. A silent
   wrong-filesystem start is still possible on any 109 reboot that races the NFS mount.
6. **`rig-model-2026-09-22-a-half-hour-cap-cannot-guard-a-twenty-a-day-quota`** — only a secondary
   mitigation landed (`already_parked()`, fewer redundant restarts, `99547ef` (archive: «fix: the gateway restarts for what the proxy reads, not for every…»)); the core ask (a pre-call
   hook or proportional sampling that bounds spend at the allowance instead of 17x it) is unbuilt.
7. **`rig-model-2026-09-22-the-allowance-counter-cannot-see-a-real-quota-refusal`** — the cooldown half
   is closed (`usage.json` carries `cooldowns`, `budget_ok()` refuses a cooled lane by name); the counter
   half (Google's per-model `model_capacity` vs the provider-wide `capacity` the counter actually reads)
   is untouched, per the file's own "Progress" note.

**Major**

8. **`rig-canvas-2026-09-27-half-a-rooms-steps-go-to-re-reading-files-it-already-read`** — fresh finding:
   13.5-52% of tool actions across six large rooms are redundant `view` calls, one file re-read 125-154
   times in a single room.
9. **`rig-canvas-2026-09-27-one-tool-observation-can-blow-past-the-context-window`** — fresh finding:
   two calls in one room hit 253k/284k tokens against a 262k context window and a 70k condenser trigger;
   the condenser only checks between turns.
10. **`rig-canvas-2026-09-22-a-deleted-worktree-500s-every-event-route-for-its-room`** — panel visibility
    fixed (`fail_unread` pill); the underlying 500 and `room-outcome-audit` reading `None` as "cannot be
    helped" (a hold on a room its own classifier once called unhelpable by retry) still stand.
11. **`rig-canvas-2026-09-22-switch-llm-answers-200-and-does-nothing`** — real bug in the bridge's quota
    recovery branch: a re-lane that silently does not take burns all 4 recovery attempts and reports
    success.
12. **`rig-canvas-2026-09-22-a-room-cannot-see-how-much-budget-it-has-left`** — unbuilt `pre_tool_use`
    hook idea; well-scoped, real (609-event room that never edited source).
13. **`rig-panel-2026-09-23-a-panel-room-can-start-without-its-branch-tag-and-then-never-reaches-its-ending`**
    — dispatch half fixed and proven on three real pilots reaching a card; `goal-watch`'s own fallback
    for a finished room whose tags already lack `branch` is still open, per the file's own note.

**Worth a ten-minute check before treating as closed** (not closed here; "probably fixed" is not enough)

14. **`rig-canvas-2026-09-15-the-canvas-model-info-probe-fails-254-times-a-day-and-says-nothing`** — the
    same call site (`_get_model_info_from_litellm_proxy`) that `feb7f8e` (archive: «fix: the model-info call decrypts its key too»)/`6388f65` (archive: «canvas 1.18.0 -› 1.21.0, and the model-info cipher shim is live») fixed for the canvas's
    own `/v1/model/info` polling is also what `_candidate_vision_profiles()` hits; very likely fixed as a
    side effect, but this file's specific before/after (zero rows from one call to the vision sweep) was
    never itself re-measured, and the keyless third of its original 254 may not be touched by a
    ciphertext-only shim.
15. **`rig-host-2026-09-22-the-local-model-shares-a-container-with-the-proxy-every-room-needs`** — fully
    built and isolated (own LXC 110, iGPU passed through, old runtime removed from 104 "on the owner's
    word"), memory/health isolation measured. Only the acceptance's literal clause — a latency proof
    taken during a real room turn, not `/health/liveliness` — was never captured.

**Minor** (real, unbuilt, cheap)

16. `rig-canvas-2026-09-16-forward-the-no-commit-ladder-to-the-panel` — Phase 3 of a plan whose Phases
    1-2 are confirmed built; panel forwarding not confirmed.
17. `rig-canvas-2026-09-22-a-skill-triggers-on-the-rigs-own-boilerplate` — one word (`sandbox`) in a
    skill's trigger list matches the rig's own standard dispatch notes; narrow the trigger list.
18. `rig-canvas-2026-09-22-nothing-notices-if-the-subagent-cipher-shim-stops-loading` — the shim we
    confirmed live in this pass (closing two other drafts) has no monitor of its own.
19. `rig-canvas-2026-09-23-a-tree-registered-from-devtools-is-pruned-by-the-next-room` — latent
    mount-spelling risk, not exposed live as of its own 09-23 audit.
20. `rig-canvas-2026-09-23-rooms-outside-bridge-and-panel-keep-the-vendored-base` — unbuilt; a pilot
    harness bypasses the working-branch rule.
21. `rig-panel-2026-09-15-a-saved-provider-that-can-never-answer-still-reads-as-saved` — the underlying
    `copilot-signin` bug it also names is separately fixed (`62254c5` (archive: «rig-panel-75: two real bugs caught by the owner actually trying it…»)); the card's own display/dating
    problem (stale results from a different button rendered as current) is unbuilt.
22. `room-delegation-03-the-reviewer-stays-a-separate-conversation` — no fix found for its acceptance
    (a reviewer whose creation fails on a briefly-unavailable lane is retried or falls back).
23. `room-delegation-00-a-lane-has-a-seat-count` — unbuilt design; still independently justified per its
    own 2026-09-21 update even with subagents now working.

## Questions for the owner

Batched; each is one sentence with the options, per the skill.

1. **Free-llm self-repair sandbox** (`free-llm-self-repair-00/01/02/03`, owner-request, critical/major) —
   a full design (per-room throwaway LXC, a one-time clone of `/srv/git/free-rig.git` with `origin`
   removed) exists and nothing is built; build it now, defer until this rig needs a rig-side fix again,
   or drop the idea.
2. **General subagent delegation given the pilot's result** (`room-delegation-00`, `room-delegation-01`,
   owner-request) — the 2026-09-24 pilot's "named in brief" arm finished **0 of 9** sub-agent runs (vs 3
   of 4 for no delegation and for `write_code`); keep building seat-counts and general `TaskAction`
   delegation on the current mechanism, or wait for a working sub-agent shape first (see next item).
3. **The trimmed sub-agent pilot** (`rig-canvas-2026-09-24-a-subtask-with-a-fresh-context-and-its-own-test-loop`,
   owner, status already `piloted, not enabled`) — first requests hit the ~7k token target, but the
   sub-agent's own context fills in 3-8 calls from edit-echoes and untrimmed test output; iterate on the
   context-trimming follow-up (`rig-canvas-2026-09-24-the-implementer-fills-its-context-in-five-calls`)
   and re-pilot, or drop the approach.
4. **PHP test support for sub-agents** (`rig-canvas-2026-09-24-a-sub-agent-cannot-run-php-tests`) — tied
   to #3: if the sub-agent approach continues, give the definition the serverkit MCP tools (cost: schema
   on every sub-agent call) or install a PHP CLI in the canvas image (cost: a second PHP runtime that can
   drift from the app host's).
5. **Eight specific agent-made commits** (`rig-canvas-2026-09-23-agent-made-commits-and-pushes-to-review`)
   — the file's own acceptance is "the owner decides per item: keep, revert, or drop the branch" for
   commits on kontrl/php-foundation/@foundation/JQueryFormStyler-Modern master/main/dev, some with no
   room left to attribute them to.
6. **Passwordless sudo in the canvas** (`rig-canvas-2026-09-23-the-agent-has-passwordless-sudo-in-the-canvas`)
   — remove it (with another path for the package installs that currently rely on it) or keep it and
   document what it means for every in-container guard; the file states this is the owner's call first.
7. **Canvas secret key echoed into a transcript** (`rig-canvas-2026-09-23-the-canvas-secret-key-was-echoed-into-an-agent-transcript`)
   — does a workstation transcript (outside MEGA, never committed) count as exposure; if so,
   `OH_SECRET_KEY` needs rotation, which folds into the rotation already owed per the `keys-on-the-mega-mirror`
   memory note.
8. **BenchLM licence in the public core** — carried over from the now-closed
   `rig-model-2026-09-23-two-hundred-rated-models-are-lost-to-name-matching`: BenchLM's data is CC
   BY-NC 4.0 as of this reading; keep the fetcher in the public `free-llm-core` with attribution, or move
   it to the private rig only (a fresh core install then gets much thinner ratings — BenchLM is 442 of
   812 index keys).

## Still open, not verified

The bulk of the backlog. This pass did not re-measure these individually — no fresh live fact, no diff
read — beyond what each draft's own frontmatter already states. Listed by area so the next pass can
pick a slice; severity is each file's own self-assigned value, not re-judged here.

- **rig-model** (43 remaining): 1 critical already covered above is not repeated; the rest span
  fallback-chain races, planner/repair-pin churn, per-service limit shapes, bench/quality-index upkeep,
  and several `2026-09-23` gateway-restart/repair findings that may share a root cause with the fixed
  `litellm-reload` digest work (`99547ef` (archive: «fix: the gateway restarts for what the proxy reads, not for every…»)) but were not individually checked against it this pass.
- **rig-host** (17 remaining): deploy-idempotency, hypervisor-only tooling, the pie-js/kontrl worktree
  and NFS-adjacent findings not already covered above.
- **rig-panel** (13 remaining, excluding the four 2026-09-26/27 protected ones): provider-card and
  deny-list display gaps, per-task lane/profile mismatches, and three `claude-opus-5.5`-authored
  2026-09-24 findings about panel/Telegram parity that were not cross-checked against the same-day bridge
  work this pass did read.
- **rig-bridge** (9 remaining, excluding the two protected ones): Telegram-gate emptiness, card
  verdict/cause display, the per-room-guard/Telegram-topic coupling, and three fresh `2026-09-27`
  findings (refusal-streak retry, workspace-of-packages gate, conflict-proposal truncation).
- **rig-overseer** (7): several `rig-overseer`-authored diagnostic requests and the overseer's own
  night-to-night dedup problem.
- **rig-apphost** (6, excluding the protected core-lag one): demo rebuild triggers, owner-committed demo
  files, sk-run/ServerKit export, font toolchains.
- **rig-repo** (2, excluding the protected core-lag one): a self-uncommitting task file, missing
  `.gitattributes` policy.
- **Single-item areas**: `pie-js` (dead example links), `rig-core` (a fresh gateway missing half of what
  install.sh installs — the migration-ledger half is already closed per the file's own record, units/
  drop-ins/timezone are not), `rig-docs` (Telegram framed as mandatory), `rig-skills` (a lost executable
  bit silently skips the skills-snapshot refresh).

Every one of these is a candidate for the next pass; none was found wrong or duplicate, so none is
rejected or superseded by default — they are simply not re-verified today.

## Commits (this pass)

| commit | closes |
|---|---|
| `72d4ca5` (archive: «triage: close 9 (done 9) - already-fixed…») | 9 closes: gateway/bridge/canvas/subagent |
| `b060565` (archive: «triage: close 2 (done 2) - purse guard and demo-stack routing already…») | 2 closes: purse guard, demo-stack routing |
| `cf3a7fe` (archive: «triage: close 3 (done 3) - subscription step-off, model ratings…») | 3 closes: subscription step-off, model ratings, openrouter mapping |
| `469b50b` (archive: «triage: close 4 (done 4) - rig-portability and three stale…») | 4 closes: rig-portability, three overseer-opus drafts |
| `4022ec9` (archive: «triage: close 1 (done 1) - rooms are told about code-index») | 1 close: code-index dispatch notes |
| `65a9b96` (archive: «triage: close 1 (done 1) - the symbol-index design doc is built and…») | 1 close: symbol-index design doc |
