# Independent structural review: is the rig this big for a reason? (2026-10-05)

The reviewer had no earlier part in this rig. The review was read-only:
- the code was read at `origin/rig-core-split` (`d78ca22` (archive: «fix: the autoroute removal leaves rig-notify to the critical-notices…»), the planned layout) and `origin/main` (`9749db4` (archive: «docs: the setup runbook describes any rig; one rig's journal moves to…»));
- live facts were read through rig-ops `sh` on devtools (109) and the gateway (104), all of them read-only: timer lists, the panel's `actions.log` and the bridge's log.

Nothing was run locally and nothing live was changed. The measuring scripts parse the code with `ast`/`tokenize`; they did not execute it. They were throwaway files in the git-ignored `.scratch/` (`capmap.py`, `history.py`, `dupfuncs.py`), so their method is described where each number is used. The incident-history task commits a reusable version of `history.py`.

This builds on three earlier reviews and does not repeat them:
- OR = `2026-10-03-independent-orchestration-review.md`;
- IR = `2026-10-04-orchestration-ideas-review.md`;
- PA = `2026-10-04-provider-specific-code-audit.md`.

Paths are relative to `devtools-stacks/` unless they start with `docs/` or `rig/`.

## The short version

**The rig is bigger than the owner thinks.** The measured figure is not 42k lines plus some scripts. It is about **118k lines** of non-test code and prose (shown below), plus 7.8k lines of panel front end, 52k lines of tests and 140k lines of one-shot patch scripts in `rig/`.

| tree (planned layout) | files | lines | of which comments and docstrings |
|---|---:|---:|---:|
| `rig-core/rigcore/` | 108 | 42,082 | 9,971 (24%) |
| `litellm/` (gateway scripts and callbacks) | 82 | 35,007 | 8,206 (23%) |
| `host-scripts/` | 73 | 25,252 | 5,564 (22%) |
| `app-host-scripts/` | 13 | 6,570 | 1,316 (20%) |
| `canvas-workspace/` (in-room hooks and tools) | 19 | 4,063 | 803 (20%) |
| other (MCP servers, skills tooling, local model) | ~22 | ~4,900 | |
| **total** | **~317** | **~117,800** | **~26,800 (23%)** |

The gateway alone (35k lines, 82 files) is almost as big as rigcore. The owner's picture of it, "about 30 scripts and 9 callbacks", is about a third of what is there.

**Verdict.** The size is not justified by the job. The job is: run an agent on a task, check the result, review it, merge it, and let the owner steer. Open-source tools of that scope run from a few thousand lines up to 20-30k (§5).
- About **half** of today's 118k lines is accidental. A fair range is 45-60%. It falls into four kinds:
  - **Compensation for weak free models and flaky free providers, in code.** This is mostly the gateway (about 30k lines that pick "which 2-4 free deployments are up") and the in-room nudges.
  - **Several mechanisms for one job.** There are 5 schedulers that decide a room's fate, 9 writers of `providers.yaml`, 2 notice gates, 6 audit/report tools, 4 worktree sweepers and 16 scripts that configure one OpenHands instance.
  - **Modules that exist to compensate for another module** (list in §3.2).
  - **Incident history kept as code.** About 12% of all lines (≈14k) are comment or docstring blocks that tell a dated story. `rig/` also keeps 257 patch scripts (56.6k lines) that target files which no longer exist in that form.
- The static scan was right that almost nothing is unreferenced. The waste is not dead code. It is **live code that does a job something else also does**, or a job that should not exist.

**Target.** The same capabilities fit in about **50k lines** (±10k), with:
- one supervisor process and one policy loop;
- one notifier and one outcome record;
- one UI plus a thin Telegram adapter;
- stock LiteLLM and OpenHands features where they exist.

The top 5 slices (§4.3) remove about 32k lines of runtime code and prose, plus about 57k lines of spent patch scripts. The most valuable later slice is the planner (model-plan, 6k lines).

---

## 1. What the rig does: the capability map

Every code file of the planned layout is assigned to exactly one capability (`.scratch/capmap.py`, rules by path). "Prose" means comment lines plus docstring lines. The last column is this review's verdict. §1.1 gives the reasons.

| # | capability | files | lines | code | prose | essential part | verdict |
|---|---|---:|---:|---:|---:|---|---|
| A | Plan before dispatch: scout, split, `check:` measurable and red on base | 10 | 3,526 | 2,545 | 526 | all | **essential**, new and lean |
| B | Dispatch and admission: autodispatch, `dispatch.py`, admission, places, lanes and ladder, room keys, panel launch and workers | 12 | 7,625 | 4,608 | 2,403 | pick a task, start a room on a branch | **half accidental** |
| C | Canvas configuration as code (16 scripts plus skills) | 31 | 5,467 | 3,367 | 1,266 | profiles, MCP set, hooks, skills | **mostly accidental**: migration leftovers, one script per setting |
| D | In-room guards and tools (hooks, outline, obs-cap, code-index) | 20 | 5,135 | 3,441 | 978 | git-write guard, big-read guard, obs-cap | **essential**, insurance for weak models; small overlaps |
| E | Room supervision while running: loop, stall, nudges, handover, lane-follow, canvas-watch | 18 | 6,851 | 4,864 | 1,510 | notice a stuck or ended room, end it cleanly | **mostly accidental**: workarounds the SDK already covers, heirs |
| F | Ending, gates, review, merge: ending, gate/*, review/*, merge/*, git, records, cards | 30 | 13,016 | 9,373 | 3,047 | check, review, gated no-ff merge | **essential core**, but heavy (546-line `git_finish_branch`, s1 rounds, conflict resolver) |
| G1 | Owner steering: Telegram (45 commands, streaming, topics) plus `notify.py` | 13 | 5,447 | 4,391 | 799 | notifications, a card with buttons, answering a room's question | **mostly accidental**: a second full UI |
| G2 | Owner steering: web panel (Python side) | 32 | 10,147 | 6,782 | 2,753 | inbox, task page, decide, settings | **essential**, but about half of it is used by scripts, not by the owner (§1.2) |
| H | Post-hoc audits and reports | 16 | 7,784 | 5,120 | 1,709 | one outcome record and one daily report | **mostly accidental**: six tools classify the same outcomes |
| I | Gateway: routing policy and lane health (planner, guards, gates, callbacks) | 44 | 21,698 | 13,441 | 5,537 | a working lane per role | **mostly accidental** (§2, §3) |
| I2 | Gateway: catalogue, ratings, benches, provider admin and watchers | 18 | 8,030 | 5,602 | 1,430 | add a provider, know its quota | **half accidental**: per-provider one-offs (PA) |
| J | Host and infrastructure operations: update, backups, NFS and MEGA guards, inventories, watchdogs | 47 | 11,517 | 7,931 | 2,227 | backup, update, failure alert | **half accidental**: compensates for MEGA/NFS and for LiteLLM run outside its image |
| K | App host (ServerKit): tests in slots, validate, worktrees, demos | 18 | 7,314 | 5,027 | 1,535 | run a project's tests and validate in isolation | **essential** |
| L | Shared plumbing: `common/*`, install | 13 | 3,508 | 2,230 | 907 | config, state, i18n | part compensates for the split (§3.2) |
| M | Other MCP servers | 7 | 632 | 352 | 184 | | fine |
| | **total** | 331 | 117,833 | 79,184 | 26,829 | | |

Not counted above:
- the panel front end, 7,785 lines (`dash.html` alone is 2,099; `providers.html` 1,097);
- tests, 51,766 lines in 281 files, with 2,519 `def test_`;
- `rig/`: 814 top-level patch and tool scripts (139,628 lines), `rig/notes` (20,792) and `rig/applied` (15,508).

### 1.1 Essential vs accidental, per group

- **A (plan), D (guards), K (app host): keep.** These are the cheapest, most direct answers to "weak models on long tasks" (OR §6, IR idea 6). D has small overlaps:
  - four `deny-*` hooks carry the same `command_text` helper (similarity 0.77-0.93);
  - `deny-canonical-tree-writes` and `deny-shared-checkout-writes` share `all_project_checkouts`;
  - `dedupe-reads.py` goes when masking lands (IR idea 2).
- **F (ending, gates, review, merge): essential, but about 35-40% heavier than the job.** Measured shapes:
  - `merge/finish.py:git_finish_branch` is one 546-line function;
  - `merge/conflicts.py:apply_conflict_patch` is 260 lines;
  - `gate/rounds.py` s1 (about 260 lines) and `review/reviewer.py:escalate_implementer` (68) are what IR's hybrid deletes;
  - the s1 and heir machinery exists because rooms run long. Rooms run long because tasks were whole. A stage room (A) makes most of it moot.
- **B (dispatch): half accidental.**
  - `rig-autodispatch` (2,561 lines) still carries its own `branch_changed_files`, `_path_overlaps` and `task_evidence_paths`, which also exist in `rigcore/panel/tasks.py` (OR §1 flagged them on 10-03; the split did not move them).
  - `lanes.py` plus `common/ladder.py` (655) implement an escalation that OR §2 measured as mostly cosmetic.
  - `room_keys.py` (808) mints a gateway key per room so spend can be attributed. LiteLLM can attribute spend by request tags or `metadata` (§2). Check that before keeping 808 lines for it.
- **C (canvas configuration): mostly accidental.** Sixteen scripts each configure one aspect of one OpenHands instance:
  - `canvas-agent-profiles`, `canvas-worker-profiles`, `canvas-llm-profiles`, `canvas-mcp-servers`, `oh-apply-config`, `oh-hooks-apply`, `oh-suffix-patch.py`, `oh-skills-snapshot-patch.py`, `oh-topology-skill`, `oh-workspace-skill`, `oh-workspace-scan.py`, `oh-skills-lint`, `rig_origin.py`, `rig-stack-env`, `oh-provision`, `canvas-verify`;
  - `canvas-verify` exists to "compare every setting we tuned on the legacy backend with what Canvas actually has", a migration that is over;
  - `canvas-agent-profiles` exists to give the GUI "the same per-topic tool sets the Telegram bridge has";
  - `common/backend.py` keeps a backend switch with one entry, and 9 modules still call `use_backend`/`cur_backend`.
- **E (supervision): mostly accidental.**
  - `supervise/nudges.py` (945) holds 44 functions of mid-run coaching: language drift, announced-and-stopped, heavy context, lost call, silent finish, re-reading.
  - `supervise/stall.py` (724) re-detects loops, although the SDK's StuckDetector already sets `stuck` and the bridge consumes it (IR idea 5).
  - `handover.py` (983) carries the heir path, which IR idea 3 deletes (about 400 lines).
  - `canvas-lane-follow` (591) exists because canvas profiles are pinned to lanes the gateway cannot keep healthy. It follows a `guard.json` carried every 15 minutes from 104 (OR §1).
  - `canvas-watch` re-implements a container health check.
  - Three units, `oh-conversation-monitor`, `oh-pending-flush` and `oh-sandbox-reap` (460 lines), are **not on any timer on 109 or 104** (live `systemctl list-timers`, 2026-10-05). OR §5 inferred this; it is now confirmed.
- **G1 (Telegram): mostly accidental.**
  - `telegram/commands.py:handle` is **one 1,237-line function** serving about 45 slash commands: `/backend`, `/tier`, `/profile`, `/pair`, `/subs`, `/sync`, `/dbreset`, `/orphans`…
  - The panel already does the owner's tasks. What Telegram uniquely gives is push notification, a card with buttons, and a reply to a room's question.
  - Usage of the commands is unmeasurable: the bridge logs no command or callback (0 matches in 14 days of `docker logs oh-telegram`, 11,994 lines). Before deleting, add a counter for two weeks (task S2).
- **G2 (panel): essential, but measure before growing it.**
  - Write actions in `actions.log`, 2026-09-21 to 10-04, total about 2,000. Of these, `shape=page` (a person in a browser) is **29**: settings 9, provider 8, demo 3, add-task 2, notices 2, task closed 2, room confirm 1, dispatch 1.
  - Everything else is the rig's own scripts (`room run` 330, `dispatch` 205, `room key` 371…).
  - Reads are not logged (`http.py:54`, `log_message` returns), and `/api/decide` decisions travel as files, so page views and decisions are unmeasured.
  - So the panel is mostly an API for the rig's own scripts plus a few owner pages.
- **H (audits and reports): mostly accidental.** Six tools classify the same room outcomes and each keeps its own state:
  - `room-outcome-audit` (1,708);
  - `room-failures` (1,074);
  - `model-outcomes` (713);
  - `rig-overseer` (1,099, "read what the six watchdogs already wrote");
  - `rig-health-daily` (337) and `rig-health` (306);
  - `rig-stale-holds` (685).
- **I and I2 (gateway): mostly accidental** (§2, §3).
- **J (host operations): half accidental.** The accidental half has two causes:
  - **The project tree lives on a MEGA-synced NFS share.** Compensating for it:
    - `mega-revert-watch` 308;
    - `rig-vhost-nfs-guard` 836;
    - `rig-root-sane` 29;
    - `shared-perms-guard` 110, which is in the repo twice, byte-identical;
    - `project-dir-perms-guard` 95;
    - `common/gitdirt.py` 49 (CRLF drift);
    - `shadow-*` about 210;
    - the NFS answer cache in `panel/hostgit.py`.

    That is about 1.7k lines, plus most of the memory notes about crashes.
  - **LiteLLM runs as a `uv tool` with two local patches, not from its image.** Hence:
    - the Prisma migration ledger and local-patch checks inside `rig-update` (2,524);
    - `litellm-local-fixes` 374;
    - `litellm-engine-watch` 299 and `litellm-memory-watch` 148.

    A `92-memory-max.conf` drop-in already exists beside them.

### 1.2 Counted facts about multiplicity

| job | mechanisms today |
|---|---|
| Decide a room's fate on devtools | 5 schedulers: the bridge events loop (`loop.py`), goal-watch (`ending.py`, a separate process every 5 min via `docker exec`), `rig-autodispatch` (3 min), `room-outcome-audit` (15 min, deletes and re-dispatches), `canvas-lane-follow` (10 min, resumes paused rooms) |
| Decide which deployment serves a lane | `model-plan` plus 9 writers of `providers.yaml` (grep for a write of POLICY: `litellm-unpin`, `model-daily-cap`, `model-guard`, `model-refusals`, `model-repair`, `model-setup`, `opencode-usage`, `openrouter-watch`, `provider-apply`), plus LiteLLM's own cooldowns, plus the `quota_gate`, `cooldown_bound` and `lane_wait` callbacks |
| A "do not use this for now" state | `providers.yaml` deny, `paused:`, pin; `stepped-off.json`; `quarantine.yaml`; `/run/litellm/holds.json`; LiteLLM cooldown; daily-cap park; autodispatch `HOLD_CODES`; `handover_hold`; task `audit_hold`. `rig-stale-holds` (685) exists only to catch these outliving their own expiry |
| Notify a person | `litellm/rig-notify` (1,024, with quiet hours, digest and repeat counter) and `rigcore/notify.py` (715, with its **own** quiet hours and digest, `gate_quiet`/`:192`); also `model-watch-notify`, `rig-backup-notify`, `rig-notify-unit-failed`, `rig-unit-failed`, `rig-idle-alarm`, and private `tell`/`notify` helpers in 18 scripts |
| Clean up worktrees | `rig-worktree-gc` 575, `rig-tree-skeletons` 203, `sk-worktree-rooms` 237, `sk-worktree gc` on the app host, `git.safe_prune`, panel salvage and release |
| Know what the rig runs | `rig-inventory` and `rig-inventory-local` (in the repo twice, identical), `rig-update status`, `rig-health`, `oh-verify-infra`, `canvas-verify`, `deploy_parity` |
| State on disk | about 90 distinct state paths named in code (`/var/lib/*`, `/etc/litellm/*.json`, `/data/*`), most of them one private `state.json` per watcher |
| Timers | live 2026-10-05: 29 rig timers on 109 and 22 on 104 (21 of them model or provider policy), plus stock ones. The repo has 55 `.timer` files, and at least 8 live rig timers have no unit file in the repo (`container-limits`, `mcp-health`, `oh-context-meter`, `project-notes`, `rig-mirror-drift`, `state-backup`, `model-bench-refresh`, `litellm-snapshot`) |

Timer count by itself is not the problem; systemd timers are cheap. The problem is several timers **writing the same state** with no owner.

---

## 2. Off-the-shelf replacements

Each row names what exists today and the stock feature that does the same job. "Check" means the feature exists in the product, but its fit on this rig's versions (LiteLLM 1.99, SDK 1.49.3) was not verified in this pass.

| today | lines | replacement | what it deletes | confidence |
|---|---:|---|---|---|
| `model-health`, `model-probe`'s liveness role, model-guard's "does the lane answer" probe | ~1,500 | LiteLLM `background_health_checks: true` plus `enable_health_check_routing: true`. Both are **off** today (`config.yaml:889`, `:957`) while four scripts do health from outside | probe loops, their state and journal noise (model-health wrote 22k journal lines in 3 days, OR §5) | high; tune `health_check_interval` and a per-deployment `health_check_model` |
| `latency_plan.py`, `live_timeout.py`, part of `chain_deadline.py` | ~750 | `routing_strategy: latency-based-routing` plus per-deployment `timeout`/`stream_timeout` (`simple-shuffle` today, `:943`) | hand-made latency ordering | medium, check: latency routing reorders per request, which OR §2 found bad for caching. Pair it with one pinned head |
| `quota_gate.py` daily allowance, `budget_gate.py`, the park/lift half of `model-daily-cap` | ~2,900 | LiteLLM `provider_budget_config` (per-provider budget and `time_period`) and deployment `max_budget`/`budget_duration`, `rpm`/`tpm` per deployment, and `allowed_fails_policy` (already used, `:895`) | most of daily-cap's 2,019 lines; the holds file | medium, check: allowances that are counted in requests per day rather than money need `rpm`/`tpm`-type limits; whatever is left is PA's one `quota-watch` |
| `last_chance_gate.py`, `lead_gate.py` (callbacks that let only one key call a lane) | 195 | virtual keys with a `models` allow-list, already minted per room (`room_keys.py`, `last-chance-key`) | both callbacks | high |
| `cooldown_bound.py`, `lane_wait.py` | 523 | LiteLLM `cooldown_time`, `retry_policy`, `allowed_fails_policy`; `Retry-After` honouring | partly; `lane_wait` (wait for the earliest return instead of failing) has no stock equivalent | low-medium, keep `lane_wait` |
| `room_keys.py` minting for spend attribution | 808 | `x-litellm-tags` / request `metadata.tags` recorded in the spend log | key mint and revoke | **check**: it depends on whether the canvas can send a per-conversation header |
| `litellm-local-fixes`, the litellm half of `rig-update` (Prisma ledger), `litellm-engine-watch`, `litellm-memory-watch` | ~2,000 | run the official `litellm-database` image pinned by digest (migrations on boot); systemd or compose `MemoryMax`/`MemoryHigh` plus `Restart=`; upstream the two local patches or carry them as callbacks | most of `rig-update`'s litellm path and the two watchers | medium; it is a migration with a rollback |
| `supervise/stall.py` loop detection | ~400 of 724 | SDK StuckDetector (already running, IR idea 5) | the second detector; keep the policy "nudge once, then end as blocked" | high |
| condense-for-new-task, heavy-context nudges, `dedupe-reads.py` | ~400 | SDK condenser (masking per IR idea 2) | nudges that manage context by prose | medium, after IR idea 2 lands |
| `canvas-watch` (255), `ollama-watchdog` (43) | ~300 | compose `healthcheck` plus `restart: unless-stopped` (plus an autoheal sidecar, or systemd `ExecStartPre` health) | both | high |
| `rig-gateway-watch`, `rig-backup-notify`, `rig-notify-unit-failed` | ~320 | Proxmox: `onboot`/HA for the gateway CT; the PVE notification system (webhook or gotify target to ntfy) for backup and job failures; systemd `OnFailure=` on 109 too (OR §5: 104 has it, 109 has none) | three scripts | medium |
| The four worktree sweepers | ~1,000 | one owner: the supervisor releases a room's tree when it ends; `git worktree prune` plus one daily `git worktree list`-based sweep | three of four | high (design, not a product) |
| The panel's diff, comments and review pages, `/api/decide` decision files, `merge/policy` as gate, `git_finish_branch` | ~3,000 py plus ~900 js | a self-hosted forge (Forgejo or Gitea: PRs, review comments, required status checks, "merge when checks succeed") on the existing `/srv/git` mirrors | the review UI and part of merge | **optional, L.** Lighter UI code, but one more service. The OpenHands **resolver** needs GitHub, GitLab or Bitbucket and does no merge gating, so it does not replace the rig's loop by itself |
| Telegram commands that mirror panel pages | ~3,000 | the panel (already has them) | `/list`, `/status`, `/tier`, `/profile`, `/backend`, `/models`, `/cost`, `/branches`, `/diff`, `/merge`… | high once usage is measured |
| 16 canvas configuration scripts | ~5,400 | one declarative `canvas.yaml` (profiles, MCP servers, hooks, skills, condenser) applied by one idempotent script through the agent-server's settings and profile API | 12-13 scripts | medium |

**What stays custom because nothing stock does it:**
- the scout and splitter;
- `check:` measured red on base and fail-to-pass;
- hygiene;
- head-bound test gate;
- the reviewer-independence rule;
- the merge gate's "unknown is not green";
- ServerKit test slots;
- `lane_wait`;
- one provider-adapter table (PA §5).

---

## 3. Duplication and over-engineering

### 3.1 Several mechanisms for one job

These are the rows of §1.2, each with the single owner it should have:

1. **Room fate: 5 schedulers → 1.** The bridge events loop should own every room decision. goal-watch's pass, autodispatch's pick, room-outcome-audit's "finished but wrote nothing" verdict and lane-follow's resume become periodic duties of that loop, as step 18 intended.
   - `common/state.py`'s tombstone merge (197 lines) exists because two processes write `state.json`.
   - Five loops with no common lock is how OR §5 found three starters of rooms.
2. **Lane policy: 9 writers → 1.** One `model-policy` pass on 104 runs guard, refusals, cap, unpin, prune, quota-replan and scrub as stages. It writes `providers.yaml` once under one lock and then plans once. That task exists (`rig-model-2026-10-03-five-policy-writers-share-no-lock`, s3 "optional"). The count is now 9 writers, not 5, so s3 is no longer optional.
3. **Holds: about 9 kinds → 2.**
   - On the gateway: `providers.yaml` `paused:` with `until:` plus LiteLLM's cooldown.
   - On devtools: a task hold with `until:` plus a reason code.
   - `rig-stale-holds` then has nothing to catch.
4. **Notices: 2 gates → 1.** `rig-notify` keeps dedup, quiet hours, digest and repeat. `rigcore/notify.py` keeps only formatting and the transport hook, and its `gate_*` half (about 250 lines) goes.
5. **Outcomes: 6 tools → 1 record and 1 report.**
   - `room-failures` already writes the classified per-room record (`room-failures.jsonl`, 1.27 MB).
   - `model-outcomes`, `rig-overseer`, `rig-health-daily`, `rig-health` and `rig-stale-holds` become views of that record and the gateway's spend log, in one daily report.
6. **Worktrees: 4 sweepers → 1 owner** (the supervisor releases a tree on ending) **plus 1 daily sweep.**
7. **Canvas configuration: 16 scripts → 1 file and 1 apply.**
8. **Owner UI: 2 full UIs → 1 UI and 1 adapter.**

### 3.2 Modules that exist to compensate for another module

| module | lines | compensates for |
|---|---:|---|
| `common/state.py` (tombstones, merge) | 197 | two processes writing `state.json` |
| `common/hooks.py` | 162 | import cycles left by cutting `bridge.py` into modules along its old seams |
| `canvas-lane-follow` plus the `guard.json` carry in `litellm-usage-push` | ~700 | canvas profiles pinned to lanes the gateway cannot keep healthy |
| `model-repair` | 988 | `model-guard` (its own header and OR §5: the guard supersedes the repair's probe) |
| `litellm-reload` "only once for several callers" | 627 | nine policy writers each wanting a restart |
| `litellm-snapshot` | 37 | many writers of `config.yaml`/`providers.yaml` with no history |
| `policy-drift`, `chain-audit` | 325 | the planner's output not obeying its own policy |
| `last-chance-scrub` | 135 | the planner putting last-chance providers into lanes |
| `quota-replan` | 331 | the planner treating a spent allowance as a dead provider |
| `prune_guard.py` | 92 | several tools that remove routes |
| `rig-stale-holds` | 685 | nine hold mechanisms with no shared expiry |
| `shared-checkout-write-watch` | 298 | a hook (`deny-shared-checkout-writes`) not being trusted |
| `rig-tree-skeletons`, `sk-worktree-rooms` | 440 | worktree lifecycle owned by nobody |
| `room-outcome-audit` (the "finished but wrote nothing" half) | ~800 | "done" being the end of a turn, which the `check:` gate now replaces (OR §3.3) |
| MEGA/NFS guards (§1.1 J) | ~1,700 | the project tree on a synced network share |
| `rig-update` litellm path, `litellm-local-fixes`, engine and memory watches | ~2,000 | LiteLLM run outside its image with local patches |
| `common/backend.py` and its 9 callers | ~100 | a second backend that no longer exists |
| **total** | **~10,000** | |

Some genuine upstream workarounds should stay but be labelled as such, with an upstream issue link: `oh-pending-flush`, `oh-skills-snapshot-patch.py`, `oh-suffix-patch.py`, `rig_origin.py` and `strip_thinking.py`'s body quirks (PA s06).

### 3.3 Incident history inside code

Method (`.scratch/history.py`):
- a "prose block" is a docstring, or a run of full-line comments;
- a block is "history" when it contains a date, a task or room id, or a narrative marker ("measured", "today", "tonight", "WHY THIS EXISTS", "used to", "the first version"…).

| tree | prose lines | in history blocks | share of all lines |
|---|---:|---:|---:|
| rigcore | 9,971 | 5,014 | 11.9% |
| litellm | 8,142 | 4,770 | 13.6% |
| host-scripts | 5,537 | 3,430 | 13.6% |
| app-host-scripts | 1,307 | 644 | 10.1% |
| canvas-workspace | 788 | 572 | 14.3% |
| **total** | **25,745** | **14,430** | **≈12.3%** |

This is an upper-bound heuristic: a block that holds one dated line and ten lines of real contract counts as history.

Spot-check, `common/config.py`: 313 of its 513 lines are comments. One block of about 40 lines explains why the i18n helper is called `tr` rather than `t`, and which Ukrainian strings were found on the live host on 09-15. That is commit-message content.

**Rule of thumb for the cut.** Code keeps:
- what the function guarantees;
- one line of "why", with the task id.

The story belongs in the task file and the commit, which already exist for nearly every case.

**History kept as code, outside the runtime.** `rig/` holds 814 top-level scripts (139,628 lines):
- 389 are anchor-style patch scripts;
- **257 (56,606 lines) patch `bridge.py`, `review-server` or `goal-watch.py`**, which the split turns into 13-22-line entries. Their anchors cannot match any more, so they are spent by construction.

Git history keeps them.

### 3.4 Copy-paste (small)

- Functions defined under the same name in several files: 203 names.
- Of those, real copies (body similarity ≥ 0.6) come to about 1,100 lines in 67 helpers (`.scratch/dupfuncs.py`). Examples:
  - `_atomic_write` ×4 (identical);
  - `ensure_block_deny` ×4;
  - `record_probe_spend` ×3;
  - `command_text` ×4 hooks;
  - `_install_user_agent` in about 25 scripts;
  - `live_traffic` ×2.
- Byte-identical files: `rig-inventory-local` (host-scripts and litellm), `shared-perms-guard` (host-scripts and app-host-scripts), `oh-subagents/*` (two trees).

The rig's size problem is not copy-paste (about 1%). It is mechanisms.

---

## 4. Target architecture

### 4.1 Components, stores and loops

```
GATEWAY (104)                                   DEVTOOLS (109)                                    APP HOST (105)
LiteLLM (official image, pinned)                rig-core: ONE process                              ServerKit: sk-run, slotenv,
  native: health-check routing, cooldowns,        supervisor loop (webhook-woken, 1 tick/min):       sk-validate, sk-worktree,
  retry/allowed-fails policy, budgets,              dispatch -> watch -> end -> gate -> review ->    proj-test (as today)
  key model allow-lists, spend log                  merge -> release tree -> next
  callbacks: strip_thinking (adapter-driven),      periodic duties on the same loop:
    lane_wait, provider_map                         sweep stale, daily outcome report
model-policy: ONE timer, ONE writer               plan: scout + split + check-on-base (as today)
  stages: guard, refusals, cap/quota,             records: goal record (one writer), outcome
  unpin, prune -> plan -> write -> reload           record (one file), task holds
  planner: hard filters + 3-key order (OR §2)     owner UI: panel (inbox, task page, decide,
quota-watch: ONE, reads registry adapter            settings, providers) + Telegram ADAPTER
registry: providers-registry.json (+ adapter)       (notify, card buttons, answer a question)
rig-notify: the ONE notice gate                 canvas: OpenHands as shipped + canvas.yaml
                                                  applied by one script; hooks in canvas-workspace
HYPERVISOR: backups, storage/NFS guard while the tree stays on NFS, rig-update (images, OS)
EVERY HOST: systemd OnFailure= -> rig-notify; Restart=/MemoryMax= instead of watchdog scripts
```

**State stores, one owner each:**

| store | owner |
|---|---|
| goal record per room | supervisor |
| outcome record (`room-failures.jsonl`, renamed) | supervisor's ending |
| `settings.json` | panel |
| `providers.yaml` | model-policy |
| registry | provider-apply |
| LiteLLM DB | LiteLLM |
| notices | rig-notify |
| git refs | the merge |

Every other `state.json` is either a private cursor of one tool or goes away with its tool.

**Loops:**
- 1 on devtools (plus backups and the daily report);
- 1 on the gateway (model-policy) plus quota-watch;
- hypervisor housekeeping.

That is about 20 rig timers in total, against 51 today.

### 4.2 Estimated size

| component | today | target | how |
|---|---:|---:|---|
| Gateway (I, I2, gateway part of H) | ~31,000 | ~7,000 | stock router features, one policy loop, planner to 3 keys (OR §2), PA's provider map and adapter |
| Plan (A) | 3,526 | 3,000 | as is |
| Dispatch (B) | 7,625 | 2,500 | one path; no copies in autodispatch; ladder by served model or none |
| Supervision (E) | 6,851 | 2,500 | SDK stuck and condenser, no heirs, no lane-follow, compose healthchecks |
| Ending, gates, review, merge (F) | 13,016 | 8,000 | IR hybrid, split `git_finish_branch`, keep the conflict resolver only if it measurably merges |
| Panel, Python side (G2) | 10,147 | 5,000 | drop pages with no measured use; the script API stays |
| Telegram (G1) | 5,447 | 1,200 | adapter only |
| Canvas configuration (C) | 5,467 | 1,500 | one declarative file |
| In-room guards (D) | 5,135 | 3,500 | one hooks-dispatch with shared helpers |
| Audits and reports (H, devtools part) | ~6,000 | 2,000 | one record, one report |
| Host operations (J) | 11,517 | 5,500 | image-run LiteLLM, systemd and PVE features |
| App host (K) | 7,314 | 6,000 | small trims |
| Shared plumbing (L), MCP (M) | 4,140 | 2,600 | |
| **total** | **~117,800** | **~50,000** | prose ≤ 10%, no dated narratives |

With a ±10k margin, the accidental share of today's code is **45-60%**. The groups above overlap with the history-prose estimate (14k), so the two are not additive.

### 4.3 The ordered plan: slices ranked by lines removed per unit of risk

Risk scale:
- **0**: no behaviour change;
- **1**: read-only or reporting path;
- **2**: a live path with a clean rollback;
- **3**: a live path whose failure stops rooms.

"Lines" are estimates from the measurements above. Each slice ships alone, and the replacement deletes what it replaces in the same install.

| rank | slice | lines removed | risk | lines/risk | task |
|---:|---|---:|---:|---:|---|
| **1** | **S1. History leaves the code.** Narrative comment and docstring blocks shrink to contract plus one "why" line with the task id; the 257 spent monolith patch scripts and the 4 one-off experiment scripts in `litellm/` (`.rig-model-*`, `.guard-test.py`, 818 lines) leave the tree; a tier-1 lint stops new dated narratives | ~14,000 runtime-file lines plus ~57,000 `rig/` lines | 0 | highest | `rig-core-2026-10-05-incident-history-leaves-the-code` |
| **2** | **S2. One outcome record, one daily report.** `model-outcomes`, `rig-overseer`, `rig-health-daily`, `rig-health`, `rig-stale-holds` and room-outcome-audit's report half become one `rig-report` over `room-failures.jsonl`, the goal records and the spend log. room-outcome-audit's acting half moves into the supervisor | ~4,500 | 1 | 4,500 | `rig-host-2026-10-05-six-audits-become-one-outcome-record-and-one-report` |
| **3** | **S3. Telegram becomes an adapter.** Notifications, card buttons and answering a room's question stay; the 45-command chat UI goes, after two weeks of a usage counter; `notify.py`'s second notice gate goes (rig-notify's stays) | ~3,800 | 1-2 | ~2,500 | `rig-bridge-2026-10-05-telegram-becomes-an-adapter-not-a-second-panel` |
| **4** | **S4. One gateway policy loop on stock router features.** One `model-policy` writer under one lock; model-repair retired; health checks and health-check routing in LiteLLM; key allow-lists replace `last_chance_gate`/`lead_gate`; `litellm-snapshot` and `litellm-reload`'s multi-caller coalescing become unnecessary | ~5,500 | 2-3 | ~2,200 | `rig-model-2026-10-05-one-policy-loop-on-the-routers-own-features` (supersedes s3 of the five-writers task) |
| **5** | **S5. Canvas configuration is one file.** `canvas.yaml` plus one apply replaces 12-13 scripts; `canvas-verify`, the backend switch and the three units with no timer go | ~4,000 | 2 | 2,000 | `rig-canvas-2026-10-05-canvas-configuration-is-one-file` |
| 6 | Planner to hard filters plus 3 keys (OR §2) | ~4,500 | 3 | 1,500 | existing `rig-model-2026-09-29-model-plan-is-4500-lines-in-one-script` |
| 7 | Provider map and adapter (PA s01-s09); one `quota-watch` | ~2,500 | 2 | 1,250 | existing provider-map tasks |
| 8 | One supervisor: goal-watch, autodispatch, lane-follow resume and audit act as duties of the events loop; `state.py` tombstones go | ~3,000 | 3 | 1,000 | existing step-18 task |
| 9 | No heirs: a room ends and dispatch continues the branch (IR idea 3); stall detection defers to the SDK | ~1,200 | 2 | 600 | existing `rig-bridge-2026-10-04-a-room-restarts-from-a-progress-file-not-an-heir` |
| 10 | LiteLLM from its official image; local patches upstreamed or turned into callbacks; the watches become `MemoryMax`/`Restart` | ~2,000 | 3 | 650 | new, after S4 |
| 11 | The project tree off MEGA/NFS for rooms (git mirrors canonical, MEGA as backup only) | ~1,700 plus incident classes | 3 | 550 | new; owner decision |
| 12 | Optional: a forge for review and merge UI | ~3,500 | 3 | ~1,100 | not now; only if the panel's review pages keep growing |

**Order of work:**
1. S1 first. It is risk 0 and makes every later diff readable.
2. S2 and S3 next. They are read-mostly and user-facing.
3. Then S4 and S5, the two live-path consolidations, each proven in a 109/105 slot and by the rebuild drill (`2026-10-05-rebuild-drill-*.md`).
4. Then 6-9, which are already tracked.

Per the owner's rule, each slice's design goes to an independent reviewer before code.

---

## 5. Sanity check against comparable projects

The sizes below are approximate, from the projects' public repositories as the reviewer knows them. They were **not re-measured in this pass**. Treat them as orders of magnitude.

| project | scope | approx. size (Python) |
|---|---|---|
| mini-SWE-agent | agent loop, bash only, run on a batch of issues | the agent class is about 100 lines; the package is a few thousand |
| OpenHands resolver | issue → agent → branch/PR on GitHub, GitLab or Bitbucket | a few thousand lines on top of OpenHands |
| SWE-agent | agent loop, tool bundles, retry and review loops, batch runner | about 15-20k |
| Aider | a whole interactive coding product: repo map, edit formats, many models | about 20-30k |
| **this rig, the orchestration only** (A, B, E, F, G1, G2, L) | dispatch, supervise, gate, review, merge, two UIs | **≈50,000** |
| **this rig, everything** | plus gateway policy, host operations, app-host services | **≈118,000** |

**What makes the rig legitimately bigger.** None of the projects above does all of these:
- runs **free** models with failover across 15+ providers;
- tests in isolated slots on another host;
- gates merges on head-bound measured tests;
- serves an owner over two UIs.

A fair "fully custom" budget for that scope is:
- the resolver shape (about 5k);
- plan and gates (about 10k);
- one UI (about 6k);
- ServerKit (about 6k);
- a thin policy layer on stock LiteLLM (about 5-7k);
- host operations (about 5k).

That comes to **35-45k**, which matches the target in §4.2 from the other direction.

**Is 40k plus scripts proportionate?** No. The 42k of rigcore alone is larger than Aider's whole product, and the scripts around it add another 75k. The orchestration is roughly 2× what its job needs. The gateway layer is roughly 4× what it needs, because it re-implements a router on top of a router.

---

## 6. Honest overall verdict

- **The rig is not bloated by carelessness.** Nearly every piece has a measured reason, and the static scan is right that it is all reached. The cause is a method:
  - each incident got its own script, timer and state file;
  - each weak-model failure got a nudge or a guard;
  - each provider got a watcher.

  Nothing was ever folded back. The result is the shape of the incident log, not the shape of the job.
- **Half of it can go without losing an owner capability.** The biggest single block is the gateway: about 30k lines to choose among a handful of free deployments, while LiteLLM's own health routing is switched off. The next blocks are:
  - five room schedulers;
  - six audit tools;
  - a second full UI in Telegram;
  - sixteen configuration scripts;
  - about 14k lines of dated stories inside code.
- **What is genuinely good and should be the core of the smaller rig:**
  - the scout and splitter;
  - `check:` with red-on-base and fail-to-pass;
  - the head-bound test gate;
  - hygiene;
  - the git-write guard in two layers;
  - ServerKit test slots;
  - the provider registry.
- **A warning.** The method that produced the size will regrow it. Two rules would stop that, and S1's lint and S4's single writer encode them:
  - a new mechanism must name the old one it replaces and delete it in the same install;
  - every state file gets exactly one writer.

## 7. Limits

- Panel and Telegram **usage** is only partly measured. Owner writes in `actions.log` are counted; page views, `/api/decide` decisions and every Telegram command are not logged. S3 and the panel cuts start with a counter.
- The capability assignment is by path rule. A few files sit on a boundary; for example, `room_keys.py` is counted in dispatch.
- The LiteLLM and OpenHands features marked "check" exist in the products, but were not verified on the deployed versions.
- The comparison sizes in §5 are approximate and were not re-measured.
- The history-prose share is an upper-bound heuristic (§3.3).
- Line estimates for removals are from file and function sizes, not from trial deletions.
