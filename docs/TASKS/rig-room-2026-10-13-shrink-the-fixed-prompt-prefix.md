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

## Audit 2026-10-26 (PARTLY)

Skill and sub-agent trim (ac77da0a) and system prompt -1115 tokens (7b42b345) in. Remains: REPO_CONTEXT index, unused-tool drop, and the measured -15 to -30 percent first-call prompt tokens on a fixed task mix (the 2026-10-18 reading saw p50 8,969 before vs 9,453 after).
