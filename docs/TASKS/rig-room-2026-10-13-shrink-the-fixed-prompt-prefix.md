---
status: open
project: free-llm-studio
area: room prompts
filed: 2026-10-13
source: docs/research/2026-10-13-independent-improvement-audit.md §9
priority: P1
estimate_h: 4
triage: "2026-10-19: skill and sub-agent trim installed (ac77da0a (archive: «fix: the fixed room prefix repeats what the tool schemas already say»)); the next slice is on installed (7b42b345 (archive: «Merge branch 'feat/prompt-prefix-cut' into ship/ppc»): system prompt -1115 tokens, workspace skill -285 tokens, switchable per profile; template files on CT 109 since 2026-10-18 17:12). Open: REPO_CONTEXT index, unused-tool drop, and a measured -15 to -30 percent first-call prompt tokens on a fixed task mix (rig/prompt-prefix-ab.py not read; the 2026-10-18 measurement saw no drop: p50 8,969 before vs 9,453 after) - awaiting live proof"
---

# Shrink the fixed prompt prefix (14-18k of 31-34k tokens per turn)

Evidence, change, verification and risk: see the audit, section 9 ("Shrink the fixed prompt prefix").
Universal rules only (no provider/model names); tests run on CT 109 only; a replacement deletes what it replaces.

Acceptance: the "Effect / verify" bullets of section 9, measured live after install.

## Install status (2026-10-13)

`ac77da0a` (archive: «fix: the fixed room prefix repeats what the tool schemas already say») (≈330 tokens: 7 rules out of `oh-skills/01-workspace.md.tmpl`, 5 sub-agent descriptions shortened) is committed but NOT installed. The live files differ from the repo's pre-change versions:
- `/root/.openhands-canvas/agents/*.md` and `/root/oh-subagents/*.md` both differ from the repo;
- `/usr/local/share/oh-skills/01-workspace.md.tmpl` is md5 c535c123, while the repo's pre-change template is 0671521f.

So some installer step rewrites them, or they drifted. Find which, and make the repo the truth, before copying anything over a live file.

### Why the files differed (found 2026-10-13, read-only on CT 109)

| live file | against the repo's pre-change text (`ac77da0a^` (archive: «fix: the fixed room prefix repeats what the tool schemas already say»)) | class |
|---|---|---|
| `/root/.openhands-canvas/agents/{bash_runner,code_reviewer,planner,test_runner}.md` | identical apart from the two lines `oh-hooks-apply` generates (`# hooks: generated...`, `hooks: {...}`) | render-time (expected) |
| `/root/.openhands-canvas/agents/reviewer.md` | same, plus `git diff master..HEAD` where the repo says `master...HEAD` (repo fix `3690fd84` (archive: «fix: the rig bugs that kept reviews from ever approving a branch») never installed) | repo changed, never installed |
| `/root/oh-subagents/{code_reviewer,planner,reviewer,test_runner}.md` | the 2026-09-06 copy: no profile `model:`, no budgets, no `mcp_servers`, the old "may fix small defects" reviewer text | repo changed, never installed (the legacy tree nothing re-copies) |
| `/root/oh-subagents/bash_runner.md` | identical (md5 30d33834) | none |
| `/usr/local/share/oh-skills/01-workspace.md.tmpl` (c535c123) | lacks the `package` parameter of `run_npm_script` | repo changed, never installed |

No hand edit was found: nothing live-only needs to come back. The cause was a missing step, not a writer: nothing copied the repo's
definitions into `/root/.openhands-canvas/agents` (the files there were put by hand on 2026-09-21 and 2026-10-11 and only `oh-hooks-apply`
touched them since), and `oh-provision` copies to `/root/oh-subagents`, which the canvas does not read.

Fix: `oh-hooks-apply` now renders each definition the canvas already has as the repo's text from `/root/oh-subagents` plus the generated
hooks line (`refresh_from_source`), and `deploy_parity` compares the eight definitions with `rendered_hooks = true` (the two generated lines
are left out of the live md5). Install: `rig/prefix-trim-install.sh` (dry run by default).

## Install status (2026-10-18)

Installed on CT 109 on 2026-10-14 (read-only check 2026-10-18): `/usr/local/share/oh-skills/01-workspace.md.tmpl` is md5 9d953f8d, the repo's trimmed text (5,257 bytes);
the eight definitions in `/root/oh-subagents` and `/root/.openhands-canvas/agents` equal the repo apart from the generated hooks lines. The section above describes the state of 2026-10-13.
The room system prompt template (`rig-room-2026-10-13-a-room-system-prompt-without-the-sections-no-room-uses`) is not installed.
Effect: the trim is about 330 tokens, 1% of a turn. First-call prompt tokens per room: p50 8,969 before 2026-10-14 16:30 (145 rooms), 9,453 after (133), no visible change.

## Measurement 2026-10-27 (read-only; gateway spend log on 104 from 2026-10-19 23:44, 203 rooms, 19,982 agent-lane calls; canvas events on 109, 112 rooms since 2026-10-01)

Fixed prefix of a current worker-lib room (rig/prefix-measure.py, o200k tokens, 14,699 in total on the first call): system prompt 3,409, 18 tool
schemas 6,163 (task 1,029, file_editor 967, terminal 918, ServerKit runners about 2,700), workspace skill 1,135, project AGENTS 704, user
memory (`MEMORY_CONTEXT`) 1,601, secrets 392, worktree block 171, brief 949. About 3.9 characters per token on the first call.

Did each installed shrink take effect (SystemPromptEvent sizes, p50 by period, all profiles):

| period | rooms | system prompt chars | dynamic_context chars | tool schema chars (count) |
|---|---|---|---|---|
| before 10-14 16:30 | 18 | 16,093 | 19,627 | 23,243 (16) |
| 10-14 .. 10-18 | 16 | 16,093 | 11,282 | 22,324 (15) |
| since 10-19 | 78 | 16,093 (lean 10,078 in only 2) | 14,690 | 23,458 (16) |

- Skill trim (ac77da0a): took effect. kontrl rooms: dynamic_context 19.6k -> 18.7k chars (-940, about -240 tokens). The 2026-10-18 "no drop" reading was
  first-call tokens across a different project mix; the trim itself is only 1-2 percent of a call.
- Repo-context pointer (7b42b345): took effect, 74 of 78 recent rooms carry the `(more: ...)` line. The block did NOT shrink since: pie-js rooms went
  10.8k -> 12.9k chars, because the user memory file (`~/.openhands/memory/MEMORY.md`, 8.2k bytes, appended to by rooms, one section added on 2026-10-26)
  is loaded whole into every room, and run_suite, list_suites and need_tools_v1 (+2.2k chars of schemas) were added.
- Lean system prompt (7b42b345): did NOT take effect where rooms run. `rooms.lean_prompt_profiles` defaulted to `worker-app`; 72 of 78 rooms ran
  `worker-lib`, 2 ran `worker-app`. 76 of 78 rooms still carried the full 16,093-char prompt (the PULL_REQUESTS, SELF_DOCUMENTATION,
  SECURITY_RISK_ASSESSMENT, EXTERNAL_SERVICES and VERSION_CONTROL sections about 5.7k chars of it). Fixed 2026-10-27: the default is `*`.
- Net: the fixed prefix did not fall in 10 days; the savings were eaten by memory growth and new tools, which is why no drop was ever read.

Cache, by provider (calls of the lanes code, strong, bulk, reasoning and their -fbN):

| provider | calls | route reports cache | mean prompt | cached share | warm-call share | after a model switch | first call of a room |
|---|---|---|---|---|---|---|---|
| openai | 6,056 | 94% | 34.7k | 77% | 87% | 50% | 0% (42 rooms) |
| openrouter | 3,143 | 100% | 33.7k | 56% | 59% | 40% | 0% |
| gemini | 1,118 | 83% | 29.6k | 88% | 88% | 87% | - |
| nvidia_nim | 9,665 | 12% | 28.1k | 77% (of the 12%) | 83% | 46% | 0% |

Uncached tokens (calls whose route reports a cache, 10,887): mean prompt 31.1k, mean uncached 9.7k; 22% of the calls are cold (under half cached)
and carry 65% of all uncached tokens (28.0k uncached each). A warm call pays 4.3k uncached (p50 3.6k, p90 7.5k: the step's own growth). Cold calls
by cause: same model, no gap 1,179 (1,107 of them openrouter, mostly `cohere/north-mini-code:free`, which never caches: 1,079 calls, 100% cold; the
free router `openrouter/free` 79%), model switch 915, condenser shrink 228, over 5 minutes idle 56, first call of a room 68. No cross-room hit on a
first call. Money is irrelevant here (22.9k room calls cost 0.82 USD in 7 days): uncached tokens are a rate-limit and latency cost on free routes.
The 9,083 calls of routes that report nothing (mostly nvidia_nim) are counted as fully uncached in the upper bound below.

Simulation (uncached tokens, measured rooms; a change of X tokens in the cached prefix saves X on every cold call and on every call of a route that
does not cache, and 0 on a warm call, which only holds fewer cached tokens):

| change | X (tokens) | cold reported calls (2,446) | non-reporting calls, upper bound (9,083) | share of uncached tokens (105M reported + 245M unreported) |
|---|---|---|---|---|
| lean system prompt on every profile (done) | 1,115 | -2.7M | -10.1M | -2.6% reported, -3.7% with the upper bound |
| user memory capped or on demand | 1,600 | -3.9M | -14.5M | -3.7% / -5.3% |
| rare ServerKit runners behind find_tool/call_tool (run_e2e, run_tests, run_phpunit, lint_code, install_deps; net of the proxy pair) | about 900 | -2.2M | -8.2M | -2.1% / -3.0% |
| run_suite + list_suites only for projects of a declarative pack | 570 | -1.4M | -5.2M | -1.3% / -1.9% |

The cache prefix is not broken by the lean prompt: a room keeps the prompt it started with, the first call of a room is 0% cached today (no cross-room
hit exists to lose), and the new text is byte-identical on every turn. Bigger than any single trim: 31.5M uncached tokens (30% of the reported total)
sit in same-model cold calls on a route that does not cache at all, and 28.8M in model switches; both are routing, not prompt size.

## Audit 2026-10-26 (PARTLY)

Skill and sub-agent trim (ac77da0a) and system prompt -1115 tokens (7b42b345) in. Remains: REPO_CONTEXT index, unused-tool drop, and the measured -15 to -30 percent first-call prompt tokens on a fixed task mix (the 2026-10-18 reading saw p50 8,969 before vs 9,453 after).
