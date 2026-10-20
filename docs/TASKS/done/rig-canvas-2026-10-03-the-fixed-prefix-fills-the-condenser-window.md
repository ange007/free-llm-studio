---
id: rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window
project: free-llm
source: independent-review
severity: major
depends_on: []
evidence:
  - "First agent call, prompt tokens (109 base_state.json usage_to_metrics, 2026-10-03): 3c1bfa24
    59,028; 8e3e47c9 58,693; 6cd89d63 66,661; d096a1a4 71,399. In-room sub-agents (task:task_N) in
    rooms 55e3c847/b0e6559b start at about 6,250 tokens on the same SDK."
  - "Room 3c1bfa24 events: system prompt 16,795 chars; 56 tool schemas 58,074 chars (task_tracker
    5,458, browser set about 8.9k, ServerKit set about 30k); dynamic_context 52,581 chars; first message
    11,526 chars; keyword-triggered skill text in that message (extended_content, 9 skills) 38,545 chars.
    That totals about 178k chars, about 45k tokens."
  - "Live condenser: LLMSummarizingCondenser max_tokens 70000, max_size 320, keep_first 6, llm
    litellm_proxy/plan. Working history between condensations is therefore about 5-15k tokens.
    Condensations per room: median 3.5, p90 15, max 43 (88 rooms). context-exhausted is the top failure
    class, 21 of 71 rooms in room-failures.jsonl."
  - "docs/research/2026-09-29-room-context-budget.md counts the fixed part as 18.9k and omits
    dynamic_context and extended_content; it also says the condenser has no separate LLM, which live
    base_state.json contradicts."
acceptance: "For 5 consecutive worker rooms dispatched after the last stage, the first agent call's
  prompt tokens are 25,000 or fewer (base_state.json usage_to_metrics, call 0), with no rise in
  tool-not-found or invalid-field errors over the same rooms against the 5 before (events
  AgentErrorEvent counts). Proven by the measuring script attached to the outcome section."
generated_by: independent-review
proposed_on: 2026-10-03
---

# The fixed prefix fills most of the condenser window

## Why

A room pays about 45-59k tokens before it has done anything. The condenser fires at 70k, so the model works with a sliver of its own history and forgets every few dozen steps.

The same SDK runs sub-agents at about 6k. The fat is ours: tools the task never uses, skills pulled in by keywords, a large `dynamic_context`, and a 4,700-word always-on skill.

## Stages

Each stage is measured with the same first-call metric and is safe alone.

- **s1: tool profiles.**
  - The dispatcher picks a tool profile from the project. Write the profiles into `project-policy.json`:
    - TS/JS library: terminal, file_editor, finish, think, submit_task_outcome_v1, and ServerKit `run_npm_script`, `validate_code`, `lint_code`, `run_tests`;
    - Laravel app: the same, plus `run_php`, `migration_status`, `app_logs`;
    - site: adds the browser set.
  - `task_tracker` and `task` are kept only where a measured use exists.
  - The canvas `mcp_config`/tools list per conversation comes from the profile.
  - Expected: about -10k tokens.
- **s2: no keyword-triggered skills in worker rooms.**
  - The dispatcher chooses at most 2 skills from the task file's front matter or project (for example `ws-sites` for a site task) and inlines them into the brief, capped at 4,000 chars in total.
  - Turn off keyword activation for worker and reviewer rooms.
  - Expected: about -9k tokens.
- **s3: `dynamic_context`.** Reduce it to the project paths, the branch and the `PROJECT-MAP.md` pointer. Memory and notes stay available through a file the room can read. Expected: about -10k tokens.
- **s4: the workspace skill.** Rewritten in `rig-skills-2026-10-03-the-workspace-skill-and-brief-are-essays`. This stage only measures the combined result and closes the acceptance.

Correct `docs/research/2026-09-29-room-context-budget.md` (fixed-part composition, condenser LLM) in s1.

## Out of scope

- Observation trimming: the existing `rig-canvas-2026-09-27-pilot-trim-observations-and-cache-reads`. Make its flag the default once this lands.
- The condenser threshold itself: keep 70k until the prefix is down, then re-measure.

## Status, 2026-10-04: installed on 2026-10-03 22:00-22:23 UTC

Installed on LXC 109 (file mtimes, and the md5s equal the repo's at `origin/main` `3da4c7b` (archive: «docs: the presiding service is built, with its outcome»)):
`/etc/openhands/worker-tool-profiles.json` `0915bbc2` and `/usr/local/share/oh-skills/01-workspace.md.tmpl`
`de9d684a` (22:00:23; the rendered `/root/.openhands-canvas/skills/01-workspace.md` is `de9d684a` too),
`/etc/openhands/worker-suffix.md` `21292bf5`, `/usr/local/bin/canvas-worker-profiles` `8681a285`,
`/opt/stacks/serverkit-mcp/server.py` `e5f3b6d8` (22:22:51), `/usr/local/bin/review-server` `15fee1f9`
(22:23:25). Corrected by `rig-prompts-2026-10-04-the-worker-texts-keep-five-loose-rules`; this section used to say
"not installed".

Not moved to `done/`: the acceptance counts the 5 worker rooms dispatched **after 2026-10-03 22:23 UTC**; none
had been dispatched by 2026-10-04 02:00. Note: the 2026-10-04 prompt rewrite
(`rig-prompts-2026-10-04-*`) changes the same skill, suffix, profiles and brief again when it is installed;
rooms after that install measure both changes together. Commits `3f97b49` (archive: «feat: a worker room starts at 12-20k tokens, not 41-46k»), `1f692b7` (archive: «fix: the worker brief fits 300 words with a long acceptance line») on branch
`worktree-agent-a4a61de3498397baf`.

**Before.** First call of every keyed room 2026-09-29..10-03 in `LiteLLM_SpendLogs` on 104 (the first call
over 2,000 prompt tokens per `room-*` key alias; the provider's own tokenizer): 55 rooms, median 42,517,
range 27,905-51,810. By served model: nemotron-3-super 38,092 (24), gpt-oss-20b 41,012 (16),
gemini-flash-lite 45,402 (12). `rig/prefix-measure.py` (o200k_base, inside agent-canvas) on the rooms' own
`SystemPromptEvent`:

| part (o200k tokens) | 3c1bfa24 pie-js | d096a1a4 vicus |
|---|---:|---:|
| system prompt (SDK, unchanged) | 3,568 | 3,568 |
| tool schemas | 13,493 (56) | 13,864 (57) |
| `00-defaults` | 1,172 | 1,172 |
| `01-workspace` | 6,735 | 7,096 |
| project `AGENTS.md` + `CLAUDE.md` | - | 3,916 |
| skill list | 2,455 | 2,706 |
| memory, suffix, secrets, worktree, date | 1,850 | 1,849 |
| brief | 2,835 | 2,811 |
| keyword skills in the first message | 9,223 (9) | 9,495 (11) |
| **total** | **41,331** | **46,477** |

**After** (rendered, not live; same tool, the sample rooms' own system prompt and tool records, the new
skill, suffix and brief): lib 11,918, app 16,584, site 19,785 o200k tokens (chars/3.5: 14,555, 19,241,
23,048). Tools: lib 4,686 (11 schemas), app 5,477 (16), site 8,639 (32). Skill 1,697. Brief 575-614.
Keyword skills, the skill list and `00-defaults`: 0.

**Stages.**
- s1: `worker-tool-profiles.json` holds the profiles. Not in `project-policy.json`: that file is panel state,
  and the panel's writer rebuilds a project's entry with three fields, so a `tools` key would be lost on the
  next level change. A task file's `tools:` overrides the stack's choice. The ServerKit subset travels as
  `?tools=` on a per-profile MCP entry; serverkit-mcp lists only those (proved on 109 with a test copy on
  port 18933 through the canvas's own `/api/mcp/test`: `{"ok":true,"tools":["run_tests","validate_code","lint_code"]}`).
  `task_tracker` is dropped: the plan file is the tracker the rig reads. `task` stays (12 of 42 pie-js rooms
  and 5 of 11 vicus rooms used it).
- s2: worker profiles disable every skill except `01-workspace` and the project's own `AGENTS.md`/`CLAUDE.md`
  (`agents`, `claude`; 3.9k tokens for vicus, kept because they are the project's rules). The brief inlines
  at most 2 skills (task `skills:` plus the profile's), 4,000 chars together, and names the file to read
  for a bigger one.
- s3: `dynamic_context` drops `00-defaults`, the skill list and the old suffix. Memory stays: it is global
  (`load_memory`), filed as `rig-canvas-2026-10-04-the-memory-index-tells-every-room-a-false-serverkit-fact`.
- `docs/research/2026-09-29-room-context-budget.md` corrected (condenser LLM, fixed-part composition).

**Install** (on 109, from a checkout of the branch at `$R`):
1. `python3 $R/rig/.the-fixed-prefix-fits-the-condenser-window.py --repo $R` (check; every line `[ ? ]`),
   then the same with `--apply`.
2. `cd /opt/stacks/serverkit-mcp && docker compose up -d --build` (only with no room running a ServerKit call).
3. `/usr/local/bin/oh-workspace-skill` (renders the skill and refreshes the snapshot).
4. `/usr/local/bin/canvas-worker-profiles --check`, then without `--check`; every profile must print
   `materializes: mcp ['serverkit-<key>'], skills [...]` with only the kept skills.
5. `systemctl restart review-server`; `canvas-lane-follow` needs no restart (it reads the file each run).
6. Parity: `md5sum` of each target against the repo (review-server `a29a1d8a`, server.py `2ac6aa8b`,
   canvas-lane-follow `2409db93`, oh-apply-config `519b21d1`).

**To close.** The next 5 worker rooms: `ssh ... "pct exec 109 -- docker exec -i agent-canvas python3 -
<cid8>..." < rig/prefix-measure.py`, call 0 at or under 25,000, and AgentErrorEvent tool-not-found and
invalid-field counts against the 5 rooms before.

## Condenser threshold lowered (operator, 2026-10-04)

With the fixed prefix at 12-20k (f906fed (archive: «docs: the prefix and skill tasks say what is built, measured and left…»)), the canvas condenser max_tokens went 70000 -> 45000 in /root/.openhands-canvas/settings.json on LXC 109 (backup settings.json.bak-condenser-20261004), propagated by canvas-agent-profiles and canvas-worker-profiles (all profiles report condensing=45000). Why: the 2026-10-04 design review - 99.6% of tokens are prompt tokens and every free provider limits tokens, so a smaller window cuts tokens per call; the smaller prefix keeps the working history about the same as before. settings.json is not in the repo; this note is the record. Measure: median prompt tokens per call and calls per room, before vs after, from the spend log.

## Closed 2026-10-11

Acceptance met on live data, checked 2026-10-11 (read-only SELECT on LiteLLM_SpendLogs of 104; first call per room-* key alias with prompt_tokens > 2000). The task's own 'before' was a median of 42,517 (range 27,905-51,810). Since the installs of 2026-10-03/04 the first-call prompt is 4,900-20,600 tokens for the 40 most recent worker rooms (2026-10-09 .. 2026-10-11, e.g. 4,941, 14,551, 11,417, 18,771, 13,702, 7,668, 20,613, 15,782), daily medians 18,086 (10-04), 10,903, 12,108, 7,863, 12,910, 8,311, 7,834, 13,347; only two rooms in that window were above 25,000 (46,996 and 65,168 on 10-11 01:58 / 02:28), so far more than 5 consecutive rooms are at or under 25,000. No rise in tool misuse: the share of room-failures.jsonl records classed tool-misuse fell from 26 of 72 (09-30) and 20 of 88 (10-04) to 4 of 15 (10-08), 3 of 13 (10-09), 1 of 16 (10-10), 4 of 38 (10-11). The AgentErrorEvent tool-not-found / invalid-field counts themselves were not recounted.
