# Rig maintainability audit (2026-09-29)

Owner request 2026-09-29: "look at other places to refactor, so the code is easy to maintain and
understand." Measured against `origin/main` (local checkout was in sync at fetch time, `HEAD...origin/main`
0/0). Read-only: no code changed by this pass. Four items were already filed and are referenced, not
repeated: `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app` (bridge.py, 22,836
lines), `rig-panel-2026-09-29-the-panel-server-carries-its-whole-front-end-as-python-strings`
(review-server, 15,339 lines), `rig-repo-2026-09-29-patch-scripts-carry-whole-copies-of-the-files-they-patch`
(rig/, 891 files, 11 MB), `rig-model-2026-09-29-model-plan-is-4500-lines-in-one-script` (model-plan, 4,502
lines).

## Verdict: the 10 changes with the best effort/benefit, ranked

1. **`rig_notify()` is retyped, identically, in four timer scripts** — `devtools-stacks/host-scripts/model-watch-notify:75`, `sk-worktree-rooms:129`, `canvas-lane-follow:145`, `room-outcome-audit:175`. One shared module fixes four places at once. (§1)
2. **The docker-exec canvas API helper is byte-identical in two timers** — `oh-pending-flush:37` and `oh-sandbox-reap:43` both define `def api(path): sh("docker","exec","openhands-app","curl","-s", f"http://localhost:3000/api/v1{path}")`. Five-line extraction. (§1)
3. **`master_key()` is reimplemented seven times in `devtools-stacks/litellm/`, and at least two versions disagree** — `model-prune:102` greps `.env`/`config.yaml` for the string `"sk-"`; `litellm-reload:254` instead resolves `general_settings.master_key`'s `os.environ/...` reference through the parsed YAML. Same name, same purpose, two different sources of truth — a master-key rotation is not guaranteed to reach both. (§1)
4. **Five to six scripts read the panel-token file independently of the one place that already owns it** — `rig/panelauth.py` (spliced into `review-server` by `install.py`) is the only writer; `rig-stale-holds:454` (`_panel_token`), `rig-autodispatch:382`, and `rig/mcp/rig_ops.py:262` (`_panel_token_script`) each reimplement the read. A token-format or permission change is applied once and silently missed elsewhere. (§1, §4)
5. **Eight files hand-roll the same UTC "Z" timestamp parse** — `datetime.fromisoformat(x.replace("Z", "+00:00"))` appears verbatim in `opencode-usage:194-195`, `shared-checkout-write-watch:112`, `rig-update:274`, `review-server:5393`, `rig-overseer:560`, `oh-sandbox-reap:59`, `room-outcome-audit:234`, `oh-conversation-monitor:152`. No shared helper exists. (§1)
6. **`rig/mcp/rig_ops.py` (1,147 lines) defines a local `sh(cmd, timeout=N)` subprocess wrapper eight separate times** — lines 325, 350, 367, 377, 387, 490, 681, 861 — each a near-identical closure inside a different MCP tool function. In-file, not even cross-file. (§1, §5)
7. **Three gateway scripts plus one host script bypass `rigconf.py`'s own fallback convention** — `rigconf.py`'s docstring says this exact bug ("ten scheduled scripts carried `/mnt/mega` as a literal... nothing fails loudly") was already fixed once; `model-context-bench:54` (`PROJECTS = "/mnt/mega"`), `rig-inventory-local:25-26` (two literal path variants), `model-budget:27` (`METER = "/mnt/mega/..."`) carry no env/rig.conf fallback at all, and `project-map:435-441` hand-parses `/etc/rig.conf` instead of importing `rigconf`. (§3)
8. **Two independent git-wrapper families duplicate git-safety logic** — `bridge.py`'s `git_commit_task` (10110), `git_start_branch` (10678), `git_finish_branch` (12592), `git_changes`/`git_commits`/`git_commit_changes`/`git_diff` (19196-19216) vs. `review-server`'s `git_in`/`git_ok_in`/`git_ok` (72-105). A git-safety fix (e.g. the CR-only-dirt handling `git_finish_branch` already does) has to be reasoned about, and reimplemented, in two unrelated files. (§1, §4)
9. **The task backlog's own severity field has drifted from the schema it documents** — of 169 files in `docs/TASKS/proposed/`, 11 (6.5%) use `severity` values outside `{minor, moderate, important, major}`: `critical` ×7, `low` ×2, `medium` ×1, `info` ×1; one file quotes `proposed_on` as a YAML string where all 168 others leave it bare. Two areas (`rig-model` 51, `rig-panel` 30) hold 48% of the backlog. (§8)
10. **`sk-run` (1,532 lines) and `sk-worktree` (884 lines) are the app host's whole SSH attack surface, in bash, with almost no tests** — `sk-run` is the forced command bound to the serverkit-mcp SSH key (`SSH_ORIGINAL_COMMAND` matched through three nested `case` blocks, lines 489/518/841/1175), 26 shell functions, no unit tests of its own; only 3 files under `tests/` mention `sk-run` or `sk-worktree` at all. (§5, §6)

Ranking logic: 1-6 are pure extractions (small diff, no behaviour change, remove a whole class of "fixed
in one place, missed in the others" bug); 7 repeats a bug class the repo already paid to fix once; 8 and 10
are higher-effort but each closes a real safety gap (a git-safety rule and a root SSH attack surface,
respectively, both currently under-tested); 9 is a five-minute lint that stops the backlog itself decaying
further.

## 1. Duplication

Method: `grep -rn "^def "` repo-wide over `devtools-stacks/` and `rig/` (non-dot files), grouped by
function name, then read every group with more than one hit.

| family | copies (file:line) | proposed single home |
|---|---|---|
| `rig_notify(text, event, title, ...)` | `host-scripts/model-watch-notify:75`, `sk-worktree-rooms:129`, `canvas-lane-follow:145`, `room-outcome-audit:175` (4th has an extra `kind=""` param) | new `host-scripts/rig_notify_client.py`, imported the way `rigconf.py`/`room_keys.py`/`infra_fault.py` already are (3 existing importers confirm the pattern works) |
| docker-exec canvas `api(path)` | `host-scripts/oh-pending-flush:37`, `oh-sandbox-reap:43` (identical body) | shared `host-scripts/canvas_client.py` |
| `master_key()` / `_master_key()` | `litellm/model-prune:102`, `tool_probe.py:249`, `model-repair:160`, `litellm-reload:254`, `rig-api:212`, `model-autoroute:94`, `llm-verify:17` — **not all identical**: `model-prune` greps for the literal `"sk-"`; `litellm-reload` resolves the YAML env-var reference | new `litellm/gateway_auth.py`, following the existing `litellm/budget_gate.py` / `chain_deadline.py` / `rating_match.py` shared-module convention |
| `panel_token()` / `_panel_token()` / `_panel_token_script()` | writer: `rig/panelauth.py` (spliced into `review-server:8446`); independent readers: `rig-stale-holds:454`, `rig-autodispatch:382`, `rig/mcp/rig_ops.py:262` | readers import a read-only helper from the same module `panelauth.py` already installs into, instead of reimplementing the read |
| UTC "Z" parse | `litellm/opencode-usage:194-195`, `host-scripts/shared-checkout-write-watch:112`, `rig-update:274`, `review-server:5393`, `rig-overseer:560`, `oh-sandbox-reap:59`, `room-outcome-audit:234`, `oh-conversation-monitor:152` (8 files, 9 sites) | one `parse_iso_z(s)` in a shared `host-scripts` time module |
| subprocess wrapper `sh()`/`run()` | at least 15 independent top-level defs across `devtools-stacks` (`rig-inventory-local:28`, `oh-pending-flush:26`, `project-map:36`, `oh-sandbox-reap:32`, `project-brief:54`, `sk-mem:70`, `hooks-dispatch.py:42`, plus litellm's `model-widen:194`, `model-repair:167`, `litellm-engine-watch:123`, `model-autoroute:114`, `rig-gateway-watch:27`) **and 8 more local closures inside a single file**, `rig/mcp/rig_ops.py` (lines 325, 350, 367, 377, 387, 490, 681, 861) | acceptable that each script keeps a one-liner wrapper (they differ in default timeout and error handling by design), but `rig_ops.py`'s 8 in-file copies should collapse to one module-level `_sh(cmd, timeout=8)` with timeout passed per call |
| git wrapper | `bridge.py`: `git_secrets_in_staged` (9896), `git_commit_task` (10110), `git_start_branch` (10678), `git_finish_branch` (12592), `git_changes`/`git_commits`/`git_commit_changes`/`git_diff` (19196-19216); `review-server`: `git_in` (72), `git_ok_in` (87), `git_ok` (105) — two unrelated families for "run git safely in a project dir" | out of scope until the bridge.py split (`rig-core-2026-09-29-...`) lands; flagged here so that split's design includes review-server's needs too |
| atomic write | 4 *identical* `_atomic_write(path, text)` defs with the same trailing comment ("same directory, so the rename is atomic") in `litellm/model-prune:33`, `litellm-unpin:27`, `model-watch:41`, `model-guard:60`; separately, ~90 ad-hoc `tmp = path + ".tmp"; ...; os.replace(tmp, path)` inline call sites across the rest of the repo (bridge.py alone: 10+) | the 4 identical ones are a trivial one-function extraction; the ~90 ad-hoc call sites are each already correct (os.replace is atomic) and not worth touching — cite as pattern, not as a task |
| `goal_*` readers | `bridge.py` owns writes (`set_goal:9563`, `save_goal:9742`, `remember_goal:9772`, `recall_goal:9791`, `bump_goal:9828`, `push_goal:18567`); `model-outcomes:119` (`goal_records()`), `rig-stale-holds`, `review-server`, `rig-autodispatch` all read the same `*.goal.json` files directly rather than through a shared reader | lower priority: readers only need 3-4 stable fields (test_*, review_*, branch, worktree) and the format is already documented in the architecture skill; a shared reader is nice-to-have, not filed separately here |

## 2. Dead code

- **No dead systemd-installed script found.** Cross-checked every script name in `devtools-stacks/systemd/*.service` against `devtools-stacks/host-scripts/`, `devtools-stacks/litellm/`, `devtools-stacks/app-host-scripts/` at `origin/main`: every `.service`'s `ExecStart` target exists, and every script with an install path is referenced from `oh-provision`, `stack-update.sh`, or a `.timer`. The local worktree shows `sk-worktree-rooms.service`/`.timer` as deleted, but `origin/main` still carries both and `oh-provision`'s install list is unaffected — treated as uncommitted local noise, not a repo fact, per the rig-architecture skill's "never trust the working files as current."
- **`rig/review-server` (4,863 lines)** — already flagged in the filed `rig-repo-...` task as a dead first-commit copy; not re-filed here.
- **Two identical `compress/` skill trees** — `devtools-stacks/openhands/skills/compress/scripts/{compress,validate,detect}.py` (227/189/121 lines) and `devtools-stacks/openhands-canvas/skills/compress/scripts/{compress,validate,detect}.py` (same line counts) are near-duplicate directory trees, not obviously dead but worth a follow-up "which of `openhands/` and `openhands-canvas/` is the live one" question — out of scope for this pass (not measured which container mounts which).
- **Bare `except`:** `bridge.py` has 15 bare `except Exception:`/`except:` blocks (grep count); `docs/TASKS/done/` already documents 22 distinct fail-open bugs from this exact pattern (e.g. `rig-model-90-a-health-check-probe-can-silently-spend-a-providers-shared-quota.md`, `rig-health-16-notify-never-fires-and-a-parse-cannot-catch-why.md`). Not filed as a new task: each instance needs individual judgement (some are deliberately fail-open), and the repo's own history shows they get caught one at a time already. Noted here as a pattern to keep watching, not a lever to pull today.

## 3. Configuration sprawl

`/etc/rig.conf` + `host-scripts/rigconf.py` already exist and are the right single source of truth: 53
files read `rig.conf` directly or through `rigconf.get(name, fallback)`, which itself layers
env var → `/etc/rig.conf` → literal fallback (`rigconf.py:1-31`). Its own docstring records that this
was written specifically because "ten scheduled scripts carried `/mnt/mega` as a literal ... nothing
fails loudly, which is what makes it worth fixing."

That fix did not reach every script:
- `litellm/model-context-bench:54` — `PROJECTS = "/mnt/mega"`, no fallback chain at all.
- `litellm/rig-inventory-local:25-26` — `SHARED = ["/mnt/mega/...", "/opt/data/cloud/mega/Domains/..."]`, a literal two-path list instead of one `rigconf.get()` call.
- `litellm/model-budget:27` — `METER = "/mnt/mega/free-llm/measurements/context-meter.tsv"`.
- `host-scripts/project-map:435-441` — `projects_root()` hand-parses `/etc/rig.conf` line by line, duplicating `rigconf.get()`'s own logic instead of importing it.

Other sprawl noted, not filed as separate tasks (each is a one-line fix folded into item 7 above or
already covered elsewhere):
- `CANVAS_URL` vs `CANVAS_BASE_URL`: two different env var names for the same address, with two different
  default ports (`review-server.service:9` sets `CANVAS_URL=http://localhost:8000`; `oh-pending-flush:39`
  and `oh-sandbox-reap:45` hardcode `http://localhost:3000/api/v1` — the *old* canvas port — with no env
  var at all).
- 57 files under `devtools-stacks/`+`rig/` contain a literal `192.168.1.x` address; most are inside
  comments/docstrings explaining *why* (consistent with the "why-comments" convention below), a sample
  of 10 checked found only `rig.conf` and `mcp/hosts.toml` actually assigning one to a variable used at
  runtime — the rest are documentation. Not a real sprawl problem once verified; recorded so it is not
  re-measured from the raw grep count next time.

## 4. State files

Every JSON/JSONL state file this pass found readers and writers for, from the architecture skill's
"Records" table plus grep for `.json"` path constants:

| file | writer(s) | reader(s) | atomic? |
|---|---|---|---|
| `<cid>.goal.json` (`run-snapshots/`) | `bridge.py` (`save_goal:9742`) | `bridge.py`, `review-server`, `rig-autodispatch`, `rig-stale-holds`, `model-outcomes:119` | yes — bridge.py writes via `os.replace` at several sites (e.g. 9601) |
| `cards/<cid>.json` | `bridge.py` (`os.replace(tmp, card_path(cid))`, 13669) | `review-server`, panel API `/api/card` | yes |
| `<cid>.decision.json` / `.decision.result` | `bridge.py` (8735: `os.replace`) | `review-server`, panel `/api/decide` | yes |
| `panel-token` (`/var/lib/review-server/`) | `rig/panelauth.py` via `review-server` | 5-6 independent readers (§1 item 4) | write path uses plain `open()...write()` + `os.chmod`, **not** `os.replace` — a crash mid-write could leave a truncated token file; low risk (rewritten rarely, only on rotation) but worth noting since every other state file in this table uses the tmp+replace pattern |
| `usage.json` / `guard.json` (gateway, contract v1) | various `litellm/model-*` scripts | `model-guard`, `model-plan`, panel | yes (`os.replace` confirmed at multiple sites) |
| `providers-state.json` | `provider-apply`, `provider-discover`, `provider-state` | `model-plan`, `model-guard` | yes |
| `quality-index.json` (4,625 lines) | `quality-index-build` | `model-plan`, `model-budget` | yes |
| `telegram.off` | bridge.py / panel toggle | bridge.py | not JSON — a sentinel file, no atomicity concern |
| `notices.json` (rig-notify) | `litellm/rig-notify:203,232,536,615` (4 separate `os.replace` call sites in one file) | panel `/api/dash/notices`, `canvas-lane-follow`, `room-outcome-audit` | yes, but 4 independent read-modify-write sites in the same file is itself a small race surface (two concurrent invocations of `rig-notify` can each read-modify-write between the other's read and write); not measured whether a lock exists — flag for whoever next touches `rig-notify` |

No non-atomic JSON writer was found among the higher-traffic state files (goal, card, decision, usage,
providers, quality-index all use `tmp` + `os.replace`). The one write path that does **not** follow the
pattern is the panel-token file itself (see table) — low severity given its write frequency, noted rather
than filed.

## 5. Language / shape

Bash files over ~300 lines (repo-wide, non-generated):

| file | lines | shape note |
|---|---|---|
| `app-host-scripts/sk-run` | 1,532 | forced SSH command, 26 functions, three nested `case "$cmd"`/`case "$verb"` dispatch blocks (lines 492, 518, 841, 1175); only 3 test files under `tests/` reference `sk-run` at all |
| `app-host-scripts/sk-worktree` | 884 | same dispatch shape as `sk-run`, same low test coverage |
| `host-scripts/oh-provision` | 781 | install/provision script — plausibly a one-shot bootstrap, lower priority to restructure |
| `host-scripts/oh-apply-config` | 305 | — |

Everything else large in the repo is Python without functions/tests already covered by the filed tasks
(bridge.py, review-server, model-plan) or is a `.json`/`.html` data/template file.

Python scripts without functions worth a callout: `rig_ops.py`'s repeated in-file `sh()` closures (§1)
are themselves a shape problem as much as a duplication one — the file reads as 40+ small tool functions
each re-deriving its own subprocess plumbing rather than sharing one.

Error handling: 15 bare `except`/`except Exception:` in `bridge.py` (see §2); the repo's own
`docs/TASKS/done/` history names 22 prior bugs from exactly this shape. No new lint proposed (see §2
reasoning) but it is the single most-repeated *bug class* this audit found in the done-tasks history, so
any future refactor of bridge.py (the filed `rig-core-...` task) should treat "narrow every `except`"
as part of that work, not a separate pass.

## 6. Tests

Layout: `tests/` (63 top-level `test_*.py`), `tests/tier2/` (5 files), `tests/tier3/` (2 files), `tests/js/`.
Three `conftest.py` files, tier2 and tier3 each `importlib.util.spec_from_file_location`-loading the tier
below them (`tests/tier2/conftest.py:20-21`, `tests/tier3/conftest.py:15-16`) rather than a normal package
import — a workaround for the scripts under test not being packages.

`tests/conftest.py` (536 lines) carries `load_symbols_from_script(path, names, extra_globals=None)`
(line 440) which `ast.parse`s a target script, slices out only the named top-level `def`/`class`/`Assign`
nodes, and `exec()`s each into a namespace — because, per its own docstring, "`model-usage-json` dials
Postgres and reads `/etc/litellm/*` the moment it is imported" (no `__main__` guard). This is a genuinely
clever workaround, but its existence is itself evidence for the shape problem in §5: scripts written to
run top-to-bottom at import time cannot be tested without surgery. Not filed as its own task — it is a
symptom of the same "scripts should be modules with a `main()` guard" issue the bridge.py/model-plan
splits already address; once those land, this loader's necessity shrinks accordingly.

Test-to-code coverage was not fully measured (git log --since=14.days --name-only frequency vs. tests
referencing changed functions was attempted but the working tree's git history for individual files
could not be walked reliably from inside this worktree in the time available — see "could not measure"
below). The one gap directly measured: `sk-run`/`sk-worktree` (2,416 combined lines) have 3 referencing
test files total.

## 7. Naming and docs

- **`SETUP-NEW-RIG.md:3-4`** opens with "What it is: an OpenHands Canvas agent driven from Telegram" and
  frames Telegram as the primary interface throughout (`Telegram bot` row in the setup table, `merging
  itself stays a person's decision in Telegram — there is no merge button in any panel view, by design`,
  line 386). This contradicts the `rig-architecture` skill's own framing: "A panel is the owner's primary
  surface. Telegram only mirrors it and is optional." Whether the "no merge button in any panel view"
  line in SETUP-NEW-RIG.md is itself stale (the skill's Records table lists `/api/decide` as a panel API
  used "the same code path as Telegram") was not independently verified against live review-server code
  in this read-only pass — flagged as doc/doc disagreement, not doc/code disagreement, until someone
  checks review-server's actual `/api/decide` handler against a merge button in `panel.js`.
- **Long history-essay comments**: many files carry multi-paragraph comments that read as changelog
  entries ("Measured 2026-09-28 (rig-panel/rig-bridge): the old plain `os.replace()` this replaces left
  ..." — `review-server:3733`; similar at `:3872`, `:6502`). These are genuinely useful for a reader
  encountering the code cold (they explain *why*, with a measurement), which is the convention the repo
  already documents it wants (`rig-panel-2026-09-29-...` and others cite exactly this style approvingly).
  The judgement call: they help more than they hurt *as comments*, but several duplicate what a linked
  task file in `docs/TASKS/done/` already says permanently — a shorter comment plus "see
  `docs/TASKS/done/rig-panel-...md`" would keep the win without carrying the whole essay in two places.
  Not filed as a task (a style judgement, not a measured defect); recorded as the convention to apply
  going forward: **why-comments short, history in task files/commit messages**, already how the newest
  filed tasks in this pass are written.

## 8. The docs/TASKS/proposed backlog

Measured directly from `docs/TASKS/proposed/*.md` frontmatter (169 files):

- **Age**: oldest `proposed_on: 2026-09-12` (17 days as of today), newest `2026-09-29`. Distribution by
  day: 09-23 (30), 09-29 (23), 09-27 (18), 09-22 (17), 09-24 (15), 09-15 (14), 09-21 (8), 09-16/09-14/09-12
  (4 each), 09-26/09-20 (3 each), 09-28/09-13 (2 each), 09-19 (1). No single-day pile bigger than 18% of
  the backlog; it has been fed steadily rather than dumped.
- **Area balance**: `rig-model` 51, `rig-panel` 30, `rig-bridge` 22, `rig-host` 19, `rig-canvas` 15,
  `rig-apphost` 8, `rig-overseer` 7, `rig-repo` 3, `rig-core` 2, plus a handful of one-off prefixes
  (`room-delegation-*`, `free-llm-self-repair-*`, `pie-js-*`). `rig-model` + `rig-panel` alone are 48% of
  the backlog — consistent with those being the two most actively developed areas, not obviously a
  problem, but worth a periodic "close or merge the oldest 20% of one area" pass if it keeps growing.
- **Schema drift**: `severity` should be one of `{minor, moderate, important, major}` (this task's own
  instructions, matching the vast majority of files). 11 of 169 (6.5%) use other values: `critical` (7),
  `low` (2), `medium` (1), `info` (1). One file (`generated_by: measurement`/`proposed_on:` block) quotes
  `proposed_on: "2026-09-29"` as a string where every other file leaves the date bare — harmless to YAML
  parsing but an inconsistency a future automated triage over this field would trip on.
- **Duplicates**: no two files share an `id`; a light scan for same-sentence titles across areas found
  none exact, though several `rig-panel` files address overlapping panel-loading-slowness symptoms
  (`tasks-load-slowly-and-review-fires-one-call-per-room`, `the-settings-payload-is-refetched-on-every-page`)
  that a future pass could plausibly merge into one task — not filed here, out of scope (panel behaviour,
  not backlog-system maintainability).
- **`done/`**: 249 files, `evidence/`: 11 files — both are working as expected (an append-only record and
  a smaller working set), no maintainability issue found there.

## Target structure sketch

```
devtools-stacks/host-scripts/
  rigconf.py                 # existing — config source of truth, keep as-is
  rig_notify_client.py        # NEW — the rig_notify() family (§1 #1)
  canvas_client.py             # NEW — the docker-exec canvas api() family (§1 #2)
  rig_time.py                  # NEW — parse_iso_z() and friends (§1 #5)
  # panel-token readers import from rig/panelauth.py's installed copy (§1 #4),
  # no new file needed — it already exists, just isn't imported everywhere

devtools-stacks/litellm/
  gateway_auth.py               # NEW — master_key() (§1 #3), alongside existing
                                # budget_gate.py / chain_deadline.py / rating_match.py convention

rig/mcp/rig_ops.py
  _sh(cmd, timeout=8)           # one module-level helper replacing 8 in-file closures (§1 #6)
```

No single new "config module" is proposed beyond what exists: `/etc/rig.conf` + `rigconf.py` already are
that module. The fix is closing the four remaining gaps (§3), not building a new layer.

No single new "state-file helper" is proposed either: the tmp+`os.replace` pattern is already followed
almost everywhere; the one gap (panel-token's plain write) is small enough to fix inline when someone
next touches `rig/panelauth.py`, not worth a shared library for one call site.

## Migration order (each step behaviour-preserving, testable, one commit)

1. `rig_notify_client.py` extraction (§1 #1) — four call sites become one import; test: each of the four
   scripts' existing notify-format tests (if any) still pass; if none exist, add one.
2. `canvas_client.py` extraction (§1 #2) — two call sites; same test bar.
3. `rig_time.py` extraction (§1 #5) — eight call sites, all read-only parsing, easiest to prove
   behaviour-preserving (byte-identical output on the same input).
4. `gateway_auth.py` for `master_key()` (§1 #3) — **higher care**: first reconcile which of the two
   existing behaviours (grep-for-`sk-` vs. YAML env-ref resolution) is actually correct on the live
   gateway, since they currently disagree; only then collapse to one.
5. `rig/mcp/rig_ops.py`'s in-file `_sh()` consolidation (§1 #6) — purely mechanical, single file.
6. Panel-token readers import the installed `panelauth.py` (§1 #4) — requires confirming
   `rig-stale-holds`, `rig-autodispatch`, and `rig_ops.py` can all reach the same module path at runtime
   (they run on different hosts/containers per the architecture skill — verify before assuming a shared
   import path exists; may need the helper duplicated into a small standalone module instead of a true
   shared import, in which case narrow it to one exact copy rather than three near-copies).
7. `rigconf` adoption in the four remaining hold-outs (§3) — mechanical, one call site each.
8. Backlog severity/date lint (§8) — a one-off normalization commit plus, optionally, a cheap CI check
   that flags an out-of-schema `severity` in a new `docs/TASKS/proposed/` file.
9. `sk-run`/`sk-worktree` shape and test coverage (§5, §6) — largest and last: split by the existing
   `case` dispatch boundaries into sourced function files, add tests per verb, one verb group per commit.
10. The bridge.py/review-server git-wrapper unification (§1 git wrapper) — deliberately last, folded into
    whichever of the two filed bridge.py/review-server split tasks lands first, since a from-scratch
    design should account for both call sites rather than merging the two ad hoc.

None of these require a big-bang change: each is either a pure extraction (1-3, 5, 7-8) with no behaviour
change, or is explicitly deferred until a prerequisite (4, 6, 10) or already-filed larger task (9, via
`rig-apphost`) is in flight.

## Could not measure

- **git log --since=14.days --name-only frequency vs. test references**, requested in §6, could not be
  completed reliably from inside this worktree in the time available (the worktree's git plumbing
  refused some compound `cd && git log -- <multiple paths>` invocations as a safety measure against
  cross-worktree operations). The one coverage gap that *was* directly confirmed (`sk-run`/`sk-worktree`,
  §5-6) stands on its own measurement, not on the frequency analysis.
- **Which of `openhands/skills/compress/` vs `openhands-canvas/skills/compress/` is actually live** (§2)
  — both trees are byte-identical in line count; determining which container mounts which requires a
  live read of the deployed containers' mounts, out of scope for a read-only repo-only pass.
- **Whether SETUP-NEW-RIG.md's "no merge button in any panel view" claim is stale** (§7) — requires
  reading `review-server`'s live `/api/decide` handler and `panel.js` together and judging intent, which
  is a panel-behaviour question closer to the already-running `rig-panel` UX audits than to this
  maintainability pass; flagged, not resolved.
