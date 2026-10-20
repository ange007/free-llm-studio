---
id: rig-canvas-48-a-profile-started-room-gets-no-language-directive
project: free-llm
source: measurement
severity: major
depends_on: [rig-canvas-40-the-condenser-is-tuned-on-a-layer-no-room-reads]
evidence:
  - "it is not only the GUI. `rig-canvas-40` left this as *\"a conversation started from the canvas GUI
    gets the bare seed\"* and judged bridge-dispatched rooms safe. The **panel** is the third path and it
    is not safe: `review-server.dispatch_task()` (line 1586) builds a create body of `workspace`,
    `initial_message`, `agent_profile_id`, `max_iterations`, `stuck_detection`, `autotitle`, `worktree`,
    `tags` — and **no `agent_settings`**. Measured on the two rooms that exist either side of the fix:
    `14d01450` (`source: panel-dispatch`, 2026-09-13 13:22) and `2151c8b0` (same path, 15:30) both
    persisted `agent_context.system_message_suffix` of **507 and 496 bytes** — the worktree note the
    server generates and nothing else — against a 2 615-byte rendered directive in
    `/api/settings`, and `disabled_skills: 0` against 60. Every real task this rig has dispatched today
    ran with no language rule and with the full skill catalogue."
  - "`canvas-agent-profiles` would have written a literal placeholder. `/etc/openhands/system-suffix.md`
    stopped being the finished text earlier the same day (`rig-i18n-28`): it is now a template carrying
    `{{DEFAULT_LANG_CLAUSE}}`, which `oh-suffix-patch.py:render()` fills from `DEFAULT_LANG` in
    `/etc/rig.conf` on every push. Measured 2026-09-13 15:20: the disk file is **2 341 B with the marker
    still in it**, `agent_settings.agent_context.system_message_suffix` is **2 615 B with the marker
    replaced by the `uk` clause**. `canvas-agent-profiles` read the disk file
    (`suffix = open(SUFFIX_FILE).read().strip()`), so the one run that exists to give a profile-started
    room its language directive would have put `{{DEFAULT_LANG_CLAUSE}}` verbatim into the system
    message of all four profiles. It had not fired yet only because the three sibling profiles were last
    written at rev 74, before the file became a template — their suffix was 2 443 B of the *older*
    rendered wording, marker absent."
  - "the tool needed no change to keep the condenser. `body[\"condenser\"] = settings.get(\"condenser\")
    or body.get(\"condenser\")` copies `/api/settings`, which already reported
    `{max_size: 320, max_tokens: 70000, keep_first: 6, minimum_progress: 0.3}` — the values
    `rig-canvas-40` had just restored onto the profile. Both of its sources were therefore already
    correct (settings first, and the `default` profile itself as the template fallback), so the run
    re-asserted 320/70000/6/0.3 rather than reverting it. Verified on all four profiles after the run."
  - "the installed copy was three rig-repo-05 fixes behind. `/usr/local/bin/canvas-agent-profiles` was
    dated Sep 8 12:00, 5 206 B; the mirror's was 8 082 B and carried the 404-tolerant template read and
    the `active_agent_profile_id` seeding added for the fresh-host install. `oh-provision` step 2
    (`install -m 0755 \"$MIRROR\"/host-scripts/*`) is what closes that gap and had not been run since."
acceptance: "all four agent profiles carry the **rendered** suffix — the marker absent and the configured
  default language named — together with the settings' tools, MCP refs and deny-list, and the condenser
  still at 320/70000/keep_first 6/minimum_progress 0.3. Verified by starting a conversation the way the
  GUI does (create body with `agent_profile_id` and nothing else) and reading `agent.agent_context` and
  `agent.condenser` out of that room's own `base_state.json`, not out of `/api/settings`."
generated_by: measurement
---

# A profile-started room got the worktree note and no language rule

`rig-canvas-40` found six further ways agent profile `default` had drifted and deliberately left them:
`tools: []`, `mcp_server_refs: null`, empty `disabled_skills`, empty `system_message_suffix`, sub-agents
off, switch-llm on. The owner has since asked for the one-run fix, `canvas-agent-profiles`, to be run.
Two things had to be established first, and one of them turned out to be a bug in the tool.

## The blast radius is larger than the note said

`rig-canvas-40` recorded that bridge-dispatched rooms send their own settings and are unaffected, and
named the GUI as the one exposed path. The panel is a third path and it behaves like the GUI:
`dispatch_task()` sends `agent_profile_id` and no `agent_settings`. So the rooms that do the actual work
on this rig — every `source: panel-dispatch` room — were taking the bare profile too.

Read out of the two rooms' own `base_state.json`:

| room | source | profile rev | suffix it got | disabled_skills | MCP servers |
|---|---|---|---|---|---|
| `14d01450` | panel-dispatch 13:22 | 79 | 507 B — worktree note only | 0 | 4 |
| `2151c8b0` | panel-dispatch 15:30 | 80 | 496 B — worktree note only | 0 | 4 |
| `9d4fb901` | GUI-style probe 15:25 | 81 | **2 627 B, names `**uk**`** | **60** | **1** |
| `93547f2e` | panel-dispatch 15:37 | 81 | **3 122 B** (directive + worktree note), names `**uk**` | **60** | **1** |

The last row is the one that matters: a real dispatched room, on a real task, is the first on this rig
to carry the language directive it was supposed to have had all along.

## The tool would have shipped a placeholder

The suffix is the one field `canvas-agent-profiles` read from disk rather than from `/api/settings`, and
earlier the same day that file stopped being finished text. `rig-i18n-28` turned it into a template so a
language changed from the panel does not need a re-provision; `oh-suffix-patch.py` renders
`{{DEFAULT_LANG_CLAUSE}}` and PATCHes the result into settings. Reading the raw file therefore no longer
means "the intended text" — it means the template.

`rig/profiles-carry-the-rendered-suffix.py` makes the suffix behave like every other field in the same
function: take the value settings holds, which is the rendered one, and keep the disk file as the
fallback for when settings has none — with the marker rendered by `oh-suffix-patch.py`'s own `render()`,
loaded rather than copied so the clause has one wording on this host, and simply removed if that file is
absent (an empty `DEFAULT_LANG` erasing the clause is that renderer's documented default, and is in any
case better than a placeholder reaching the model). `oh-apply-config` already runs `oh-suffix-patch.py`
at step 4b before `canvas-agent-profiles` at step 4e, so on the ordinary path settings holds a freshly
rendered value by the time the profiles are written.

The patch is idempotent and the second run says so. `.bak-rendered-suffix` sits beside both the mirror
copy and `/usr/local/bin/canvas-agent-profiles`; mode 0755 preserved on the install, 0644 on the mirror.

## The condenser was safe on its own

`canvas-agent-profiles` copies the condenser from `/api/settings`, and that block was already the
corrected one — `rig-canvas-40` never changed settings, only the profile that had fallen behind it. So
the run re-asserted the same numbers instead of reverting them, and **the tool needed no change to
coexist with the condenser fix**. The only change it needed was the suffix one above, which is a
different bug that would have fired on this run for the first time.

## What the run did

Installed first: the mirror's copy was three `rig-repo-05` fixes newer than `/usr/local/bin`'s Sep 8
one, so it went on with `install -m 0755`, the same thing `oh-provision` step 2 does.

```
  [ok] default   tools=terminal,file_editor,task_tracker,browser_tool_set,task_tool_set mcp=serverkit                  critic=False condensing=70000 tokens, skills disabled=60
  [ok] backend   tools=terminal,file_editor,task_tracker,task_tool_set            mcp=serverkit,websearch        critic=False condensing=70000 tokens, skills disabled=60
  [ok] frontend  tools=terminal,file_editor,task_tracker,browser_tool_set,task_tool_set mcp=context7,websearch         critic=False condensing=70000 tokens, skills disabled=60
  [ok] lite      tools=terminal,file_editor                                       mcp=—                          critic=False condensing=70000 tokens, skills disabled=60
```

Before and after, read back from `/api/agent-profiles/<name>`:

| profile | rev | mcp_server_refs | suffix | marker | skills off | condenser | sub-agents | switch-llm |
|---|---|---|---|---|---|---|---|---|
| default before | 80 | `null` (all) | `null` | — | 0 | 320/70000/6/0.3 | false | true |
| default after | 81 | `["serverkit"]` | 2 615 B | absent | 60 | 320/70000/6/0.3 | true | false |
| backend before | 74 | serverkit,websearch | 2 443 B (old wording) | absent | 60 | 320/70000/6/0.3 | true | false |
| backend after | 75 | serverkit,websearch | 2 615 B | absent | 60 | 320/70000/6/0.3 | true | false |
| frontend / lite | 74 → 75 | unchanged | 2 443 → 2 615 B | absent | 60 | 320/70000/6/0.3 | true | false |

`llm_profile_ref` stayed `reasoning` on all four — it already was on all four before the run (checked
against each profile's `.bak-automation`), and `canvas-lane-follow` moves it every ten minutes anyway.

## Live verification

One conversation started the way the GUI starts one — create body of `workspace`, `initial_message`,
`agent_profile_id`, nothing else — run to `finished`, read out of its own `base_state.json`, then
deleted:

```
probe conversation: 9d4fb901-b3d5-4c44-b096-e5a35eca06ec from profile 607ced88
  condenser: {"max_size": 320, "max_tokens": 70000, "keep_first": 6, "minimum_progress": 0.3,
              "hard_context_reset_max_retries": 5, "hard_context_reset_context_scaling": 0.8,
              "kind": "LLMSummarizingCondenser"}
  suffix bytes: 2627  marker present: False
  names the default language: True
  first line: ## Answer in the language of the request — thoughts and the finish message included
  tools: ['terminal', 'file_editor', 'task_tracker', 'browser_tool_set', 'task_tool_set']
  mcp: ['serverkit']
  disabled_skills: 60
  skills loaded: 49
```

And in the room's own `SystemPromptEvent`, which is what the model actually reads — the suffix arrives
in `dynamic_context.text`, not in `system_prompt.text`, which is worth knowing before anyone greps the
wrong field again:

```
FOUND at event.dynamic_context.text (len 44831), context:
… Mirror the language the person writes in. When the request itself gives no language to go on, this
rig's configured default is **uk** (`DEFAULT_LANG` in `/etc/rig.conf`, set from the panel; empty mirrors
only). Reading task files, source or docs in another language does not count as being written to in it …
```

The probe answered `I will answer in English, matching the language of your request.` to an English
question, which is the mirror rule working rather than the default firing. `DELETE
/api/conversations/9d4fb901-…` returned 200 and the store directory is gone.

### And in a real room, it changed the output

`93547f2e` (`vicus-e2e-60`, panel-dispatch, profile rev 81) ran to `finished` and called
`submit_task_outcome_v1`. Its `notes` — the field the tool's own schema says to write in the language of
the conversation, and the one that reaches the operator's chat:

```
"state": "done",
"notes": "Виконано повний `e2e vicus` — 61 passed, 18 skipped, 0 failed, exit 0. Цифри збігаються з
          записаним базлайном у файлі завдання. Два коміти закрили блок: `ca27cb2` виправив main.js's
          missing `messagesReady` import (Vue ніколи не монтувався), `4c025d7` додав expiry grace
          handling у `TariffExpiryCheck.php`. …"
```

`DEFAULT_LANG=uk` is in force in a dispatched room for the first time. Worth being precise about what
that means rather than just cheering: the dispatch brief itself is English, so the room applied the
**default** clause rather than the mirror clause. That is the rig's configured intent (`rig-i18n-28`:
"reading task files, source or docs in another language does not count as being written to in it"), and
the `acceptance_quote` field stayed in English because it is a quoted run. If the owner would rather a
panel brief count as an English request, that is a change to the clause, not to this fix.

## What is still owed

`rig-canvas-40`'s second standing finding is untouched: **nothing re-checks the profile**. Revision 79
appeared with no record of what wrote it, and this run puts the profiles at 81/75 with the same
exposure. `canvas-verify` is where an assertion belongs — the suffix length and `max_tokens` on all four
profiles, compared against `/api/settings`, failing loudly rather than reporting the settings value the
owner intended. That is a separate task.
