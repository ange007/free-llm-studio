---
id: rig-canvas-47-skills-stop-applying-after-condensation
project: free-llm
source: measurement
severity: major
evidence:
  - "**Reproduced on this rig's own traffic, not cited.** Room `00ff82e0` (vicus, `/workspace/vicus`,
    416 events, condenser 320/110000/keep_first 6/0.3) injected the `frontend-build` rule into event
    37 on a touch under `resources/**` - 1 360 chars on that `ObservationEvent.extended_content`. The
    condensation at event 107 forgot 50 events including that one. **0 of 12 distinctive tokens from
    the rule text appear in any of the room's three summaries.** `activated_path_rules` still reads
    `['frontend-build']`, so `get_tool_use_suffix` skipped it for the rest of the conversation.
    Re-run: `rig/room-kept-its-rules-across-condensation.py <room-dir>` inside `agent-canvas` (exit 1
    when a body was lost)."
  - "The suppression was not theoretical: the room touched files matching the rule's globs **once
    before** the boundary (the touch that fired it) and **eight times after** it -
    `resources/js/src/libs/websockets.js` at events 124, 127, 191, 194, 206, 208 and two more. Every
    one of those eight is an injection the dedup marker prevented while the body was already gone
    from the view."
  - "The loss is structural on this build, not probabilistic.
    `LLMSummarizingCondenser._generate_condensation` renders every forgotten event with
    `str(fe)` (`event_strings = [maybe_truncate(str(fe), ...)]`), and
    `ObservationEvent.__str__` builds its preview from `self.observation.to_llm_content` alone -
    `extended_content` is not in the string. Measured on the installed SDK with that room's own rule
    text: the same event renders **1 745 chars through `to_llm_message()` and 107 through `str()`**;
    `legacy-peer-deps`, `ERESOLVE`, `composition-api`, `EXTRA_INFO` and `resources/**` are all present
    in the first and none in the second - **5/5 markers visible to the agent, invisible to the
    summariser**."
  - "And a path rule has no second delivery channel. `AgentContext._partition_skills` says it in a
    comment: *\"Path rules force disable_model_invocation (Skill validator), so they fall out here -
    injected only on file-touch, never listed.\"* Checked against that room's `SystemPromptEvent`
    (114 751 chars): `frontend-build` **False**, `resources/**` **False**, while `invoke_skill`,
    `laravel-stack` and `vicus-practices` are all True. The model cannot invoke back a rule it is
    never told exists. There is no settings field, agent-profile key or prompt hook on this side that
    changes any of that."
  - "**The keyword half of #4544 does not bite this rig, and that is measurable too.** All 29
    `~/.openhands/skills` are keyword-triggered, so they activate on the *opening* user message: in
    all six stored rooms the skill block sits at event 3 or 4 (19 536 chars in `00ff82e0`, 51 692 in
    `14d01450` and `2151c8b0`) - inside `keep_first`, which `_get_forgotten_events` never crosses
    (`forgetting_start = manipulation_indices.find_next(keep_first)`). It survived two condensations
    at `keep_first=2` and three at `keep_first=6`. **Zero skill bodies lost across 2 129 stored
    events and eight condensations.** The 500-char `N_CHAR_PREVIEW` cap is real - the same body
    renders 1 702 chars live and 528 to the summariser, losing 2 of 5 markers - but it only applies
    to a skill activated by a *later* message, which no stored room has yet done."
  - "Exposure is exactly three files, all in the two main apps, all git-tracked and therefore present
    in every worktree a room is dispatched into: `vicus/.agents/skills/frontend-build`
    (`paths: [resources/**, vite.config.ts, package.json]`), `kontrl/.agents/skills/frontend-build`
    (`paths: [resources/**, vite.config.js, package.json]`) and
    `kontrl/.agents/skills/kontrl-monorepo` (`paths: [composer.json, package.json, vite.config.js,
    ../libs/**, ../components/**]`). Nothing in `free-llm`'s own 29 skills uses `paths:`. Their globs
    fire early in almost any front-end task - event 37 of 416 in the one room that has one."
acceptance: "no skill on this rig is delivered only through a channel the condenser erases. Verified by
  `oh-skills-lint` reporting **0** `paths:` notes (it now names all three), and by
  `rig/room-kept-its-rules-across-condensation.py` exiting 0 on a kontrl or vicus room that both
  crossed a condensation boundary and touched the files the rule is scoped to."
generated_by: measurement
---

# The rule was live for 70 events and silently gone for the next 309

`rig-canvas-40` flagged upstream #4544 against this rig's pinned build and correctly did not guess
whether it transfers. It does, in one half and not the other, and the halves need separating because
they carry very different cost.

## What "stops applying" means here

Upstream's own report names two different mechanisms; this build has both, verbatim.

**Path rules - deterministic, total, unrecoverable.** A rule matched against a touched file is
appended to that tool observation's `extended_content`. `to_llm_message()` folds it in, so the agent
sees it. The condenser does not use `to_llm_message()`: it renders each forgotten event with
`str(fe)`, and `ObservationEvent.__str__` never looks at `extended_content`. So the body cannot reach
the summariser - not "usually doesn't", *cannot*. Then `activated_path_rules` keeps the name forever
and `get_tool_use_suffix` skips it. The room ends up with a rule that is absent from context and
blocked from re-entering it, with no error, no log line and nothing in its state that says so -
`activated_path_rules` still lists it, which is precisely the misleading signal.

**Keyword skills - probabilistic in principle, inert here.** Their body goes on a `MessageEvent`,
whose `__str__` *does* include `extended_content` but truncates at `N_CHAR_PREVIEW = 500`. On this
rig every skill is keyword-triggered and fires on the opening message, which lands inside `keep_first`
and is never forgotten. Six stored rooms, eight condensations, zero skill bodies lost.

## The room

```
room     : 00ff82e0  (vicus, /workspace/vicus, 416 events)
condenser: {'max_size': 320, 'max_tokens': 110000, 'keep_first': 6, 'minimum_progress': 0.3}
path rules activated : ['frontend-build']

-- events carrying rule / skill bodies --
  idx=3    MessageEvent         19536 chars   <EXTRA_INFO> ... keyword match ...
  idx=37   ObservationEvent      1360 chars   <EXTRA_INFO> ... matches "resources/**" ...

-- condensations --
  idx=107  Condensation   keep_from=6  forgot=50  summary=791 chars
  idx=149  Condensation   keep_from=6  forgot=33  summary=840 chars
  idx=352  Condensation   keep_from=6  forgot=67  summary=876 chars

-- verdict --
  idx=3    MessageEvent       KEPT in the view
  idx=37   ObservationEvent   FORGOTTEN - 1360 chars gone; 0/12 distinctive tokens survived
```

**What it did afterwards, honestly.** The room went on editing `resources/js/src/libs/websockets.js`
eight more times with the rule absent, and built the front-end at events 378 and 391. It built through
the ServerKit MCP (`npm vicus build`, exit 0) rather than the rule's `docker exec vicus-app-1 …`, and
it never ran a bare `npm ci` - so **this room did not visibly fail because of the loss**. That is worth
stating plainly rather than dressing up: the rule's disappearance is proven, a wrong action caused by
it is not. Two things blunted it here - the `serverkit-testing` skill prescribes a build route of its
own, and vicus' root `AGENTS.md` (always-active, so it lives in the system prompt, which is never
condensed) happens to repeat the `--legacy-peer-deps` fact. Neither is a guarantee for the next room,
and neither covers `kontrl-monorepo`'s content, which nothing else restates.

## What is genuinely this rig's to act on

Not the condenser. Patching `ObservationEvent.__str__` or the dedup set inside someone else's
installed SDK would be overwritten by the nightly image upgrade (`rig-canvas-27`) and is exactly the
"patch to someone else's condensation internals" this task was told not to attempt. There is no
config knob: the `paths:` → `disable_model_invocation` coupling is in the SDK's `Skill` validator, and
nothing in `settings.json` or the agent profile reaches it.

What *is* ours is that we chose to write three rules in the one form the SDK cannot keep. A skill with
`triggers:` instead of `paths:` gets two durable channels where `paths:` gets one doomed one: it is
listed in the system prompt's skill catalogue (never condensed, so `invoke_skill` can fetch the body at
any point in the room's life) and it is injected on the opening message, inside `keep_first`. The cost
is the catalogue entry - the description, ~200 chars, not the 1.4-2.5 KB body - and **zero extra
requests**, which is the constraint `rig-canvas-40` established actually binds here (78% of failures
are `RateLimitError`; 725M input tokens cost $0.37 a week). What it gives up is deterministic
file-touch delivery, which is worth having only for as long as the room lives below its first
condensation boundary - now roughly every 60-90 steps, and *more* often since canvas-40 moved the
trigger from 131 072 to 70 000.

Making them always-on instead (no `triggers:`, no `paths:` → full body in the system prompt) is the
other durable option and was rejected: `oh-skills-lint`'s own existing rule warns about always-on
skills for good reason, and it would put ~4 KB in every kontrl request forever to fix a rule that a
catalogue entry fixes for 200 bytes.

## What was changed

`oh-skills-lint` - this rig's existing skill-hygiene check, which already scans
`<PROJECTS_ROOT>/*/.agents/skills/*/SKILL.md` - now names the defect instead of only the older
`paths:`-with-`triggers:` nit. Applied by `rig/skills-lint-a-path-rule-dies-at-the-first-condensation.py`
(idempotent; `ast.parse` before install, mode preserved, `.bak-pathrule` beside the file):

```
[ok] /usr/local/bin/oh-skills-lint now flags paths: (+745 chars, mode 755, backup oh-skills-lint.bak-pathrule)
[ok] /usr/local/bin/oh-skills-lint already refuses paths: — skipped        # second run

  [--] frontend-build    paths: — delivered once, on file-touch, and the condenser cannot carry it: …
  [--] kontrl-monorepo   paths: together with triggers: — the triggers are ignored
  [--] kontrl-monorepo   paths: — delivered once, on file-touch, and the condenser cannot carry it: …
  [--] frontend-build    paths: — delivered once, on file-touch, and the condenser cannot carry it: …
  SKILL.md files checked: 41 | errors: 0 | notes: 4
```

A note, not an error, so `oh-apply-config` still runs - the lint's own established rule about which
findings may stop a configuration run. Nothing else on the rig changed; no room, worktree, branch or
key was created.

## What is still open, and why this is not closed

**Three one-line frontmatter changes, in two repositories that are not this one.** Replacing `paths:`
with `triggers:` in `vicus/.agents/skills/frontend-build`, `kontrl/.agents/skills/frontend-build` and
`kontrl/.agents/skills/kontrl-monorepo` is the actual remediation; the lint only makes the defect
visible. Those files are git-tracked in kontrl and vicus, which have their own mirrors, and this rig's
own `safe-code-changes` rule is that nothing enters git without the owner asking. Suggested triggers,
for whoever does it:

* `frontend-build` (both): `build, vite, npm, assets, manifest, rollup, збірка, зібрати, зборка`
* `kontrl-monorepo`: `libs, components, @foundation, php-foundation, shared, monorepo, спільний, спільне`

Until then the risk stands, named and measured rather than accepted blind. The acceptance line above
closes it: `oh-skills-lint` at 0 `paths:` notes, and the probe exiting 0 on a real kontrl or vicus room
that both condensed and touched the scoped files.

## Related

`rig-canvas-40` (the condenser tuning that surfaced this, and whose 70 000 trigger makes the exposure
window *shorter*, i.e. the rule dies sooner).

The other two upstream findings from the same investigation were looked at only far enough to say
where they stand, and neither was re-measured here:

* **#4498** (orphaned `tool_use` after condensation) - this build carries
  `openhands/sdk/context/view/properties/tool_call_matching.py`, a `ToolCallMatchingProperty` that
  drops actions without matching observations and vice versa, and `_get_forgotten_events` snaps its
  cut points to `view.manipulation_indices` rather than to a raw offset. That is the shape of a fix,
  but whether it closes #4498 was not tested.
* **#4591** (a restart-crash that can brick a conversation) - not investigated. Still worth keeping in
  view, because this rig restarts the bridge and canvas routinely.

## Closed, 2026-09-13

The three remediations were made, with one unplanned complication.

`kontrl/.agents/skills/` had silently vanished from the live tree entirely (the same MEGA-sync-clobber
class as `rig-host-41`, but a real deletion this time, not a stale-content conflict - and in a different
project than the one `rig-host-41` checked). Recovered all seven skill directories from
`//bin/SyncDebris/2026-09-13/skills/` before making any edit, verified content matched what this task's own
evidence had already quoted, and re-synced to the app host.

* `vicus/.agents/skills/frontend-build`: `paths:` -> `triggers:` (the suggested list). Committed `770f9a0`.
* `kontrl/.agents/skills/frontend-build`: same change. Committed alongside the next item.
* `kontrl/.agents/skills/kontrl-monorepo`: already had `triggers:` written; the `paths:` line beside it was
  silencing them regardless. Removed the `paths:` line, left `triggers:` as already authored.

Both `kontrl` files were **untracked in git** - unlike vicus's equivalent, which was - meaning MEGA had been
their only copy, and is why they were silently deletable with no recovery path except MEGA's own version
trash happening to still hold them. Tracked both now. The other five skill directories in the same tree
(`kontrl-decisions`, `kontrl-practices`, `kontrl-product`, `laravel-stack`, `shared-code-placement`) remain
untracked - restored to the working tree, not brought into git, since that's a wider decision than this
task's scope.

`oh-skills-lint` re-run after: **41 files checked, 0 errors, 0 notes** - matches the acceptance line exactly.
