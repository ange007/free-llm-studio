# The core as a dependency of the rig - design

2026-10-18. Design only: nothing here is implemented. Base: rig `installed` = `30721fec` (archive: «panel: one quota row per account, spent text from the numbers, credit…»), core `origin/main` = `c3be827`.
Revised the same day after an independent review. The changes: incremental migration with no freeze, a third guard,
a pin check that needs no `.git`, an install manifest, and a first batch of work items (§6).

## 0. What was measured

- **The core is a frozen fork.** Core `origin/main` last moved on 2026-09-29. The rig has 196 commits under
  `devtools-stacks/litellm/` since 2026-09-28, 13 of them today.
- **Shared files have diverged.** 49 names exist in both trees. One is byte-equal (`llm-verify`); 48 differ by 11,874
  lines, 4,493 of them in `model-plan`. The rig has about 50 gateway code files the core lacks, including `modelplan/`
  (21 modules, 495 KB). The core still carries `rpm_gate.py`, `opencode-usage` and `openrouter-watch`, which the rig
  retired on 2026-10-04 and 2026-10-05.
- **Neither guard held.** The "port to core in the same session" rule (rig-change SKILL.md:140) was never followed.
  `tests/test_core_parity.py` skips when no sibling `free-llm-core` exists, and in a CT 109 slot none does.
- **Core-bound code still names this rig.**
  - 23 call sites run `/usr/local/bin/rig-notify`.
  - 5 core-bound units carry `OnFailure=rig-notify@%n.service`.
  - `model-score` imports `rigconf` for `SK_MCP_URL`.
  - `model-budget` and `model-context-bench` hardcode `/mnt/mega`.
  - Comments carry about 211 task-id citations across 60 files.
  - `gateway_store.py` imports `rigcore.common.filestore`, `modelplan-install` imports `rig-core/pkginstall.py`, and
    `provider-apply` and `model-setup` import `envfile`.
- **Tests and deploy are tied to the copy.** 109 of 474 rig tests load gateway files (about 73 touch nothing else).
  `rig-ship` maps the directory through `TARGET_LISTS["litellm"]` (about 100 names) and `modelplan-install`.
  `rig/mcp/hosts.toml` has 17 parity rows on these paths. `rig-carry-tools` (serv1, hourly) copies live 104 tools back
  into the MEGA checkout.

## 1. Ownership

**Core** owns everything a stranger needs to run the gateway:
- Every proxy callback module, the planner (`model-plan`, `modelplan/`, launcher, `modelplan-install`), and every
  `model-*`, `provider-*`, `quota-*`, `litellm-*` and `llm-*` tool, with the other core-bound modules (`last_chance*`,
  `lead_*`, `lane_*`, `measured_rating` + `rating-set/`, `copilot-*`, `key_health`, `provider_map`, `gateway_store`,
  `workstation-key`) and their units.
- Its stdlib helpers in `lib/`: `filestore.py`, `envfile.py` and `pkginstall.py` from the rig, plus new `env.py` and
  `notify.py`. The rig consumes them through `rig-core/shared-copies.json`, whose `source` becomes `core/lib/<name>`.
- One `providers-registry.json`, `policy/providers.example.yaml`, `docs/contract.md`, `install.sh`, the install
  manifest (§4), `quickstart/`, `README`, `SETUP-CORE.md`, an `AGENTS.md`, and the gateway-only tests.

**Rig** keeps `devtools-stacks/litellm/` as its gateway side, without moving anything:
- The rig tools: `rig-notify` (+ `@.service`), `rig-api`, `rig-health`, `rig-run`, `rig-unit-failed`,
  `rig-inventory-local`, `oh-model-bench`.
- The host drop-ins: `90-timeout-stop.conf`, `92-memory-max.conf`, `litellm-memory-watch.default`, and the new
  `10-rig-onfailure.conf`.
- `hooks.env`, and the **live-state records** (`config.yaml`, `providers.yaml`, `*.json`, `requests/`). The records stay
  where they are. Moving them is a live change: `rig-autodispatch:189,210`, `canvas-lane-follow`,
  `room-outcome-audit`, `infra_fault.py`, `litellm-usage-push`, `provider-request-carry`,
  `oh-telegram/compose.yaml:95` and `oh-provision:166,178` read those paths.

**Overlay, never edits.** A value goes through four layers. Each layer may override the one before it:
1. Core code defaults.
2. The core seed policy.
3. The host policy `/etc/litellm/providers.yaml`, where the owner's decisions are kept.
4. The host environment: `/etc/litellm/.env` for keys, and the non-secret, rig-owned `/etc/litellm/hooks.env`.

`hooks.env` reaches every tool in two ways. Every core unit has `EnvironmentFile=-/etc/litellm/hooks.env`. Every core
tool reads settings through `lib/env.py` (`setting(name, default)`: environment, then `hooks.env`), so a tool run by
hand sees the same values. Bash tools `source` it.

The core never notifies. `lib/notify.py` runs `$FREE_LLM_NOTIFY [--severity S] [--kind K] [--source N] [--markdown]
[--no-hold] [--quiet] TEXT`, and a hook may ignore options it does not know. This is an additive change to
`contract.md` §5. Core units carry no `OnFailure=`; the rig adds its own through per-unit drop-ins. When the rig needs a
different value, the core first makes it a key with a generic default. The rig never patches a core file.

## 2. Mechanism

| | submodule | vendored `core/` pinned by commit (recommended) | versioned artifact on 104 |
|---|---|---|---|
| MEGA sync of `Domains/` | the `.git` *file* syncs (`.megaignore` excludes `.git` dirs only), but `.git/modules` does not, so the app-host tree breaks | plain files | n/a |
| agent worktrees | `submodule update` in each; git documents worktree + submodule support as incomplete | works | no source |
| CT 109 checkout, test slots (bundle, tar, `worktree add`) | none carries the submodule, so `core/` is empty | carried | second fetch |
| rig-ship `git diff base..sha` | a gitlink only | per file, as today | new path |

**Recommendation: vendor the whole core at `core/`, pinned by commit.** `rig/core-pin <ref>`:
1. Fetches the ref from the core mirror, `ssh://<apphost>/srv/git/free-llm.git`, which it names explicitly. On a branch
   bound for `installed`, it refuses a commit that is not on core `main`.
2. Runs `git rm -r -q core` and `git read-tree --prefix=core/ -u <sha>`.
3. Writes `core.pin` (commit, tree hash, subject) and commits `core: pin <sha8>`, listing the core commits since the
   last pin.

## 3. Guards

1. **`tests/test_core_pin.py` (tier 1).** It recomputes git's tree hash of `core/` in plain Python: blob
   `sha1("blob <len>\0"+bytes)`, modes `100644`, `100755`, `120000` and `40000`, entries in git order, recursively. It
   skips `__pycache__` only, so a stale extra file fails. It compares the result with `core.pin`. It needs no `.git`,
   so it works in tar-loaded slots. This is safe because the core's `.gitattributes` is `eol=lf` with no export rules.
2. **`rig-ship` refuses (exit 2)** when `<sha>:core` differs from the pinned tree.
3. **The panel merge gate (`rigcore/merge/policy.py`) refuses** a branch that changes `core/` without changing
   `core.pin`.

**The live check:** a deploy_parity row compares the live md5s on 104, through the manifest, with the blobs at the
commit in `/usr/local/lib/free-llm/CORE_PIN`. It replaces `test_core_parity.py` and its allowlist.

## 4. Development flow afterwards

1. **Change** in a worktree of `free-llm-core`, branched from core `main`.
2. **Integrate:** a rig branch from `installed` runs `rig/core-pin <core-branch>`, plus any rig-side change.
3. **Test:** load that branch into a CT 109 slot. Run `pytest core/tests` and the rig's gateway integration tests in the
   same slot. The core CI (`.github/workflows/checks.yml`) gains a pytest step and greps for task ids, `/mnt/mega` and
   `rig-notify`, beside the existing key and address greps.
4. **Merge** to core `main`, push to the mirror, and re-pin to that sha.
5. **Ship:** `rig-ship <rig-sha>` resolves `core/<p>` through the **install manifest** in the core. Each manifest row is
   (file, destination, role: tool, callback, lib, unit, data or seed), and `install.sh` reads the same file. Where 104
   differs from the manifest, 104 is brought onto it, or the difference is recorded as a `hooks.env` override. rig-ship
   writes `CORE_PIN` on 104 and moves `installed`.
6. **Smoke-test once per batch:** run `install.sh --unattended` in a throwaway CT. Check liveliness and that the
   callbacks equal the manifest's callback rows, then destroy the CT.
7. **Brief agents:** "Gateway code lives in `free-llm-core`; `core/` is read-only here; change it there, then
   `rig/core-pin`." Gateway tasks carry `project: free-llm-core`.

## 5. Migration: incremental, no freeze, no downtime

| # | step | live during it | verified by | reversal | effort |
|---|---|---|---|---|---|
| 0 | Fast-forward the WSL core checkout to `origin/main` and set `core.filemode=false` (the operator is doing this). Record which files are core-bound in `rig/core-bound.txt`, the ownership list of §1. | unchanged | `git ls-remote` shows equal shas | none | 1 h |
| 1a | **Converge in the rig.** Apply the transforms (§6) as ordinary rig commits, one module at a time, each shipped with today's rig-ship and checked live. Done when every core-bound file passes the core CI greps; `rig/core-greps` works as a ratchet. | each module, through the normal path | per item (§6) | rig-ship of the previous `installed` | 4-5 d, spread out |
| 1b | **Copy byte-equal into the core.** `rig/core-sync <rig-sha>` maps core-bound rig paths to core paths (`litellm/`, `lib/`, `systemd/`). It is mechanical and re-runnable. Its commits are `port: sync from rig <sha8>`, separate from any later core edit. It deletes core files the rig retired. Add the manifest and update `install.sh`, README, SETUP (`modelplan`, notify hook) and `AGENTS.md`. | unchanged | a second run of `core-sync` produces no diff; core CI; fresh-install smoke test | revert core commits | 1.5 d |
| 1d | **rig-ship learns "moved source"** (before 1c). The base for `core/<p>` is `base:devtools-stacks/<old p>`. Deleting a file that moved is a skip, not a refusal. Paths come from the manifest. | unchanged | `test_rig_ship.py`: dry runs of pin→previous and previous→pin both plan zero writes | `git revert` | 1 d |
| 1c | **Pin, then switch.** One rig commit adds `core/` and `core.pin` and deletes the core-bound copies. The rig-ship dry run must show every item "already", zero writes, or the switch stops. The ship then only writes `CORE_PIN`. Retire `rig-carry-tools` and its timer on serv1 in the same step; agents read `core/`. | same bytes; nothing reloads | dry-run table; deploy_parity on `CORE_PIN` | revert the commit; re-enable the timer | 0.5 d |
| 2 | Repoint `conftest` (one `GATEWAY_DIR`, 106 files), `hosts.toml` (17 rows), `shared-copies.json` and `oh-provision`. Add the three guards and the deploy_parity row. Remove `test_core_parity.py` + allowlist, `make-core.sh`, `core-manifest.py`, `split-inventory.py` and the root duplicates (`install.sh`, `SETUP-CORE.md`, `README-core.md`, `quickstart/`, `docs/providers-registry.json`; `docs/contract.md` becomes a pointer). | unchanged | full rig suite once in a slot | `git revert` | 1 d |
| 3 | Move about 73 gateway-only tests into the core with a core conftest. | unchanged | both suites in a slot | `git revert` | 1-1.5 d |
| 4 | Docs and briefing: OPERATOR.md rule, rig-change and rig-architecture skills, AGENTS.md, the task template. Repair the core's canonical tree on VM 105 so rooms can take core tasks. | unchanged | no skill names `devtools-stacks/litellm` for core files | `git revert` | 0.5 d |

The order is 0, 1a, 1b, 1d, 1c, 2, 3, 4. Total about 10 days. 1a and 1b can overlap after the first sync. Every live
change happens in 1a, in small shipped steps, so no freeze is needed. Rig changes made during 1a are re-synced by 1b.

**Risks.**
- **A transform changes behaviour.** Each item is checked live, and the comment-only items prove an unchanged AST.
- **Silent watchdogs.** The core never notifies, so a broken hook looks like health. W1 proves delivery, and
  `rig-health` checks that `FREE_LLM_NOTIFY` resolves.
- **The habit returns.** All three guards are mechanical.
- **`filestore` changes direction.** It becomes a checked copy of `core/lib/filestore.py`.
- **MEGA.** The core's MEGA trees stay untrusted for code, and the stale app-host copy is left alone until step 4.

**Out of scope:** hosting and licence of the published core, tagged releases, any change in gateway behaviour, CT 110's
`ollama-watchdog`, `install.ps1`, and the structure of `rigcore`, the panel and the bridge.

## 6. First batch of convergence commits (step 1a)

Each item is one agent, one branch from `installed`, one `rig-ship`. After W1, the items are independent unless noted.
"Live" means after the ship.

- **W0. Measure.**
  - Files: `rig/core-bound.txt` and `rig/core-greps`. The second runs the core CI greps over the first: keys, private
    addresses, task ids, `/mnt/mega`, `rig-notify`. Add `tests/test_core_greps.py` as a ratchet, so the counts may only
    fall.
  - Live: nothing is shipped. The first count is the baseline (about 23 notify sites, 5 `OnFailure` lines, 4 private
    paths, about 211 task ids).
- **W1. Hook plumbing.**
  - New `lib/env.py` and `lib/notify.py` (core-bound) go to 104 `/usr/local/lib/free-llm`. New rig-owned `hooks.env`
    (`FREE_LLM_NOTIFY=/usr/local/bin/rig-notify`) goes to `/etc/litellm/hooks.env`. Add both to `TARGET_LISTS`.
  - Live: md5 parity. `python3 /usr/local/lib/free-llm/notify.py --source core-test "hook test"` lands in the notices
    file and in Telegram. `rig-health` checks the hook.
- **W2. Notify, timer tools A.**
  - Files: `model-guard`, `model-health`, `model-refusals`, `model-repair`, `model-autoroute`, `model-daily-cap`. Each
    `rig-notify` call becomes `notify.notify(...)` with the same flags.
  - Live: `systemctl start` each unit once; the journal is clean. One forced notice from `model-guard --dry-run` arrives.
- **W3. Notify, timer tools B.**
  - Files: `provider-state`, `quota-replan`, `quota-watch` (its `QUOTA_WATCH_NOTIFY` default becomes the hook),
    `last-chance-scrub`, `quality-index-build`, `litellm-unpin`.
  - Live: as W2. `provider-state`'s episode notice is still sent once.
- **W4. Notify, watchdogs and bash.**
  - Files: `litellm-engine-watch`, `litellm-memory-watch`, `litellm-reload` (failure path only), and `litellm-snapshot`
    (`source /etc/litellm/hooks.env`, `${FREE_LLM_NOTIFY:-true}`).
  - Live: `bash -n`; one hand run of `litellm-snapshot`; the watch units are active. There is no proxy reload: these are
    not proxy modules.
- **W5. Notify in the planner.**
  - Files: `modelplan/stores.py` (`--severity`/`--kind` pass through).
  - Live: `modelplan-install` release swap; `model-plan --check` is unchanged against the previous release.
- **W6. Unit failure hooks.**
  - Files: remove `OnFailure=rig-notify@%n.service` from `last-chance-scrub.service`, `litellm-memory-watch.service`,
    `litellm-reload-recheck.service`, `quota-replan.service` and `systemd/litellm-engine-watch.service`. Add the
    rig-owned `10-rig-onfailure.conf` drop-in to each `<unit>.d/` through `EXACT` rows, and add
    `EnvironmentFile=-/etc/litellm/hooks.env`.
  - Live: daemon-reload; `systemctl show -p OnFailure` is unchanged for each unit.
- **W7. Private paths.**
  - Files: `model-budget` (`METER` through `env.setting`, generic default; the rig value goes in `hooks.env`) and
    `model-context-bench` (`PROJECTS` through `env.setting`; when unset, the projects bench is skipped and the output
    says so).
  - Live: stdout of one run before and after is identical.
- **W8. `model-score` off `rigconf`.**
  - Files: `model-score`. `SK_MCP_URL` comes through `env.setting` and is optional. When unset, it prints "no JS checks"
    and scores the rest; this is documented in its header. Drop the private address from the comment. `hooks.env`
    carries the rig's URL.
  - Live: `model-score --dry-run` lists the same JS checks as before.
- **W9. Helper imports.**
  - Files: `gateway_store.py`, `provider-apply`, `model-setup`, `modelplan-install`. They look for
    `filestore`/`envfile`/`pkginstall` beside the tool, then in `FREE_LLM_LIB` (default `/usr/local/lib/free-llm`), and
    never in `rigcore`.
  - Live: `/etc/litellm/filestore.py` and `/usr/local/lib/free-llm` copies have md5 parity, and a `provider-apply
    --dry-run` runs clean. `gateway_store.py` is imported by the proxy, so it ships with W10's reload.
- **W10. Task ids, proxy modules.**
  - Files: comment-only scrub of the proxy-imported modules (`strip_thinking`, `*_deadline`, `cooldown_bound`,
    `last_chance*`, `lead_*`, `lane_*`, `live_timeout`, `latency_plan`, `quota_gate`, `tool_probe`), plus W9's
    `gateway_store`, in one ship. Each id is replaced by the reason it stood for.
  - Live: in a slot, `ast.dump` of each file is unchanged with docstrings stripped. One drained `litellm-reload`;
    liveliness and the callbacks list are unchanged.
- **W11. Task ids, planner.**
  - Files: `model-plan`, `modelplan/*`.
  - Live: the same AST proof; `modelplan-install`; `model-plan --check` is identical.
- **W12. Task ids, the remaining tools.**
  - Files: the remaining core-bound tools, one ship.
  - Live: the AST proof, md5 parity, and `rig/core-greps` at zero. W12 closes step 1a.

## 7. Status 2026-10-18: step 1 is ready to pin (prepared, nothing shipped)

Owner-approved the same day: prepare up to "ready to pin"; the operator ships. Nothing was merged into core `main`, pushed,
installed, restarted or changed on a host. The only things written are the core port branch (local), this rig branch
(`feat/core-pin-ready`, from `installed` = `c40922db` (archive: «Merge branch 'fix/automerge-never-acts' into ship/amg»)) and temporary files, since removed, in CT 109 and on serv1.

**The port.** Core branch `port/rig-gateway-2026-10-18`, worktree `/home/ange007/core-port-wt`, head
**`0dec21d01b7f16ca1038bc5dfebfb3ccdd02631c`** (after the review fixes below: **`0b2f418daecd88941a7472285f6ccfb0b0bc45d7`**, 24 commits),
on core `origin/main` (`c3be827`), fast-forwardable. The first
14 are the earlier port (blobs from rig `f5982fdb` (archive: «Merge branch 'core/1d-rig-ship-moved-source' into ship/c1d»), retirements, manifest, CI, docs, smoke test). Added in this pass, each
byte-equal to `installed` (`c40922db` (archive: «Merge branch 'fix/automerge-never-acts' into ship/amg»)), 53 files in all:

| core commit | what it syncs |
|---|---|
| `d5b0bdb` | `callers.py` (new), `lane_wait`, `lead_gate`, `lead_lane`, `last_chance`: callers are the settings `LANE_WAIT_CALLERS`, `LEAD_CALLERS`, `LAST_CHANCE_CALLERS` |
| `18af50c` | `provider_map` host overlay `providers-registry.local.json`, the `provider-*` tools, `model-bootstrap` from the registry, `model-catalog`, `model-health`, `model-probe`, `model-autoroute`, `last-chance-scrub`, and `allowance-rename` (missing from the first port) |
| `df4943e` | `lane_served.py`, `cache_share.py`, `modelplan/served.py` (new), `model-plan`, `modelplan/{__init__,chain,evidence,limits,moves.json,ordering,preview,quota,settings,state,write}`, `model-usage-json`, `model-guard` |
| `54961f7` | English text: `strip_thinking`, `model-daily-cap`, nine units, `measured-rating.service`; `lib/envfile.py` without the rigcore fallback |
| `cccd208` | `litellm.service` (`LITELLM_BIN`), `litellm.service.d/10-memory-max.conf` (new), `litellm-memory-watch` |
| `295904c` | `ollama-watchdog` (not core-bound; the core's copy had drifted by one rule; mode stays 755 in the core, 644 in the rig) |
| `f38fbbd` | mode of `allowance-rename` (100755) |
| `2207ea6` | core-side only: manifest rows for the new files, `hooks.env.example`, README, SETUP-CORE, AGENTS known gaps |
| `0dec21d` | core-side only: `tests/private-refs.baseline` lowered (`lib/envfile.py` rig-import 2 to 0) |

Every file of `rig/core-bound.txt` was compared (blob and mode) with its mapped core path: **0 differences** after the
sync, except that the rig keeps `ollama-watchdog` at 644. The core files with no rig twin are `litellm/model-audit` (the
core's stand-in for `oh-model-audit`) and the `ollama-watchdog` unit pair, all three in `CORE_NOT_SHIPPED`.
Of the names in the brief, `lib/notify.py` and `measured_rating.py` were already equal in the port; every other one was missing or different and is synced. Found beyond the brief: the callers settings, the registry overlay,
`model-bootstrap`, `litellm.service`, `strip_thinking` and the unit descriptions.

**Kept in the core despite the ratchet.** Nothing was edited to hide a match: each file stays byte-equal to the rig, and the
counts did not rise in either ratchet (core `tests/private-refs.baseline`: 35 matches, `rig-notify` 3 and `rig-notify-path` 1
in `lib/notify.py` docstrings, `rig-import` 5 in `last_chance.py`, `last_chance_gate.py`, `model-usage-json`, `task-id` 5,
`private-doc` 21). They fall only through the W-items of section 6 (done in the rig first, then re-pinned). The provider
registry still carries Ukrainian text (32 lines, JSON is outside `test_core_bound_files_are_english`).

**Tests (CT 109, nothing local).**
- Core, from `git archive 0dec21d` in `/var/lib/rig-slots/core`: its four `tests/*.py` pass (guard-state-machine,
  model-plan-selection, repair-restart-guard, strip-thinking-reasoning-family); `tests/private-refs.sh` "no new private
  references (35 known)"; `tests/smoke-install.sh` passes (every manifest row lands with its mode and bytes, twice; callbacks,
  units and timers resolve; the planner release imports); the CI greps (key shapes, private addresses), `bash -n` on every
  script, `ast.parse` of every Python file, JSON validity, and "every unit names a tool in `litellm/`" are clean.
- Rig, in a slot built from the rehearsal commit `f0b5c816` (archive) (`installed` + `core/` + `core.pin`):
  `tests/test_core_greps.py test_core_bound_files_are_english.py test_rig_ship_core_switch.py test_core_pin.py
  test_core_copy_parity.py test_core_pin_tool.py test_merge_gate_core_pin.py test_rig_ship.py` = **123 passed**, none
  skipped. The full suite was not run (not needed for step 1; step 3 of the procedure in OPERATOR.md owns it).

**The rehearsal against the live hosts** (`rig/core-pin --rehearse --allow-unmerged 0dec21d`, the rig-ship dry run run on serv1
with its local `pct`, because no python runs locally; `rig-ship` there cannot reach VM 105, so the two 105 targets were read
from the Windows machine). Of the 195 changed files, in rows (a file with several targets has several): **134 `already live`** rows (132 read by rig-ship, plus `/usr/local/lib/filestore.py`
`b0ef9349` and `envfile.py` `af8f21ee` on 105, read by ssh and equal to the core blobs), **1 write** (`CORE_PIN` on 104, as
designed), **1 DRIFT**, and the rest `skip` (core docs, tests, install, `quickstart/`, the `ollama-watchdog` files, `model-audit`, and four core
files this rig never installs: `litellm-local-fixes`, `llm-agent`, `model-bootstrap`, `provider-upstream`; plus the new memory
drop-in, which is NOT_LIVE), no `REFUSED`, no `installer:` line.

**The one live drift, resolved the other way.** `rig-ship` exited 3 on `104:/etc/systemd/system/model-refusals.timer`: `cdccf7e0` live,
`356ccb16` at `installed` (and in the core). The live file says `OnUnitActiveSec=10min`, dated 2026-09-07; the repository said `30min`
and the tool's docstring "Every half hour". Everything that reasons about the cadence assumes 10 minutes (SETUP-CORE.md:136, rig-run,
`cooldown_bound.py`, rig-overseer, task rig-model-12), so the live file was right and the repository wrong. After the independent
review the repository follows the host: `devtools-stacks/systemd/model-refusals.timer` is now **byte-identical to the live file**
(`cdccf7e058069054b0b43dbeeddd6bf3`; the other lines, `OnBootSec=8min`, `AccuracySec=1min`, the description, were already equal), the
docstring of `model-refusals` says "Every 10 minutes", and the core carries the same two lines (`0b2f418`). Nothing is written to the
timer on 104; the dry run shows it `already live`. The tool's own file does change (a docstring), so it is one ordinary `write`.

**Review fixes (branch `fix/core-pin-guards`, from `installed` = `a7b7f281` (archive: «rig-ship: move CT 109 checkout's own installed branch with its HEAD»), with this document merged in).**
1. rig-ship refuses (exit 2) before any host is read or written, dry runs too, when `installed` (or the `--from` base) is not an
   ancestor of the commit: a branch cut before a newer ship would write the older files back. `git merge installed` into the branch first.
2. The timer: see above.
3. Pin guards. `<sha>:core` without a `core.pin` is refused (a rollback removes both and passes). The pinned commit is looked up in the
   core checkout (`$CORE_PIN_REPO`, else `~/Domains/free-llm-core`: the way `rig/core-pin` finds it): its tree must be the tree
   `core.pin` names, and it must be on that checkout's `origin/main`, unless `rig-ship --allow-unmerged-core` (`rig/core-pin --rehearse
   --allow-unmerged` passes it on). With no core checkout on the machine the check cannot run and refuses the same way, so a ship
   from serv1 needs the flag. The merge gate (`core_pin_gate`) cannot see the core checkout from CT 109, so it mirrors only what the
   branch itself shows: a branch whose `core.pin` names a tree other than the branch's `core/` never merges.
4. The rig now has `.freellm/branch` (`installed`), so the merge gate and the rooms judge a rig branch against the live line, not the
   stale `main`. Effect to know: a rig room's merge target is now `installed` too. Nothing but `rig-ship` should move that branch
   (OPERATOR.md, rig-ship), so how a rig room merges needs a look before the first rig room runs after this ships.
5. This section's commands (below).

**Commands for the operator** (WSL; nothing here was run). Run each block from the repo root named in its comment, never from a subdirectory.
```
# 0. back up the live timer before anything is pushed (read-only; its md5 must be cdccf7e058069054b0b43dbeeddd6bf3)
ssh root@192.168.1.152 "pct exec 104 -- cat /etc/systemd/system/model-refusals.timer" > ~/model-refusals.timer.live-2026-10-18
md5sum ~/model-refusals.timer.live-2026-10-18

# 1. ship the guards branch first: it carries the rig-ship guards, the gate (rigcore installer on CT 109), the 10-minute docstring and
#    .freellm/branch. Test it in a CT 109 slot as in step 4 below, then:
cd ~/Domains/free-llm/.claude/worktrees/core-guards        # rig root of fix/core-pin-guards
git merge-base --is-ancestor installed HEAD && echo "installed is contained"
rig/rig-ship $(git rev-parse HEAD) --dry-run               # the timer row must read "already live"; no DRIFT
rig/rig-ship $(git rev-parse HEAD) --yes                   # moves installed to it

# 2. merge the port into core main and push it to the mirror (head 0b2f418daecd)
cd ~/Domains/free-llm-core
git fetch origin && git checkout main && git merge --ff-only port/rig-gateway-2026-10-18
git push origin main                                       # the mirror ssh://<apphost>/srv/git/free-llm.git

# 3. the pin commit, in a worktree cut from the NEW installed (it already holds this document and the 10-minute docstring,
#    so core/ and the old copies stay byte-equal)
cd ~/Domains/free-llm && git worktree add .claude/worktrees/core-switch -b feat/core-pin installed
cd .claude/worktrees/core-switch                           # rig root of feat/core-pin
rig/core-pin --rehearse 0b2f418daecd                       # every row "already live", one CORE_PIN write, 0 DRIFT
rig/core-pin 0b2f418daecd                                  # commits "core: pin 0b2f418d"
git show --stat HEAD | tail -3; git diff installed HEAD --stat -- devtools-stacks   # the second must be empty

# 4. tests in a CT 109 slot (OPERATOR.md, "Switching the gateway", step 3), then, immediately before the ship, from the same root:
git merge-base --is-ancestor installed HEAD && echo "installed is contained"
rig/core-pin --rehearse 0b2f418daecd                       # again: installed or the hosts may have moved since step 3
rig/rig-ship $(git rev-parse HEAD) --dry-run
rig/rig-ship $(git rev-parse HEAD) --yes                   # writes /etc/litellm/CORE_PIN only, moves installed
```
Not part of this step: the `rig-carry-tools` retirement, `conftest`/`hosts.toml` repointing, and the removal of the old copies
(step 2); CT 109's own `installed` branch in `/mnt/mega/free-llm` reads `0d5f4b38` (archive: «docs: mirror drift reconcile 2026-10-13») (an ancestor), behind the WSL one - rig-ship's
record step moves it, but it is worth a look.

## 8. Status 2026-10-19: step 2 is prepared (branch `feat/core-step2`, from `installed` = `54eea541` (archive: «core: pin 8b9f4734»), nothing shipped)

The rig no longer carries its own copies of the core-bound files. `core/` (pin `8b9f4734`) is the only copy of the 157 files of
`rig/core-bound.txt`; the list now names their `core/` paths. Done in this step, and where it is explained for the operator
(`docs/OPERATOR.md`, "The rig stops carrying its own copies of core files"):

- **155 old copies deleted** from `devtools-stacks/` (litellm, systemd, host-scripts/envfile.py). Before the delete, the blob and the mode of
  each equalled its `core/` file (checked against the git tree, 0 differences).
- **Two files stay in both places on purpose:** `devtools-stacks/rig-core/rigcore/common/filestore.py` and `devtools-stacks/rig-core/pkginstall.py`.
  The rigcore package imports `rigcore.common.filestore` throughout and its installer imports `pkginstall` from beside itself; the release is
  laid from a git archive of `devtools-stacks/rig-core`, which has no `core/`. `tests/test_core_copy_parity.py` holds them byte-equal to
  `core/lib/`, and refuses any other copy under the old paths.
- **Readers repointed:** the whole test suite (`conftest.GATEWAY_DIR`, `GATEWAY_LIB`, `CORE_SYSTEMD`, `RIG_GATEWAY_DIR`, `gateway_tree()`,
  `gateway_file()`), `rig/mcp/hosts.toml` (17 rows, the planner tree row, and a new `core.pin` row for `/etc/litellm/CORE_PIN` through
  `repo_line = "commit"` in rig-ops), `shared-copies.json`, `oh-provision`, the root `install.sh` and `setup.sh`,
  `rig/model-plan-live-diff`, `rig/modelplan-state-map`, the move tool's default, and `rig-carry-tools` (TOOLS empty, registry out of FILES).
- **Removed with the copies:** `tests/test_core_parity.py` and its allow-list, `rig/make-core.sh`, `rig/core-manifest.py`, `rig/split-inventory.py`.
- **Not done here (step 3 and 4 of the table in section 5):** the gateway-only tests stay in `tests/`; the root duplicates of the core's
  `install.sh`, `SETUP-CORE.md`, `README-core.md`, `quickstart/` and `docs/providers-registry.json` stay (the root `install.sh` carries
  `--rebuild`, which the core's does not, and the panel falls back to the registry in `docs/`); `rig-manifest.py` / `make-rig.sh` (the
  rig's public build) still list `devtools-stacks/litellm`.
