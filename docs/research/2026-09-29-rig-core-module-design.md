# rig-core: module design and migration (2026-09-29)

The owner made this the top priority on 2026-09-29: split the orchestrator so that later changes can be
made in parallel, and so that a subagent can understand the piece it changes. Umbrella tasks:
`rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app` and
`rig-panel-2026-09-29-the-panel-server-carries-its-whole-front-end-as-python-strings`. This document also
takes in `docs/research/2026-09-29-rig-maintainability-audit.md` (see section 6).

Everything below was measured on `origin/main` at 8b0cc14/2b59c26 (archive: «fix: automerge_conditions() asks whether the review read the whole…»; «docs: rig maintainability audit and the refactors it found»). The measurement scripts parsed each
file with `ast`. For every top-level def they recorded the other top-level defs it references, the
module-level names it reads, and the ones it writes: through `global`, subscript assignment, or a
mutating method such as `.update`, `.pop` or `.append`. They also measured git churn from 2026-09-22 and
read the live state of LXC 109 (read-only). The migration steps are filed as
`docs/TASKS/proposed/rig-core-2026-09-29-step-NN-*.md`.

## 0. Why now: what the monolith costs

- On 2026-09-28/29, five agents patched `bridge.py` and four patched `review-server` on the same day. At
  00:59 UTC on 09-29, the live `/opt/stacks/oh-telegram/bridge.py` (md5 `e172cb4c…`) differed from
  origin/main by 268 diff lines, and `/usr/local/bin/review-server` (`c607766d…`) differed by 28. The rule
  "live md5 must equal origin/main before you patch" therefore blocked every agent at once. The rule
  itself is right. What makes it block everyone is that the unit it checks is one 23k-line file.
- **Churn, measured.** Since 2026-09-22 there were 43 commits to `bridge.py`. Mapping each diff hunk to
  its enclosing def and then to the target module below: merge 17, review 13, events loop 12, decide 10,
  gate 9, telegram 9, records 9. 18 of the 43 commits touched three or more target modules.
  `review-server` had 48 commits: dispatch 19, tasks 16, http 13, rooms 12. 27 of the 48 edited the page
  strings, and 6 edited *only* page strings, yet still needed a Python edit and a service restart.
- **Comments.** 10% of `bridge.py` lines are full-line comments and another 10% are docstrings. Many of
  them are dated measurement stories that already exist in a task file.

## 1. Map of bridge.py today

`bridge.py` at origin/main has 23,069 lines and 672 top-level defs, which cover 18,640 lines. The other
~4,400 lines are module level:

- 138 `os.environ` reads;
- `MSG_EN` (361 lines) and `MSG_UK` (344);
- `REVIEWER_BRIEF` (106);
- four tool specs (117);
- `TIER_HINTS`, `TOOL_PROFILES`, `HELP` and `COMMANDS`.

### 1.1 Responsibility clusters (as the code is today)

Functions were assigned by name rules, first match wins, and then by call-graph vote: 664 by rule and 8
by vote. "intra" and "out" count distinct caller->callee pairs. "fan-in" is how many other clusters call
into this one.

| cluster | fn | lines | intra | out | in | fan-in | what it is |
|---|---:|---:|---:|---:|---:|---:|---|
| telegram | 131 | 4,555 | 233 | 216 | 150 | 10 | bot API, markup, topics, stream bubbles, ask buttons, `handle` (1,242 lines) and `handle_callback` (664) |
| merge | 51 | 2,494 | 66 | 156 | 28 | 5 | `merge_allowed`, `automerge_*`, `git_finish_branch` (539), conflicts and `apply_conflict_patch` (256), `take_reviews`, `card_act` |
| review | 76 | 2,144 | 88 | 163 | 44 | 7 | reviewer rooms, the static reviewer, the arbiter, escalation, sweeps |
| supervise | 80 | 1,651 | 75 | 205 | 44 | 6 | nudges, stall and loop detection, recovery |
| canvas | 73 | 1,399 | 107 | 60 | 254 | 11 | OpenHands/canvas client plus `start_conversation` (295) |
| gate | 48 | 1,334 | 55 | 86 | 25 | 7 | `gate_run`, validate, lint, autofix, component gate, hygiene |
| git | 57 | 1,115 | 51 | 77 | 136 | 10 | worktrees, branches, claims, commits |
| loop | 14 | 912 | 13 | 110 | 6 | 2 | `events_loop` (480), hook server, `main` |
| cards | 33 | 869 | 60 | 79 | 36 | 8 | card render and send, preview |
| lanes | 37 | 864 | 34 | 83 | 37 | 5 | tiers, lane waits, handover, refusal streaks |
| records | 31 | 620 | 26 | 38 | 192 | 10 | goal record, tags mirror, stages, plans |
| common | 26 | 433 | 7 | 1 | 329 | 12 | state file, log, i18n, cache |
| notices | 15 | 250 | 24 | 16 | 9 | 2 | the notice gate: tiering, quiet hours, flush |

Note: the `gate_*` functions at lines 1337-1735 (`gate_row`, `gate_quiet`, `gate_flush`, …) are the
**notice** gate, not the test gate. They are named like the test gate, so a first read of the file gets
this wrong.

### 1.2 What couples the clusters

1. **One state dict.** `STATE` and `LOCK` are read by 10 of the 20 target modules and written by 8 of
   them. Its 21 top-level keys are much less shared than that suggests:
   - `bindings` is used by 7 modules, `paired` by 3, and `rooms` and `escalations` by 2 each;
   - the other 17 keys belong to exactly one module each (for example `tg_offset`, `stall_guard`,
     `lane_wait`, `refusal_guard`, `budget_warned`).

   Only one global is ever rebound with `global`: `_BUDGET_LAST`, and only lanes touches it. Everything
   else is mutated in place.
2. **Telegram is the rig's speaker.** Before re-layering, supervise called into telegram 48 times,
   canvas 14, cards 11 and notices 9, through `say`, `say2`, `say_conv`, `tg`, `ensure_topic`, `bind` and
   the bubble helpers. After re-layering (section 2), 30 of the 31 remaining upward edges end in Telegram
   functions. That is the adapter seam the owner asked for.
3. **Config.** Of the 270 read-only module-level names that functions read, 16 are read by three or more
   target modules. `NL` is read by 12, `CANVAS_PROJECT_ROOT` by 9, and `SNAP_DIR`, `CANON_ROOT`,
   `VERDICT_*`, `WORKTREE_ROOT`, `REVIEW_DIR`, `ROOM_CHAT`, `LITELLM_KEY` and `LITELLM_URL` each by 3 to 5.
4. **Couplings that no call graph shows.** Each of these breaks silently if a move ignores it.
   - `goal-watch.py` (798 lines) loads `/app/bridge.py` by path with `SourceFileLoader` and uses 55
     bridge names through `b.` (`say_conv` 12 times, `SNAP_DIR` 5, `oh_get` 4, `git_commit_task` 3, …).
     It does not register the module in `sys.modules`. `goal-watch.service` runs it as
     `docker exec oh-telegram python3 -u /data/tools/goal-watch.py` every five minutes.
   - `review-server`'s `outcome_tool_drift()` parses the **source text** of `BRIDGE_SRC`
     (`/opt/stacks/oh-telegram/bridge.py`) for the outcome-tool declarations. Moving `OUTCOME_TOOL_SPEC`
     out of `bridge.py` makes every panel dispatch report "bridge declares no outcome tool".
   - `gate_caller()` sorts notices into categories by the **function names** on the call stack
     (`GATE_REVIEWS`, `GATE_OTHER`, `GATE_ROOMS`, the `nudge_` prefix) and by
     `co_filename.endswith("goal-watch.py")`. So a rename changes notice routing, and a move does not.
   - **Tests patch bridge functions by attribute.** 95 distinct attributes are assigned on loaded
     modules, about 70 of them bridge functions. The most-patched are `canvas` 15, `conversation_status`
     14, `sk_call` 13, `merge_allowed` 11, `merge_tree_clean` 11, `deliver_review` 11, `branch_load` 11,
     `oh_post` 10 and `lane_available` 10. The loader in `tests/conftest.py` stubs `oh_get`, `oh_post`,
     `sk_call`, `tg` and `tags_mirror` on the bridge module. Once a function lives in another module, a
     stub set on the bridge no longer reaches its callers unless something forwards it.
   - `test_hygiene.py` has a private `SourceFileLoader` of `bridge.py`. `test_review_server_i18n.py`
     reads `review-server`'s source text. `test_fetch_events.py` and
     `test_ceiling_handover_keeps_one_branch.py` execute *historical* `bridge.py` blobs from `git show`.
5. **Duplicates with review-server.** The two files share 10 names:
   - identical code (docstring aside): `render_outcome_section`, `_trim_note`, `crlf_only_dirt`,
     `latinize`, `outcome_tool_call`;
   - diverged: `branch_state` (12 vs 67 lines), `cached`, `known_projects`, `starting_instruction`,
     `tag_fit`.

   `review-server` also carries a verbatim `OUTCOME_TOOL_SPEC` block (~80 lines, ending at `OUTCOME_COPY_END`) because the
   `oh-telegram` container cannot import anything from the host.

## 2. Map of review-server today

`review-server` at origin/main has 15,364 lines and 255 top-level defs, which cover 8,231 lines. Seven
string constants hold about 5,260 lines of HTML, CSS and JS:

- `PAGE_DASH` 2,110;
- `PAGE` (review) 1,267;
- `PAGE_TASKS` 757;
- `PAGE_PROVIDERS` 742;
- `PAGE_SETTINGS` 314;
- `HANDOVER_PAGE` 45;
- `ROOMS_PAGE` 25.

`page_body()` fills in three markers at serve time: the token, the key pin and the defaults. Static
assets are already served from `PANEL_STATIC` (`/usr/local/share/review-panel`). The pages began as
separate `*-page.html` files that `rig/install.py` spliced into these strings (b32c6fb (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…»), 2026-09-10).

| area | fn | lines | intra | out | in | notes |
|---|---:|---:|---:|---:|---:|---|
| dispatch | 46 | 1,726 | 47 | 42 | 11 | `dispatch_task` (481), worktree salvage and continue, preflight, profiles |
| tasks | 38 | 1,302 | 40 | 33 | 20 | the task ledger, attempts, `task_detail` (138) |
| rooms | 42 | 1,139 | 38 | 41 | 37 | the room read model, `dash_rooms` (237), verdict, out-of-steps |
| http | 5 | 797 | 4 | 54 | 0 | `Handler` (676), `serve_tls`, `page_body`, `dash_routes` |
| dash | 30 | 716 | 29 | 16 | 12 | queues, policy, usage, throughput, health |
| settings | 20 | 657 | 26 | 13 | 10 | settings, rig.conf, messenger, project policy |
| close | 24 | 626 | 16 | 9 | 9 | `move_task_file_committed` (144), `close_task_by_hand`, `close_task_on_verdict`, outcome, gate fields |
| providers | 8 | 505 | 7 | 7 | 6 | `dash_providers` (190), `provider_request` (143) |
| common | 22 | 283 | 8 | 2 | 92 | `git_in` and `git_ok`, `cached`, `fetch`, `canvas`, `rig_api` |
| mcp_demos | 8 | 249 | 4 | 2 | 20 | MCP calls, demos |
| notices | 12 | 231 | 9 | 5 | 7 | the notice feed |

The areas are much less tangled than in `bridge.py`. The only widely shared mutable global is `_CACHE`
(6 areas, under `_CACHE_LOCK`). Config comes from `STATE_DIR` (8 areas), `PROJECTS_ROOT` (7), `CANVAS`
(5) and `SNAP_DIR` (4). The rig logic in it is:

- **close** — moving a task file in a commit, rendering the outcome section;
- **dispatch** — creating a room: the panel's own copy of what `start_conversation` does in the bridge;
- **the outcome tool** — its schema.

## 3. Target layout

### 3.1 Tree

```
devtools-stacks/rig-core/
  install                        idempotent release installer for 109 (section 5.2)
  moves.json                     name -> module, written by rig/rigcore-move; the one answer to "where did X go"
  rigcore/
    __init__.py                  LAYERS table (below), HOST_SAFE set, __version__ read from MANIFEST.json
    _legacy.py                   migration only: bind(bridge globals()); module __getattr__; deleted in step 18
    common/
      __init__.py                log, NL, cached, cache_drop, poll_now, wake_poller, wake_watcher
      config.py                  all 138 env constants + rigconf.get() for host processes; no logic
      state.py                   STATE, LOCK, load_state, save_state, _merge_state, _apply_tombstones, forget_key
      i18n.py                    lang, set_lang, tr, MSG_EN, MSG_UK, CYR
      text.py                    trim_words, latinize, strip_ansi, clean_title, _split/_parse_frontmatter, bkey, split_bkey
      backend.py                 use_backend, cur_backend, backend, is_canvas, api_base, oh_base, oh_key
      hooks.py                   the late-bound hooks: set_transport/transport(), on_conversation_gone, request_clean_round (s4: reviewer -> handover)
      jsonio.py                  atomic write / safe read (the audit's four identical _atomic_write)
      host.py                    host-process helpers: panel token read, panel_headers, rig_notify client,
                                 parse_iso_z, _install_user_agent, canvas_session_key
    canvas.py        L1          oh_get/oh_post/oh_patch/oh_headers, conversations, fetch_events, send_message,
                                 conversation_status, sandboxes, agent_control, event text helpers (message_text,
                                 tool_summary, event_thought ...)
    serverkit.py     L1          sk_call, sk_parse
    gateway.py       L1          litellm_tiers, gateway_chat_completion, lane_in_router, lane_missing, spend_metadata
    findings.py      L1  pure    sev_key, parse_findings, findings_text, verdict_by_rule, strip_machine_blocks,
                                 clean_test_line, parse_static_review, parse_arbiter_rulings, SEVERITY_* tables
    outcome.py       L1  pure    OUTCOME_TOOL, OUTCOME_TOOL_SPEC, outcome_tool_call, render_outcome_section, _trim_note
    infra_fault.py   L1          moved from host-scripts; /usr/local/lib/free-llm/infra_fault.py becomes a re-export
    records.py       L2          recall_goal, save_goal, set_goal, remember_goal, bump_goal, tags_mirror, tags_recall,
                                 _stage/_set_stage/clear_stage, open_plan_items, bindings (binding, _bindings_of,
                                 binding_projects, binding_tier ...), card store (card_path, card_load, card_update),
                                 project_policy, decision_result
    notify.py        L3          say, say2, say_conv, say_kb, say_all, card_note, room_notice, notice gate
                                 (gate_caller ... gate_flush), conv_target, main_chat, telegram_off, Transport
    git.py           L4          worktree/branch/claims/commit: branch_head, base_branch_cmd, git_commit_task,
                                 claim_of, release_claims, attach/detach_branch, drop_empty_branch, task_home,
                                 junk_pathspecs, merge_target, project_demo, warm_tree, tree_teardown
    room.py          L4          conversation-level acts: inject, resume_or_push, push_goal, deliver_review,
                                 last_agent_text, conversation_calls, conversation_model, stop_conversation,
                                 conversation_gone, fatal_stop, condense_now
    dispatch.py      L5          start_conversation, canvas_agent_settings, profiles, switch_profile,
                                 slot_free, queue_task, project_busy
    gate/            L6          tests.py (gate_run, note_test_result, run_still_valid, component gate, summary_line)
                                 validate.py (validate_/lint_/autofix_gate_run, changed_file_paths)
                                 hygiene.py (hygiene_check, hygiene_gate, hygiene_auto_fix, hygiene_scan_project)
    lanes.py         L6          stronger_tier, tier_chain, next_tier_link, wait_for_lane, switch_and_verify, budget_watch
    preview.py       L6          preview_plan/line/result, card_build_preview, preview_merge_check, card_refresh
    merge/           L7          policy.py (merge_allowed, automerge_conditions, automerge_*, publish_merge_gate,
                                 owner_merge_overlap, crlf_only_dirt) ~520 lines
                                 finish.py (git_finish_branch + salvage/cleanup helpers, sibling_attempts,
                                 _task_close_move_commands) ~870 lines
                                 conflicts.py (conflict_*, dispatch_conflict_resolver, apply_conflict_patch) ~570 lines
    cards.py         L8          send_card, card_facts, card_footer, drive_cards, card_resolved, say_verdict
    review/          L9          reviewer.py (start_reviewer, reviewer_verdict, collect_reviewer_verdicts,
                                 land_review_round, retire_reviewer, capture_outcome, auto_fix_round,
                                 escalate_implementer)
                                 static.py (build_review_bundle, run_static_review, next_review_lane)
                                 arbiter.py (maybe_run_arbiter ...)
                                 sweeps.py (stale changes, gave-up-early, stale runs)
    handover.py      L10         maybe_auto_handover, tier_ladder, second_ceiling_reached, refusal_streak_recover
    supervise/       L10         nudges.py (nudge_*, language, hints)
                                 stall.py (stall_watch, loop_evidence, stuck_recover, commit_progress_recover,
                                 recover_conversation, reviewer_watch, host_watch)
    decide.py        L11         take_reviews, card_act, card_merge, auto_merge_pass, ask_merge, maybe_offer_merge
    telegram/        L12         transport.py (tg, md_to_html, send_document, TelegramTransport)
                                 stream.py (render, stream_*, tools_*, progress_*)
                                 topics.py (ensure_topic, create_topic, bind, unbind, arm_conversation ...)
                                 ask.py (ask_*, kb_*, offer_*)
                                 commands.py (handle)
                                 callbacks.py (handle_callback)
                                 poller.py (telegram_loop, announce_orphans)
    ending.py        L12         goal-watch's pass (commit_left_work, adopt_panel_rooms, check_overlaps, the ending loop)
    loop.py          L13         events_loop, hook_server, hook_touch, refresh_state, adopt_rooms, main
    panel/           L12 (host)  http.py (Handler, routes, serve_tls), pages.py (page_body, the file loader),
                                 hostgit.py (git_in, git_ok ...), rooms.py, tasks.py, dispatch.py, close.py,
                                 dash.py, settings.py, providers.py, notices.py, mcp_demos.py
devtools-stacks/oh-telegram/bridge.py        thin entry: path shim, `from rigcore.loop import main`, main()
devtools-stacks/oh-telegram/goal-watch.py    thin entry: rigcore.ending.run()
devtools-stacks/host-scripts/review-server   thin entry: rigcore.panel.http.main()
devtools-stacks/review-panel/
  pages/{review,dash,tasks,providers,settings,handover,rooms}.html
  panel.css dash.css review.css panel.js uplot.min.*   (as today)
```

The full function-to-module assignment is in the appendix. It is a measured starting point: a step may
move a name to a better home, but it must say why in its commit. `moves.json` records the result.

### 3.2 Layering

A module may import only modules on a **lower** level. Two modules on the same level may not import each
other. `rigcore/__init__.py` holds the table below, and `tests/test_rigcore_layers.py` enforces it with
an AST check of every `import`.

| level | modules |
|---|---|
| L0 | `common.*` |
| L1 | `canvas`, `serverkit`, `gateway`, `findings`, `outcome`, `infra_fault` |
| L2 | `records` |
| L3 | `notify` |
| L4 | `git`, `room` |
| L5 | `dispatch` |
| L6 | `gate.*`, `lanes`, `preview` |
| L7 | `merge.*` |
| L8 | `cards` |
| L9 | `review.*` |
| L10 | `handover`, `supervise.*` |
| L11 | `decide` |
| L12 | `telegram.*`, `ending`, `panel.*` |
| L13 | `loop` |

The assignment above was checked against the real call graph. There are 1,501 cross-module call edges.
All of them point downward except 31:

- **30 end in Telegram functions**, in 19 distinct functions:
  - raw API: `tg` (8 callers);
  - markup: `md_to_html`, `clean_markup`, `split_tables`, `send_rich_table`, `md_to_html_table_fallback`;
  - topics: `is_forum`, `can_manage_topics`, `create_topic`, `ensure_topic`, `revive_topic`, `bind`,
    `arm_conversation`;
  - bubbles: `tools_apply`, `tools_forget`, `tools_clear`;
  - buttons: `kb_retry`, `retry_offered`;
  - files: `send_document`.

  Callers: notify 14, supervise 6, dispatch 3, and canvas, preview and review 2 each, merge 1. These
  become the `notify.Transport` interface: `api(method, **params)`, `send(...)`, `format(md)`,
  `room_topic(cid, title)`, `bubbles_*`, `offer_retry(...)` and `send_document(...)`. `telegram` provides
  the implementation and registers it with `common.hooks.set_transport()` at start-up. Without it, a
  `NullTransport` logs and records to the panel's notice feed. That is also what `telegram.off` means.
- **1 is `canvas.fetch_events -> room.conversation_gone`.** It becomes the
  `common.hooks.on_conversation_gone` hook, which `room` registers at import.

With those 31 edges moved behind hooks, the graph is acyclic. `tests/test_rigcore_layers.py` turns this
into a rule: a new upward import fails the suite.

Coding rules inside `rigcore`. The test enforces them, and the move tool (section 4.1) produces code that
follows them:
- **Import modules, never names.** Write `from rigcore import records as _records`, then call
  `_records.recall_goal(cid)`. Never `from rigcore.records import recall_goal`. A test that patches
  `rigcore.records.recall_goal` then reaches every caller. The alias is `_<module>` because the code
  already uses `state` (47 times), `findings` (25), `outcome` (10) and `room` (8) as local names.
- **Read shared state through its module at call time.** Write `_state.STATE`, `_config.SNAP_DIR`. Never
  rebind a module global from another module. Only one rebinding exists today (`_BUDGET_LAST`), and it
  moves with its only writer.
- **Import must be safe:** no network call, no thread and no write at import time. The one exception is
  `state.STATE = load_state()`, which reads a file, as it does today.
- **HOST_SAFE modules** are the ones a host process (review-server, host scripts) may import: `common.*`,
  `findings`, `outcome`, `infra_fault` and `panel.*`. A HOST_SAFE module may not reference `_legacy`,
  and may not import anything that is not HOST_SAFE. The container-only modules assume the container's
  URLs and `/workspace` paths.

### 3.3 Where every cross-cutting global goes

| today in bridge.py | goes to | rule |
|---|---|---|
| 138 env constants (`SNAP_DIR`, `CANVAS_PROJECT_ROOT`, `LITELLM_URL`, `POLL_*`, …) | `common.config` | constants only; anything computed by calling a function stays with that function's module |
| `STATE`, `LOCK`, `_DISK_SEEN` | `common.state` | `bindings` is only reached through `records` (binding, _bindings_of, …) and `paired` only through `telegram`. The other 17 keys each belong to one module (`notify` gets `_GATE`, `supervise` gets `stall_guard`/`commit_guard`/…, `lanes` gets `lane_wait`/`budget_warned`, `handover` gets `refusal_guard`, `telegram` gets `tg_offset`/`tool_bubbles`/…), which calls `state.section(name)` |
| `_CACHE`, `cached`, `cache_drop` | `common` | unchanged; the cache key already carries the backend |
| `MSG_EN`, `MSG_UK`, `CYR`, `lang`, `tr` | `common.i18n` | unchanged dicts; turning them into JSON is a later, separate change |
| locks: `_TG_LOCK`, `_CARD_LOCK`, `_CARD_BUSY` | `telegram.transport`, `records` (the card store), `cards` | a lock lives with the data it guards |
| the events loop's own state (`_ACTIVE`, `_IN_FLIGHT`, `_LAST_EVENT`, `_ROOMS_DUE`, `_STATUS_SEEN`, `_HOOKED`, `_HOOK_DROPPED`, `_STATE_SEEN`) | `loop` | private to `loop` |
| `_WAKE` (threading.Event), `_DUE`, `_WATCH_WOKE` | `common` (`poll_now`, `wake_poller`, `wake_watcher`) | lower modules can ask for a wake-up without importing `loop` |
| per-module "told once" sets (`_HOPELESS_TOLD`, `_GONE_TOLD`, `_SCHEMA_TOLD`, `_PAGE_TOLD`, `_DONE_TOLD`, …) — 70 mutable globals are private to one module | their module | move with their only user |
| shared by two modules: `_CARD_TICK` (cards, decide, preview), `_RUN_SINCE` (canvas, supervise), `_PENDING` (canvas, telegram), `TOPIC_ALIVE_CACHE` and `_GATE` (notify, telegram), `OUTCOME_MARKS` (review, telegram), `VERDICT_HUMAN` (cards, review), `TOOL_PROFILES` (dispatch, telegram), `BACKENDS` | the lower of the two modules | the higher module reads it through `_lower.NAME` |
| tool specs (`OUTCOME_TOOL_SPEC`, `REVIEW_TOOL_SPEC`, `ASK_TOOL_SPEC`, `CONFLICT_TOOL_SPEC`) | `outcome`, `review`, `telegram.ask`, `merge.conflicts` | one definition each; the canvas registers tools globally by name (memory: canvas-client-tool-versioning) |
| threads: events loop, hook server, telegram poller, gate flusher | started only by `loop.main()` | no module starts a thread at import |

### 3.4 How each process imports the package

Facts on 109 (read-only, 2026-09-29):
- The host runs Python 3.13.5 and the container runs 3.12.14, so `rigcore` targets 3.12.
- `/usr/local/lib/free-llm/` holds `infra_fault.py`, `rig_origin.py`, `room_keys.py` and eight
  `room_keys.py.bak-*` files.
- `rigconf.py` is in `/usr/local/lib/python3.13/dist-packages/`, and three `oh-*.py` files are in
  `/usr/local/lib/`.
- `oh-provision` step 2 installs `host-scripts/*.py` to `/usr/local/lib/<name>`, **not**
  `/usr/local/lib/free-llm/`. On a freshly provisioned host, `infra_fault`, `rig_origin` and `room_keys`
  land where no importer looks, and every importer quietly falls back (`infra_fault = None`). Filed as
  `rig-host-2026-09-29-the-shared-python-modules-install-to-three-different-places`.
- The container mounts `/canvas`, `/data`, `/hooks.json`, `/subagents`, `/usage.json` and
  `/app/bridge.py`, and nothing from `/usr/local/lib`.

Decision: **extend `/usr/local/lib/free-llm/`.** Every host script already runs
`sys.path.insert(0, "/usr/local/lib/free-llm")`: review-server:3059, rig-autodispatch:94,
room-outcome-audit:123, canvas-lane-follow:51, model-outcomes:95, rig-overseer:69 and
shared-checkout-write-watch:42. So `import rigcore` works on the host with no edit to those lines.

- **On the host**, `/usr/local/lib/free-llm/rigcore` is a relative symlink to
  `.rigcore-releases/<sha12>/rigcore`, with `.rigcore-releases/<sha12>/MANIFEST.json` beside it.
- **In the container**, the compose file mounts `/usr/local/lib/free-llm:/usr/local/lib/free-llm:ro`
  and sets `PYTHONPATH=/usr/local/lib/free-llm`.
  - The path inside is the same as outside, so the relative symlink resolves.
  - `docker exec` processes inherit the variable, so goal-watch gets it too.
  - A directory bind mount has no inode trap: a symlink swap inside it is visible at once.
  - `bridge.py` stays a single-file bind mount until step 20. It also *appends*
    `/usr/local/lib/free-llm` to `sys.path` if it is missing, so a test's path, which goes first, wins.
- **The bridge also gains `room_keys`.** It sees `/usr/local/lib/free-llm/room_keys.py` for the first
  time. That is only the code, not the token file, so behaviour does not change. It removes one of the
  two reasons given in `maybe_auto_handover` (bridge.py:11293) for why a handed-over room cannot mint its own key.

## 4. Migration

### 4.1 Tooling that makes a move only a move

- **`rig/rigcore-move --names a,b,c --to rigcore/gate/tests.py` (step 01).** It does five things:
  1. It cuts the named top-level defs, together with the comment block directly above each, and any
     named module-level constants.
  2. In the moved code, it rewrites every bare reference to a name that lives elsewhere to
     `_<module>.<name>`, using `moves.json`. A name still in `bridge.py` becomes `_legacy.<name>`. Across
     all of `rigcore`, it rewrites `_legacy.<name>` to `_<new module>.<name>` for the names this step
     moved.
  3. It adds the `from rigcore import x as _x` imports and `__all__`.
  4. It adds `from rigcore.gate.tests import *` to bridge.py's re-export block.
  5. It updates `moves.json`.

  It works on tokens, so comments and formatting survive. It **refuses** any of these: a local-name
  collision with a module alias; a `global` of a name that is not moving with every writer; a default
  argument or decorator that reads a global which would change owner; a rename.
- **`rig/rigcore-move-check <base-ref>`** proves a step. For every top-level def and constant in the base
  `bridge.py` (and `review-server`), it finds exactly one definition in the new tree. It checks that the
  definition is AST-equal once `_mod.name` is normalised back to `name`. It checks that the only new code
  is imports, `__all__`, re-export lines and the `_legacy` binding.
- **Why this is enough without editing ~40 test files.** bridge.py keeps working unchanged through three
  mechanisms:
  - **`_legacy`:** `rigcore._legacy.bind(globals())`, plus a module `__getattr__` that reads that dict.
    It works whether bridge.py is `__main__`, a test's `bridge_test_N`, or goal-watch's unregistered
    module. A patch on the bridge module changes the same dict.
  - **Forwarding:** when the module is registered in `sys.modules`, as in tests, its `__class__` becomes
    a `ModuleType` subclass whose `__setattr__` also sets the name on its owner module from `moves.json`.
    So `bridge.module.merge_allowed = stub` and `monkeypatch.setattr(module, "sk_call", …)` still reach
    callers inside `rigcore`, and so does the undo.
  - **Star re-exports:** they keep `b.<name>` working for goal-watch and for code still in bridge.py.

### 4.2 Order

The owner asked to start with gate and merge, because they are the most contended: merge 17 and gate 9
of the last 43 commits. They move first, straight after `common`. The price is measured: gate leaves 21
`_legacy` references, merge 32. The move tool rewrites them as their targets move, and a ratchet test
(`tests/rigcore-legacy-ratchet.json`) fails if the count ever grows. For comparison, a strictly bottom-up
order (clients, records and git first) would leave 1 and 5.

| step | moves | fn | lines | `_legacy` refs left by the step |
|---|---|---:|---:|---:|
| 00 | scaffolding: package, install path, mount, shims, loaders, tests, rules into the skills | 0 | 0 | 0 |
| 01 | `rig/rigcore-move`, `rig/rigcore-move-check` (repo only) | 0 | 0 | 0 |
| 02 | `common.*` (config, state, i18n, text, backend, cache, log) | 36 | 442, plus MSG_EN/MSG_UK (705) and 138 env constants | 0 |
| 03 | `gate.{tests,validate,hygiene}` | 37 | 1,172 | 21 |
| 04 | `merge.policy` (merge_allowed, automerge_conditions …) | ~18 | ~520 | part of 32 |
| 05 | `merge.finish` (git_finish_branch …) + `outcome` (spec, render_outcome_section) | ~14 | ~870 | part of 32 |
| 06 | `merge.conflicts` | ~10 | ~570 | part of 32 |
| 07 | clients: `canvas`, `serverkit`, `gateway`; test stubs move to their owner | 60 | 1,012 | 3 |
| 08 | `records`, `findings` | 75 | 1,088 | 0 |
| 09 | `notify` + the Transport interface (Telegram registers itself) | 28 | 460 | 11 |
| 10 | `git`, `room` | 71 | 1,297 | 0 |
| 11 | `dispatch` | 20 | 705 | 3 |
| 12 | `lanes`, `handover`, `preview` | 46 | 1,137 | 1 |
| 13 | `review.{reviewer,static,arbiter,sweeps}` | 58 | 1,795 | 3 |
| 14 | `cards` | 11 | 328 | 0 |
| 15 | `supervise.{nudges,stall}` | 64 | 1,553 | 6 |
| 16 | `decide` | 9 | 684 | 0 |
| 17 | `telegram.*` | 106 | 4,173 | 0 |
| 18 | `loop`; bridge.py becomes an entry point; `_legacy` deleted | 10 | 833 | 0 (end) |
| 19 | tests patch owner modules, the forwarding class is removed, goal-watch moves into `rigcore.ending` | – | 798 | – |
| 20 | container `oh-telegram` renamed `rig-core` | – | – | – |
| 30 | panel pages become files under `review-panel/pages/` | – | ~5,260 | – |
| 31 | the panel imports `rigcore.outcome`; the copy and `outcome_tool_drift` go | – | ~150 | – |
| 32 | panel side areas -> `rigcore.panel.{dash,settings,providers,notices,mcp_demos,hostgit}` | 100 | ~2,640 | – |
| 33 | panel core -> `rigcore.panel.{rooms,tasks,dispatch,close,http}`; review-server becomes an entry point | 155 | ~5,590 | – |
| 34 | host scripts share helpers through `rigcore.common.host` and `rigcore.infra_fault` | – | – | – |

The panel track needs only step 00, so it can run in parallel with the bridge track. The exception is
step 31, which needs step 05. Step 34 also needs only step 00.

**Pieces that have to move with a particular step,** because nothing in the call graph shows them:
- **Step 05** moves `OUTCOME_TOOL_SPEC`. The same step sets `BRIDGE_SRC=/usr/local/lib/free-llm/rigcore/outcome.py`
  in `review-server.service`, so that `outcome_tool_drift()` keeps comparing like with like.
- **Step 09** keeps every function name that `gate_caller()` looks up (`GATE_REVIEWS`, `GATE_OTHER`,
  `GATE_ROOMS`). A test asserts that the category of each listed name is the same before and after.
- **Step 18** keeps `goal-watch.py`'s 55 `b.` names working through the re-exports until step 19.
- **Step 30** retires `rig/install.py`, the old splicer. If it ever ran again, it would put the pages back
  into strings.

### 4.3 What every move step proves (the standard move proof)

Each step is one commit, and can be deployed and reverted on its own. A step is closed only when all of
these hold:

1. **`rig/rigcore-move-check <parent>` passes.** Every def of the parent exists exactly once, is
   AST-equal, and has not been renamed.
2. **`rig/run-tests` tiers 1-3 are green on Linux,** in WSL or a scratch dir on 109 as the rig-change
   skill describes. The test count equals the parent's plus the step's new tests (936/28/26/27+1 skip on
   2026-09-28 is the baseline to beat). `tests/test_rigcore_layers.py` and the `_legacy` ratchet are
   green.
3. **`devtools-stacks/rig-core/install --ref origin/main` on 109** reports every module and `bridge.py`
   md5-equal to origin/main. `rig-ops deploy_parity` agrees.
4. **Live smoke:**
   - `docker logs --since 5m oh-telegram` has no `Traceback`;
   - `rig/panel-smoke` passes;
   - the next `goal-watch.service` run exits 0;
   - **`automerge_conditions()`** gives identical output, with `detail` stripped of ages, for three
     recently reviewed rooms captured before and after the install. Run it inside the container:
     `docker exec -e CIDS="<c1> <c2> <c3>" oh-telegram python3 -c "import importlib.machinery as m,
     importlib.util as u, os, json; l=m.SourceFileLoader('bridge','/app/bridge.py');
     b=u.module_from_spec(u.spec_from_loader('bridge',l)); l.exec_module(b);
     [print(c, json.dumps(b.automerge_conditions(c), default=str)) for c in os.environ['CIDS'].split()]"`.
     It only reads: the card, the goal record, the daily count and a canvas `test -f`.
   - **one real room** reaches its ending after the install: the goal record gains `test_*` and
     `review_*` and a card is written.
5. **If no room ends within the rig's normal cadence,** the step is recorded as "installed, not proven
   live" and stays open. It is not closed on a dry run.

## 5. Deploying a package instead of one file

### 5.1 What changes in the rig-change discipline

- **The unit of parity is the module.** `rig/mcp/hosts.toml` gains
  `[[deploy_parity_tree]] repo_dir = "devtools-stacks/rig-core/rigcore"`, `host = "devtools"` and
  `live_dir = "/usr/local/lib/free-llm/rigcore"`. `rig-ops deploy_parity` compares every `*.py` and the
  release's `MANIFEST.json` sha. `goal-watch.py` joins the parity map; it is missing today.
- **No patch scripts for rigcore.** A change to a `rigcore` module lands in git first, then `install`
  deploys that commit. The installer is the idempotent script, and live parity follows by construction.
  Patch scripts remain for files outside the package. For those, the whole-copy rule in
  `rig-repo-2026-09-29-patch-scripts-carry-whole-copies-of-the-files-they-patch` still applies.
- **Core port rules.** `rigcore` is rig-only and `free-llm-core` has no bridge, so
  `tests/test_core_parity.py` (litellm only) is unaffected. `test_no_private_addresses_in_working_code.py`
  already walks all of `devtools-stacks/`, so it covers `rig-core/` automatically. If the model-plan split
  later puts shared code in the core's `lib/`, that goes through the core parity test, not through this
  package.

### 5.2 `devtools-stacks/rig-core/install` (runs on 109 as root)

```
install [--ref <sha|origin/main>] [--dry-run] [--rollback] [--no-restart]
  1 source    the tree at <ref>: devtools-stacks/rig-core/rigcore + oh-telegram/bridge.py + goal-watch.py
              (a git bundle or tarball piped over ssh from WSL; the MEGA mirror is not trusted for code)
  2 idempotent  if the live MANIFEST sha == <ref> and every md5 matches: "already installed", exit 0
  3 precheck  for every module this ref changes, the live md5 must equal the md5 at the ref's parent;
              otherwise someone else's install is unfinished - stop (the old rule, per module now)
  4 stage     .rigcore-releases/<sha12>/rigcore/, MANIFEST.json {sha, files: {path: md5}}
  5 verify    python3 -m compileall (host 3.13) and, in the container (3.12), an import of every module
              from the staged path; the import-safety rule makes this side-effect free
  6 swap      systemctl stop goal-watch.timer; ln -s .rigcore-releases/<sha12>/rigcore rigcore.new;
              mv -T rigcore.new rigcore (atomic); bridge.py written in place (cat >, never os.replace -
              single-file mount) only if it changed; docker restart oh-telegram; restart review-server if a
              HOST_SAFE module or panel.* changed; systemctl start goal-watch.timer
  7 post      docker logs --since 2m: no Traceback; the md5 table printed; keep the last 5 releases
  --rollback  re-point the symlink to the previous release, restore bridge.py from bridge.py.bak-<sha12>,
              restart the same units
```

`goal-watch.timer` is stopped during the swap. Otherwise the new code could run in a five-minute pass
while the bridge is still on the old code. The moves preserve behaviour, but a partly swapped tree is
still a state nobody tested. `oh-provision` runs `install` before it starts the stack, because the
container cannot start without the package. `stacks-backup` does not need to collect the package: the
releases can be rebuilt from git.

## 6. Folding in the maintainability audit

The audit (`docs/research/2026-09-29-rig-maintainability-audit.md`) proposes new loose modules in
`host-scripts/` for its duplication families: `rig_notify_client.py`, `canvas_client.py`, `rig_time.py`,
a shared panel-token reader, and `gateway_auth.py` in `litellm/`. From step 00 on, the host-side ones
should land **inside `rigcore`** rather than as a fourth set of loose files in
`/usr/local/lib/free-llm`:

| audit task | lands in |
|---|---|
| `rig-host-2026-09-29-the-same-notify-wrapper-is-retyped-in-four-timers` | `rigcore.common.host.rig_notify` |
| `rig-host-2026-09-29-five-scripts-read-the-panel-token-file-by-hand` | `rigcore.common.host.panel_token` |
| `rig-host-2026-09-29-eight-scripts-hand-roll-the-same-utc-z-timestamp-parse` | `rigcore.common.host.parse_iso_z` |
| `rig-canvas-2026-09-29-two-timers-carry-an-identical-canvas-api-helper` | `rigcore.common.host` |
| `rig-bridge-2026-09-29-two-git-wrapper-families-duplicate-git-safety-logic` | `rigcore.git` (container) and `rigcore.panel.hostgit` (host) |

The shared part of the git families is the *rules*, not the I/O: `crlf_only_dirt` (already identical)
and the dirty-tree and untracked-salvage predicates. The rules become pure functions in `rigcore.git`,
which both wrappers call. Merging the two I/O layers is out of scope, because one runs git inside the
canvas sandbox and the other on the host. `gateway_auth.py` stays in `litellm/`: it runs on 104, and
`rigcore` is a 109 package. The audit's other findings apply as rules:

- "narrow every `except`" is not part of a move commit. Each module gets it as a separate commit after
  its move.
- "why-comments short, history in task files" is the comment rule in section 7.

Step 34 does the audit's items 1, 2, 4 and 5 as `rigcore` modules.

## 7. Rules for parallel work after the split (text for the rig-change skill, installed by step 00)

**Module ownership.**
- Every change names the `rigcore` modules it edits, in its task file's frontmatter as
  `touches: [rigcore/merge/finish.py, …]` and in the brief given to a subagent.
- One agent per module at a time. Two agents may work the same day if their `touches:` lists do not
  intersect.
- The operator checks the intersection before dispatching. The installer enforces the same rule at
  deploy time: the per-module precheck refuses a module whose live md5 is not the parent's, because
  someone else's change to it is unfinished.

**A move is a move.**
- A commit that moves code changes no behaviour and renames nothing. It passes `rig/rigcore-move-check`.
- Fixes, renames, comment trims and `except` narrowing are separate commits.
- A comment-trim commit proves it changed no code: the AST with comments and docstrings stripped is equal
  before and after.

**Imports.**
- Import only downward, per the LAYERS table, and only modules, never names (`from rigcore import x as _x`).
- A new upward need means the function belongs lower down, or goes through a hook in `common.hooks`.
  A hook is added only with a line in the table in section 3.2.

**Size.**
- A module over 1,200 lines is a signal to split it. Over 2,000 lines, `test_rigcore_layers.py` fails
  unless the module is on its allow-list with a task id.
- A function over 150 lines gets a split task when it is next changed. The known giants are allow-listed:
  `handle` 1,242, `handle_callback` 664, `git_finish_branch` 539, `dispatch_task` 481, `events_loop` 480,
  `Handler` 676, `start_conversation` 295, `apply_conflict_patch` 256 and `maybe_auto_handover` 250.

**Comments.**
- A docstring says in five lines or fewer what the function does, and why it is not the obvious thing.
- An inline comment states a constraint in three lines or fewer, citing a task id or memory file when
  there is a history (`# why: rig-bridge-2026-09-28-… (card lock: bridge and goal-watch both write)`).
- Measurements, dates and "what went wrong" narratives go in the task file and the commit body. Existing
  essays are trimmed per module in comment-only commits after the move, never inside the move.

**Tests.**
- Stubs are set on the module that owns the name (`rigcore.canvas.oh_get`). After step 19 the forwarding
  shim is gone, and a stub set on `bridge` no longer reaches anything.
- A regression test that proves a fix fails on the pre-fix code uses `conftest.load_rigcore_at(ref)`,
  which extracts the package at that ref, rather than a `git show` of `bridge.py`.

**Deploy.**
- `rigcore` changes are deployed only by `devtools-stacks/rig-core/install --ref <sha on origin/main>`.
  Never hand-edit a module on 109.
- Patch scripts are for files outside the package.

## 8. review-server in detail

- **Pages (step 30).**
  - Each `PAGE_*` constant becomes `devtools-stacks/review-panel/pages/<name>.html`, installed to
    `/usr/local/share/review-panel/pages/`.
  - `pages.page(name)` reads the file, with an mtime cache, and `page_body()` fills in the same three
    markers. So a page-only change is a file install with no restart.
  - `gate_fields_missing()` reads `gateBits()` out of `pages/dash.html` instead of out of `PAGE_DASH`.
  - `test_review_server_i18n.py` also scans the page files.
  - The tier-2 loader points `PANEL_PAGES` at the repo's `pages/`, and tier 3 already points
    `PANEL_STATIC` at the real directory.
  - Moving the inline `<script>` blocks into `review-panel/js/*.js`, next to `panel.js`, is a later,
    optional step with node tests. It is not part of the move.
- **Shared rig logic (step 31).**
  - `render_outcome_section`, `_trim_note`, `outcome_tool_call`, `OUTCOME_TOOL`, `OUTCOME_TOOL_SPEC` and
    `_outcome_decls` are imported from `rigcore.outcome`. The `OUTCOME_COPY` block (~80 lines) is
    deleted.
  - `outcome_tool_drift()` becomes a test (`tests/test_outcome_tool_has_one_definition.py`) plus a
    constant `""` in the dispatch response, so the panel's JSON shape is kept.
  - `latinize` and `crlf_only_dirt` come from `rigcore.common.text` and `rigcore.git` (the pure predicate
    only).
  - The diverged pairs (`tag_fit`, `starting_instruction`, `known_projects`, `branch_state`, `cached`)
    are reconciled one per commit, as fixes with tests, not inside a move.
- **Area modules (steps 32-33).** They are listed in section 2, one area per commit.
  - The low-contention areas go first (dash, settings, providers, notices, mcp_demos, and hostgit, which
    replaces review-server's `common` area).
  - The high-contention areas follow (rooms, tasks, dispatch, close, and finally http).
  - `Handler` keeps its route table in one file; each route calls into its area module.
  - review-server becomes a ~40-line entry point with the same re-export and forwarding shim, so the
    tier-2 and tier-3 tests keep patching `rs.canvas`, `rs._tp_journalctl` and the rest until step 19's
    counterpart.
- **What stays on the host.** `move_task_file_committed`, `close_task_by_hand` and the host git I/O stay
  in `rigcore.panel.close` and `hostgit`. Only the text and the rules are shared with the bridge.
  - `merge_allowed` keeps being published into tags by the bridge (`publish_merge_gate`).
  - Letting the panel call `rigcore.merge.policy` directly would mean container-only I/O from the host.
    That is a possible later change, not part of this plan.

## 9. Risks and how the plan contains them

1. **Tests stay green while testing the wrong thing.**
   - The risks: a stub set on the bridge stops reaching the moved callers; module state leaks between
     tests, because a package is imported once while a single file was re-executed per test; the test
     count quietly drops.
   - Contained by:
     - the forwarding module and the `_legacy` dict binding;
     - qualified calls to the owning module;
     - `conftest` purging `rigcore*` from `sys.modules` before every `load_*`, so each test imports a
       fresh package with its own env;
     - a canary test per step that patches one moved function through the bridge and asserts that its
       moved caller sees the patch;
     - "same count as the parent" in every acceptance.
2. **A move that is not a pure move.**
   - The risks: name capture by a local variable; default arguments evaluated at import; a rebound
     global; a caller-name-based notice category; the text-level readers (`outcome_tool_drift`,
     goal-watch's `b.`).
   - Contained by:
     - `rigcore-move-check` (AST-equal, no renames);
     - the move tool's refusals;
     - the per-step list in section 4.2 of the couplings no call graph shows;
     - the before/after diff of `automerge_conditions()` on live rooms, plus a real room ending, in every
       step.
3. **A package deploy leaves the rig half on one version, or without a bridge.**
   - The risks: many files instead of one; three consumers with different lifetimes (the container
     restarts, goal-watch is a new process every five minutes, review-server is a host service); a
     missing mount means `bridge.py` cannot import `rigcore`, and no room is supervised.
   - Contained by:
     - step 00 ships the mount, the shim and the installer with **zero** moved code, so the mechanism is
       proven on its own;
     - release directories with an atomic symlink swap;
     - import checks before the swap in both interpreters (3.12 and 3.13);
     - goal-watch stopped during the swap;
     - per-module md5 in a MANIFEST;
     - one-command `--rollback`;
     - `oh-provision` installing the package before starting the stack.

Smaller risks:
- An in-flight feature collides with a move of the same module. The umbrella task already says to finish
  the in-flight room-behaviour work first, and during a move step the module is frozen under "one agent
  per module".
- The `_legacy` references are a temporary upward edge. They are counted, ratcheted, and deleted in
  step 18.

## Appendix: measured function-to-module assignment (bridge.py at origin/main)

Starting point for `moves.json`. Level, function count and lines as measured. Where a module is a
package (gate, merge, review, supervise, telegram), its step divides the names between the files named
in 3.1.

- **common** (36 fn, 442 lines): `use_backend`, `cur_backend`, `backend`, `is_canvas`, `api_base`, `oh_base`, `oh_key`, `log`, `_state_salvage`, `load_state`, `forget_key`, `_apply_tombstones`, `_merge_state`, `save_state`, `lang`, `set_lang`, `tr`, `clean_title`, `cached`, `cache_drop`, `_split_frontmatter`, `_parse_frontmatter`, `local_hm`, `trim_words`, `poll_now`, `rig_host_address`, `rig_url`, `latinize`, `strip_ansi`, `_trim_note`, `_hhmm`, `bkey`, `split_bkey`, `wake_poller`, `wake_watcher`, `_dashed`
- **canvas** (53 fn, 836 lines): `is_room_key`, `oh_headers`, `oh_patch`, `oh_get`, `oh_post`, `conversations`, `sb_message_count`, `resolve_agent_cid`, `orphan_conversations`, `all_conversations`, `find_conversation`, `project_shape`, `mcp_alive`, `body_unknown_keys`, `span_name`, `is_own_echo`, `send_message`, `events_target`, `_newer_than`, `fetch_events`, `canvas_sb`, `sandboxes`, `sb_get`, `sandbox_conversations`, `_sandbox_conversations_uncached`, `sandbox_events`, `message_text`, `collapse_tools`, `delta_text`, `think_only`, `tool_summary`, `event_thought`, `tasks_of_event`, `sandbox_for`, `sb_post`, `set_confirmation`, `respond_confirmation`, `conversation_status`, `_conversation_status_uncached`, `pending_action`, `_pending_action_uncached`, `clear_pending`, `McpSession`, `track_run`, `turn_seconds`, `sandbox_state`, `resume_sandbox`, `conversation_details`, `event_summary`, `agent_control`, `canvas_run`, `conversation_cost`, `_conversation_cost_uncached`
- **serverkit** (2 fn, 85 lines): `sk_parse`, `sk_call`
- **gateway** (5 fn, 91 lines): `spend_metadata`, `litellm_tiers`, `gateway_chat_completion`, `lane_missing`, `lane_in_router`
- **findings** (13 fn, 207 lines): `summary_only`, `clean_test_line`, `parse_state`, `_extract_json_object`, `parse_static_review`, `_normalize_finding_text`, `_finding_key`, `parse_arbiter_rulings`, `sev_key`, `verdict_by_rule`, `parse_findings`, `findings_text`, `strip_machine_blocks`
- **outcome** (step 05): `OUTCOME_TOOL`, `OUTCOME_TOOL_SPEC`, `outcome_tool_call`, `render_outcome_section`, `_trim_note` (the latter two leave merge and common here; both are byte-identical in review-server)
- **records** (62 fn, 881 lines): `_bindings_of`, `binding_tools`, `set_binding_tools`, `retire_gone_record`, `clear_gone_tally`, `sweep_gone_records`, `worktree_here`, `worktree_on_host`, `project_on_host`, `tree_leaf`, `tree_checkout`, `parent_working_dir`, `map_notes_state`, `remember_map_notes`, `published_facts`, `save_trajectory`, `_stage_cid`, `_stage`, `_set_stage`, `clear_stage`, `looks_like_plan`, `saved_plan_items`, `tasks_of_last_tracker`, `_tasks_of_last_tracker_uncached`, `binding_projects`, `set_binding_projects`, `binding_tier`, `set_binding_tier`, `decision_result`, `card_record_outcome`, `card_teardown_record`, `set_goal`, `write_row`, `tag_fit`, `tags_mirror`, `tags_recall`, `save_goal`, `remember_goal`, `recall_goal`, `bump_goal`, `plan_names`, `open_plan_items`, `task_root`, `row_projects`, `card_path`, `card_load`, `card_update`, `project_leaf`, `is_library_project`, `room_tree_id`, `project_policy_all`, `project_policy`, `goal_row_by_short`, `binding_key_for`, `binding`, `read_file`, `conv_working_dir`, `written_docs`, `plan_roots`, `plan_paths`, `checkbox_lines`, `task_list`
- **notify** (28 fn, 460 lines): `allowed_chats`, `telegram_off`, `gate_row`, `room_notice`, `room_say`, `tg_off_record`, `gate_severity`, `gate_settings`, `gate_quiet`, `gate_caller`, `gate_record`, `gate_destination`, `gate_held`, `gate_flush`, `_gate_flusher`, `notice_gate`, `room_topic_target`, `say`, `say_plain`, `card_seal`, `say2`, `other_bindings`, `say_kb`, `main_chat`, `say_all`, `conv_target`, `card_note`, `say_conv`
- **git** (50 fn, 1,041 lines): `worktree_rebase_to_local`, `_subdirs`, `_discover_projects`, `mentioned_projects`, `known_projects`, `tree_state`, `snapshot_tree`, `git_secrets_in_staged`, `hygiene_task_names_file`, `hygiene_project_overrides`, `hygiene_junk_lines`, `_hygiene_to_pathspec`, `junk_pathspecs`, `tree_dirty`, `git_commit_task`, `claims_dir`, `claim_of`, `claim_stale`, `claim_projects`, `release_claims`, `branch_name`, `base_branch_cmd`, `base_branch_name`, `is_project_root`, `switch_to_branch`, `git_start_branch`, `worktree_brief`, `warm_tree`, `branch_head`, `tree_teardown`, `conversation_projects`, `branch_state`, `attach_branch`, `branch_load`, `branch_is_empty`, `drop_empty_branch`, `detach_branch`, `task_branches`, `branch_summary`, `preview_stack_name`, `project_demo`, `merge_target`, `home_exists`, `task_home`, `worktree_healthy`, `task_repo`, `git_changes`, `git_commits`, `git_commit_changes`, `git_diff`
- **room** (21 fn, 256 lines): `conversation_gone`, `degenerate_answer`, `report_sandbox`, `reported_finish`, `mark_finish`, `inject`, `conversation_calls`, `wrote_files`, `last_agent_text`, `last_user_stamp`, `_last_user_stamp_uncached`, `_looks_failed`, `observation_text`, `stop_conversation`, `deliver_review`, `fatal_stop`, `push_goal`, `resume_or_push`, `last_error_detail`, `condense_now`, `conversation_model`
- **dispatch** (20 fn, 705 lines): `_profile_for`, `pick_profile`, `canvas_agent_definitions`, `starting_instruction`, `canvas_agent_settings`, `canvas_hooks`, `canvas_working_dir`, `push_secrets`, `canvas_secrets`, `mcp_tools_missing`, `settings_mcp_servers`, `active_tasks`, `slot_free`, `queue_task`, `projects_taken`, `start_conversation`, `profiles`, `room_key_for`, `switch_profile`, `project_busy`
- **gate** (37 fn, 1,172 lines): `hygiene_scan_project`, `hygiene_summary_line`, `hygiene_findings_text`, `hygiene_card_publish`, `hygiene_check`, `hygiene_gate`, `hygiene_auto_fix`, `looks_red`, `run_scope`, `failed_test_file_count`, `_with_failed_file_note`, `summary_line`, `prep_brief`, `gate_run`, `note_test_result`, `run_still_valid`, `component_summary`, `changed_file_paths`, `changed_code_file_paths`, `_validate_fail_lines`, `_validate_refused_lines`, `_fail_key`, `_validate_new_errors_only`, `validate_card_publish`, `validate_gate_run`, `validate_gate`, `lint_card_publish`, `lint_gate_run`, `autofix_card_publish`, `autofix_gate_run`, `package_roots`, `nearest_package_root`, `split_workspace_sections`, `verdict_for_touched_packages`, `component_gate_fallback`, `component_gate_run`, `maybe_regate_stale_run`
- **lanes** (17 fn, 297 lines): `stronger_tier`, `budget_state`, `budget_watch`, `tier_chain`, `next_tier_link`, `recovery_budget`, `lane_of_error`, `lane_now`, `_lane_wait`, `_save_lane_wait`, `_clear_lane_wait`, `reap_stale_lane_waits`, `_lane_backoff`, `wait_for_lane`, `switch_and_verify`, `_tier_pattern`, `auto_tier`
- **preview** (12 fn, 247 lines): `card_refresh`, `preview_merge_check`, `_preview_set`, `card_build_preview`, `card_drop_preview`, `card_preview_expired`, `preview_again`, `preview_result`, `preview_expired`, `preview_plan`, `preview_line`, `build_error_lines`
- **merge** (41 fn, 1,961 lines): `merge_tree_clean`, `automerge_runaway_cap`, `automerge_diff_check`, `automerge_key_shape_check`, `automerge_daily_path`, `automerge_daily_count`, `automerge_capped`, `automerge_bump`, `automerge_conditions`, `merge_allowed`, `publish_merge_gate`, `merge_failure_text`, `readable_subject`, `crlf_only_dirt`, `owner_real_dirt`, `owner_merge_overlap`, `_crlf_sh_quote`, `_target_dirs_for_paths`, `unwritable_target_dirs`, `_identical_untracked_paths`, `_salvage_identical_untracked`, `_cleanup_failed_ff`, `_task_file_slug_for`, `render_outcome_section`, `_task_close_move_commands`, `sibling_attempts`, `supersede_sibling_attempts`, `generated_paths_for`, `git_finish_branch`, `diff_is_docs_only`, `conflict_context`, `conflict_dispatch_key`, `dispatch_conflict_resolver`, `conflict_tool_call`, `conflict_resolver_verdict`, `conflict_resolver_patch`, `retire_conflict_resolver`, `say_conflict_card`, `collect_conflict_resolutions`, `_cleanup_merged_branch`, `apply_conflict_patch`
- **cards** (11 fn, 328 lines): `card_facts`, `card_actions`, `run_state_line`, `card_footer`, `send_card`, `card_resolved`, `card_answered`, `card_merge_note`, `_card_work`, `drive_cards`, `say_verdict`
- **review** (58 fn, 1,795 lines): `is_reviewer`, `live_reviewer_conversations`, `review_text`, `findings_task`, `removed_not_replaced`, `code_hunks`, `diff_smells`, `reviewer_alive`, `reviewers_of`, `review_refused`, `start_reviewer`, `reviewer_stuck`, `outcome_tool_call`, `say_outcome`, `capture_outcome`, `publish_findings`, `review_tool_call`, `verdict_nudge_once`, `reviewer_verdict`, `review_card_key`, `follow_reviewers`, `review_fix_note`, `auto_fix_round`, `recommended_attempt_cids`, `stale_changes_candidates`, `sweep_stale_changes_verdicts`, `maybe_sweep_stale_changes_verdicts`, `gave_up_early`, `continue_gave_up_early`, `sweep_gave_up_early`, `maybe_sweep_gave_up_early`, `sweep_stale_runs`, `maybe_sweep_stale_runs`, `model_family`, `lane_model_family`, `lane_available`, `next_review_lane`, `implementer_family_for`, `_bundle_task_file_text`, `_branch_diff_and_files`, `_bundle_touched_files`, `build_review_bundle`, `run_static_review`, `repeated_disputed_findings`, `apply_arbiter_rulings`, `build_arbiter_prompt`, `arbiter_daily_path`, `arbiter_daily_count`, `arbiter_card_publish`, `maybe_run_arbiter`, `escalation_lane`, `preview_build_failed`, `escalate_implementer`, `land_review_round`, `collect_reviewer_verdicts`, `retire_reviewer`, `reviewer_watchdog`, `review_minors`
- **handover** (17 fn, 593 lines): `tier_ladder`, `kick_watchdog`, `wall_reached`, `resume_hopeless`, `waits_for_person`, `second_ceiling_reached`, `release_task_worktree`, `branch_task_id`, `backfill_task_from_branch`, `abandon_heir`, `maybe_auto_handover`, `looks_like_refusal`, `refusal_streak`, `_refusal_guard_state`, `_save_refusal_guard`, `_clear_refusal_guard`, `refusal_streak_recover`
- **supervise** (64 fn, 1,553 lines): `repeated_action`, `event_age`, `stuck_nudges`, `record_nudge`, `note_progress`, `_lone_read`, `batching_hint`, `announced_and_stopped`, `interrupted_by_infra`, `last_user_instruction`, `looks_like_new_task`, `turn_tokens`, `condense_for_new_task`, `_edited_paths`, `_called_tool`, `nudge_stale_build`, `nudge_missing_tests`, `average_step`, `_average_step_uncached`, `ask_agent`, `nudge_silent_finish`, `nudge_heavy_context`, `nudge_project_notes`, `handoff_ready`, `rereading`, `remember_instruction`, `goal_after_condense`, `nudge_announced`, `tool_validation_errors`, `escalate_broken_tools`, `own_prose`, `letter_script`, `script_profile`, `prose_script`, `foreign_to`, `remember_user_prose`, `user_script`, `user_prose_sample`, `nudge_language`, `hint_due`, `hint_spent`, `push_unfinished`, `loop_evidence`, `loop_advice`, `stuck_recover`, `_commit_guard_state`, `_save_commit_guard`, `_clear_commit_guard`, `commit_progress_recover`, `_stall_state`, `_save_stall_state`, `_clear_stall_state`, `room_silence`, `stall_say`, `revive_room`, `stall_watch`, `reviewer_watch`, `report_finished`, `call_leaked`, `nudge_lost_call`, `maybe_redrive_goal`, `recover_conversation`, `host_line`, `host_watch`
- **decide** (9 fn, 684 lines): `merge_unblock`, `auto_merge_pass`, `card_act`, `card_merge`, `take_reviews`, `resend_card`, `merge_ask_key`, `ask_merge`, `maybe_offer_merge`
- **telegram** (106 fn, 4,173 lines): `pairing_open`, `allowed_users`, `actor_id`, `callback_is_open`, `command_is_privileged`, `actor_may`, `migrate_chat`, `_tg_pace`, `tg`, `strip_inline_md`, `tables_to_blocks`, `split_tables`, `send_rich_table`, `md_to_html`, `clean_markup`, `md_to_html_table_fallback`, `stream_apply`, `tools_state`, `tools_save`, `tools_forget`, `tools_apply`, `progress_body`, `tasks_view`, `tasks_apply`, `progress_apply`, `tools_clear`, `stream_expire`, `stream_finish`, `render`, `topic_name`, `is_forum`, `can_manage_topics`, `topic_label`, `set_topic_label`, `create_topic`, `rename_topic`, `ensure_topic`, `topic_alive`, `revive_topic`, `topic_for_conversation`, `idle_topics`, `prune_dead_topics`, `bound_conversations`, `set_commands`, `pick_offered`, `clear_pick`, `project_picker`, `awaiting`, `set_awaiting`, `offer_confirmation`, `send_document`, `send_file_to_chat`, `_image_payloads`, `shot_seen_persist`, `shot_remember`, `relay_screenshots`, `outbox_has_files`, `outbox_target`, `outbox_caption`, `drain_outbox`, `save_incoming`, `send_photo`, `browser_shot`, `tg_file`, `transcribe`, `last_sentence`, `is_yesno_question`, `either_or_options`, `extract_options`, `wants_multi`, `kb_multi`, `ask_state`, `ask_save`, `ask_tool_call`, `offer_asked`, `kb_options`, `ask_due`, `ask_deadlines`, `clear_ask`, `offer_answer`, `_known_projects_hint`, `project_prefix`, `retry_offered`, `clear_retry`, `kb_retry`, `last_user_text`, `rig_check_now`, `start_rig_check`, `kb_actions`, `kb_profiles`, `kb_confirm`, `arm_conversation`, `bind_recap`, `prune_duplicate_bindings`, `bind`, `unbind`, `_trail_block`, `history_lines`, `dump_history`, `handle`, `handle_callback`, `telegram_loop`, `bound_conversation_ids`, `announce_orphans`, `_merge_binding_fields`, `_buried_keys`
- **loop** (10 fn, 833 lines): `_room_ts`, `_room_age`, `adopt_rooms`, `supervised_rooms`, `poll_backoff`, `refresh_state`, `hook_touch`, `hook_server`, `events_loop`, `main`
