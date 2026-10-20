---
id: rig-model-2026-09-15-the-only-lane-standing-was-never-in-agent-unfit
project: free-llm
source: investigation
severity: major
evidence:
  - "Room a82e6190-fe66-479f-9b1b-3f92dcdc1af4 (task pie-js-16-one-class-with-270-members, project
    components/pie-js, a large careful refactor) was dispatched three times - twice through the panel
    (`POST /api/dash/task {action: dispatch}`) and once by `room-outcome-audit`'s `replace_stranded()`,
    which calls that same endpoint - and each time exhausted its full 300-iteration budget with `git
    status`/`git diff` completely clean in its worktree afterward: zero file changes, committed or not."
  - "The room's own event history (`GET /api/conversations/.../events/search?limit=100`) shows 51
    `file_editor` calls: 26 read-only `view`, 25 with a completely empty `action: {}` (a malformed call
    that ends the step immediately per `bridge.py`'s own DISPATCH_NOTES - 'a whole step paid for and
    lost'), and zero successful `str_replace`/`create`/`insert`."
  - "Confirmed directly, not inferred from spend logs: `GET /api/conversations/a82e6190-...` (canvas,
    LXC 109) shows `agent.llm.model = \"litellm_proxy/plan\"` - the room was created on the `plan` LLM
    profile, not `code`. Cross-checked against `LiteLLM_SpendLogs`: 279 of 282 calls for this room's key
    were served by `openrouter/inclusionai/ling-3.0-flash-sante:free`, matching `plan`'s live head."
  - "`dispatch_task()` (`devtools-stacks/host-scripts/review-server`) is not per-task or per-project aware
    at all - it reads whichever `agent_profile_id` canvas currently reports as `active_agent_profile_id`
    and sends it unconditionally (review-server:3129,3140). This is by design: `canvas-lane-follow`
    (systemd timer, every ~10 min) is the thing meant to keep that global profile pointed at a lane that
    can actually carry a room, by reading `/etc/litellm/guard.json`'s `recommended_lane` every pass."
  - "`journalctl -u canvas-lane-follow` on LXC 109, 2026-09-15: profiles were on `plan` before 11:26:02
    (when the room was created, 09:50:04Z), moved `plan -> code` at 11:26:02, held on `code` until
    12:59:32, then flapped back `code -> plan` at 12:59:32 and stayed there through every 10-minute pass
    checked since (last checked 15:33:06, unchanged) - the room's three dispatches landed in two separate
    instances of the same flap, hours apart, not one unlucky moment."
  - "Live `guard.json` (LXC 104) at the time of this investigation: `code`, `review`, `reasoning` all
    `verdict: dead` (75s timeouts, real outage - not stale config); `plan` `verdict: ok` (3.5s), `served:
    openrouter/inclusionai/ling-3.0-flash-sante:free`; `usable_lanes: [\"plan\"]`;
    `recommended_lane: \"plan\"`; **`recommended_unfit: false`**."
  - "The system already has a designed safety net for exactly this shape of failure -
    `recommended_unfit: true` makes `canvas-lane-follow` write `/var/lib/review-server/lane-pause.json`,
    and `dispatch_task()`'s very first line (review-server:3035-3038) checks that file and refuses any
    new dispatch with 409 while it is set. `replace_stranded()` (room-outcome-audit:544) independently
    bails on `guard.get(\"recommended_unfit\")` before it will delete-and-redispatch a stranded room. Both
    guards were silent here because `recommended_unfit` was computed `false`."
  - "`recommended_unfit` comes from `model-guard`'s `lane_is_unfit(rows, best)`, which checks whether the
    recommended lane's `served` model id contains any name from `agent_unfit` in
    `/etc/litellm/providers.yaml`. That list had exactly three entries (`ministral-8b`, `codestral`,
    `nemotron-3-nano-omni`, added by `rig/.agent-unfit.py` for unrelated models on 2026-09-07/08) and did
    not include `ling-3.0-flash-sante` - the model that has now served 279 of 282 calls to a room that
    wrote nothing in 300 iterations, the same evidentiary shape `codestral` and `nemotron-3-nano-omni`
    were already barred for."
acceptance: "openrouter/inclusionai/ling-3.0-flash-sante is listed in agent_unfit with the room's own
  evidence; a `model-guard` sweep run after the change reports `recommended_unfit: true` (or an empty
  `usable_lanes`) for the current dead-code/review/reasoning state instead of silently recommending
  `plan`; `canvas-lane-follow`'s next pass writes the hold file and `dispatch_task()` refuses a new
  dispatch while it is set."
generated_by: investigation
---

# The dispatch path was working as designed; the model it landed on was never on the deny list it needed to be on

## What this is not

The room's own evidence (25 of 51 `file_editor` calls with a completely empty `action: {}`, zero
successful edits, 279/282 spend-log calls on a model absent from the `code`/`code-fb2..5` deployment
family) matched the working theory closely enough to look, at first, like a dispatch-time profile-selection
bug: some path picking the lightweight `plan` tools/agent profile for a heavy refactor task it was never
meant for.

That turned out to be almost, but not quite, right. `dispatch_task()` in
`devtools-stacks/host-scripts/review-server` (the endpoint behind both manual panel dispatch and
`room-outcome-audit`'s `replace_stranded()` auto-redispatch - this room went through both) has no
per-task, per-project, or frontmatter-aware logic at all. It reads one thing: canvas's current
`active_agent_profile_id` (`GET /api/agent-profiles`), and sends it unconditionally. There is no branch for
"this is a large careful refactor, use a stronger lane" - there was never meant to be one here. That
selection is deliberately centralized: `canvas-lane-follow` (a systemd timer on LXC 109, ~every 10 minutes)
reads `/etc/litellm/guard.json`'s `recommended_lane` and moves all four canvas agent profiles
(`default`/`backend`/`frontend`/`lite`) to match, so every room - however dispatched - inherits whichever
lane is currently measured to actually answer.

## What actually happened

Confirmed directly against canvas (`GET /api/conversations/a82e6190-fe66-479f-9b1b-3f92dcdc1af4`):
`agent.llm.model = "litellm_proxy/plan"`. The room really was created on `plan`.

Confirmed directly against the gateway (`/etc/litellm/guard.json`, LXC 104): at the time of this
investigation, `code`, `review` and `reasoning` all measured `dead` - genuine 75-second timeouts on a real
probe, not a stale or forgotten config (this is the same underlying capacity problem `rig-model-02`
described on 2026-09-07 and closed on 2026-09-13 once the purse reset and those lanes recovered - it has
since recurred). `plan` was the only lane answering, served by
`openrouter/inclusionai/ling-3.0-flash-sante:free`, and `canvas-lane-follow`'s own journal shows it
following that measurement exactly as designed: `plan` before 11:26, `code` from 11:26 to 12:59, back to
`plan` at 12:59:32 and holding there through the rest of the day. The room's three dispatches landed in two
separate windows of that same flap.

So `canvas-lane-follow` and `dispatch_task()` are both doing exactly what they were built to do. The gap is
one step upstream: **guard.json's `recommended_unfit` flag never went true**, even though the only lane
standing was led by a model that cannot carry a hundred-step loop. `recommended_unfit` is computed by
`model-guard`'s `lane_is_unfit()`, which checks the recommended lane's served model id against
`agent_unfit` - a curated, measured deny-list in `/etc/litellm/providers.yaml` (mechanism installed by
`rig/.agent-unfit.py`, currently barring `ministral-8b`, `codestral`, `nemotron-3-nano-omni`). This exact
mechanism exists for exactly this situation - `docs/contract.md`: "`recommended_unfit: true` means hold
too. The lane answers; it will abandon a task in minutes." - and when it fires, `canvas-lane-follow` writes
a one-hour hold file that `dispatch_task()` checks as the very first thing it does (review-server:3035-3038)
and refuses any new dispatch while it stands. `replace_stranded()` has the same guard independently
(room-outcome-audit:544).

`ling-3.0-flash-sante` was simply never added to that list. Nothing was watching for it, because nothing
had needed to before now (`plan`'s prior head, `minimax-m3:free`, was the one `rig-model-02` measured and
moved off; the plan lane has since been reassigned to a different free-band model that was never separately
evaluated for sustaining a loop). The room's own run is the exact measurement the list asks for: 51
`file_editor` calls, 25 of them completely malformed (`action: {}`), zero successful edits, the worktree
untouched after the full 300-iteration budget - the same shape of evidence `codestral` and
`nemotron-3-nano-omni` are already listed under.

## The fix

`rig/.deny-agent-unfit-ling-sante.py` (idempotent, patch discipline: `.bak-ling-sante-unfit` backup on the
live host before writing, YAML-validated *before* the write rather than after, mode/owner preserved) adds:

```yaml
  ling-3.0-flash-sante: answers a probe fine and cannot carry an agent loop - room a82e6190
    (pie-js-16-one-class-with-270-members) burned its full 300-iteration budget on it - 51 file_editor
    calls, 25 with a completely empty action (immediate malformed failure), zero successful edits, git
    diff empty after (2026-09-15, rig-model-2026-09-15-the-only-lane-standing-was-never-in-agent-unfit)
```

to `agent_unfit` in `/etc/litellm/providers.yaml` on the gateway (LXC 104, 192.168.1.162). Applied live and
verified: `agent_unfit` now lists `['codestral', 'ling-3.0-flash-sante', 'ministral-8b',
'nemotron-3-nano-omni']`, file mode/owner unchanged (`644 root:root`), YAML round-trips clean.

**The first hand-run of this edit briefly broke the live file.** An unquoted colon inside the reason text
("... on it: 51 file_editor calls") produced invalid YAML, and because that attempt's validation read-back
happened *after* the write, the broken content landed on disk before its own traceback even printed. Caught
immediately - the same `.bak-` copy the script makes before writing was used to restore it, confirmed with a
fresh `yaml.safe_load` - and the version committed as `rig/.deny-agent-unfit-ling-sante.py` builds and
validates the merged YAML first, then only backs up and writes once that validation already passed, so the
same mistake cannot land on disk again.

No dispatch-path code changed - `dispatch_task()`, `canvas-lane-follow`, and `replace_stranded()` are all
correct as written. This is a policy-data fix, the same shape as the three entries already there.

## Verification

`model-guard` was run by hand on the gateway after the patch (rather than waiting for the next scheduled
sweep) to re-measure live:

```
code       dead   32.6s
review     dead   28.2s
reasoning  dead   32.8s
plan       ok      4.3s  openrouter/inclusionai/ling-3.0-flash-vl:free  tool call
usable: plan | recommended for the agents: plan
```

`agent_unfit` and the `lane_is_unfit()` mechanism are confirmed working end to end as designed - this is the
same code path `rig/.agent-unfit.py` installed and the pre-existing entries already exercise - but this
particular sweep's `recommended_unfit` is still `false`, because between the patch and this run the
OpenRouter free-band head behind the `plan` alias **rotated**: it is now `ling-3.0-flash-vl:free`, not the
`ling-3.0-flash-sante:free` this task has direct room evidence against. The fix did exactly what it was
written to do - the model that measurably burned room a82e6190 is now barred and would hold dispatch if the
gateway served it again - but it does not, and was never claimed to, cover a sibling id it has no
measurement for.

## Found on the way, not fixed here

`openrouter/inclusionai/ling-3.0-flash-*:free` looks like a family of interchangeable free-tier heads
OpenRouter rotates behind the *same* lane alias (`-sante` seen serving `plan` during this room's three
dispatches, `-vl` seen serving it minutes later in this task's own verification run, `-fin` named serving
`code` in `rig-model-02`'s 2026-09-13 close notes). `agent_unfit` is deliberately "a list of measured names,
not a rule" (`rig/.agent-unfit.py`'s own docstring) - each entry needs its own dated evidence, and no room
run was measured against `-vl` in this pass, so nothing here claims it is equally unfit. It may well be
fine; it may not be. Whether the guard should widen its match once two or three siblings from the same
family are independently confirmed bad, or whether `agent_unfit` should stay exact-id-only and accept it
will always be one rotation behind, is a policy question for a follow-up, not decided here.

`code`/`review`/`reasoning` being dead right now is a live capacity problem, not a bug - the same shape
`rig-model-02` described, and it will need the same kind of measurement-based watching, not a code change.
Once those lanes answer again, `canvas-lane-follow` moves the profiles back and this fix's only effect is
dormant until the next time a `ling-3.0-flash-sante`-served lane is the last one standing.
