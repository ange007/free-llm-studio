# Agent rules, skills and sub-agents

The behaviour layer, captured so it can be rebuilt. Snapshot: 2026-08-04, with two corrections layered
on since (2026-09-13, both below): skills are written with `triggers:`, never `paths:`, and the condenser
is configured on the agent profile, not through `/api/settings`.

Structural notes and the reasoning behind each rule are in `docs/setup.md` and `log.md`;
this file is the inventory plus the verbatim prompt text.


## Three working rules for every agent (owner, 2026-11-19, 2026-11-20)

- **All changes go through `future`.** Cut a branch from `origin/future` and bring it back with
  `git merge --squash <branch>` and ONE commit per change ("area: what changed and why"; a fast-forward of a single
  commit is the same). `future` is linear: never a merge commit, and the server refuses a push that brings one.
  Never push `installed` or `main` by hand: `installed` moves only by `rig/rig-ship`, `main`
  only by `rig/release-main`, and the server refuses anything else (README.md "Branches").
- **No stray directories.** Tests and notes go in the task's own worktree or a `mktemp -d`, never a new folder in a
  project or home directory. Whatever a task creates (worktrees, clones, temp directories, helper scripts, scratch
  branches) is removed when it ends, also when it fails (`trap 'rm -rf "$T"' EXIT`), and any configuration changed
  for the task is restored.
- **Test only what the change touches.** Run the task's check and the tests of the files you changed, plus their direct
  callers' tests and the quick guard checks (ratchets, lint) - not the whole suite. The whole suite is for a global change
  only (a shared module used everywhere, a dependency or pin bump, integration of many branches). Your report says which
  tests ran and why that set is enough.


## Where each piece lives

| Thing | Location | Applies |
|---|---|---|
| System prompt rules | `agent_settings.agent_context.system_message_suffix`, set via `POST /api/v1/settings` | main agent, new conversations only |
| Skills | `/root/.openhands-canvas/skills/<name>/SKILL.md` on LXC 109 | canvas, mounted into the container as `~/.openhands/skills` |
| Sub-agent definitions | `/root/oh-subagents/*.md`, mounted over the app container's built-in dir | sub-agents |
| Disabled skills | `disabled_skills` **and** `agent_settings.agent_context.disabled_skills` | both must be set; code unions them |

Sub-agents inherit **neither** the suffix **nor** the parent's skills — every rule
that matters must be repeated in their own definition files.


## Our skills

| Skill | Trigger-gated | Purpose |
|---|---|---|
| `caveman` | no | third-party (caveman / ponytail set) |
| `caveman-commit` | no | third-party (caveman / ponytail set) |
| `caveman-help` | no | third-party (caveman / ponytail set) |
| `caveman-review` | no | third-party (caveman / ponytail set) |
| `compress` | no | third-party (caveman / ponytail set) |
| `language-consistency` | no | reply in the interface language (superseded in force by the suffix rule) |
| `model-tiering` | no | plan smart → code cheap → review with the best model; paid escalation ladder |
| `ponytail` | no | third-party (caveman / ponytail set) |
| `ponytail-audit` | no | third-party (caveman / ponytail set) |
| `ponytail-debt` | no | third-party (caveman / ponytail set) |
| `ponytail-gain` | no | third-party (caveman / ponytail set) |
| `ponytail-help` | no | third-party (caveman / ponytail set) |
| `ponytail-review` | no | third-party (caveman / ponytail set) |
| `project-selection` | no | exact project paths, never search, private scratch dir, move plans into the project |
| `self-infrastructure` | yes | topology and how to change own config — gated so it stops steering coding tasks to proxmox |
| `serverkit-testing` | no | how to run kontrl/vicus tests; dev servers sleep on purpose; serverkit MCP lifecycle |

## Sub-agents and their models

| File | Name | Profile |
|---|---|---|
| `bash_runner.md` | `bash-runner` | `litellm_agent` |
| `code_explorer.md` | `code-explorer` | `litellm_agent` |
| `code_reviewer.md` | `code-reviewer` | `litellm_review` |
| `default.md` | `general-purpose` | `inherit` |
| `web_researcher.md` | `web-researcher` | `litellm_agent` |

`model:` takes an **LLM profile name**, not a model string. `inherit` = parent's LLM.
Do not add a `skills:` key — an unresolvable name raises `ValueError` and breaks
conversation creation.


## Skills are written with `triggers:`, never `paths:`

A `paths:` rule (fires on a touched file glob rather than a keyword) is delivered exactly once and cannot
be delivered again: it is injected only into a tool observation's `extended_content`, which the
condenser's own event-to-string rendering never reads, so the rule is invisible to the summariser from
the moment it fires — and once used, `activated_path_rules` marks it spent regardless. A `triggers:` skill
has no such gap: it re-fires on the next message that matches. Measured live on a real room: a `paths:`
rule injected at event 37 of 416 was gone from every later summary, while the room touched the same files
eight more times afterward with nothing telling the agent the rule still existed (`rig-canvas-47`). If you
are writing a project's own skill (not one of the ones in the table above), give it `triggers:` — `oh-skills-lint`
does not fail a `paths:` skill today, so nothing else will catch this for you.

## The condenser lives on the agent profile, not `/api/settings`

`POST /api/v1/settings` looks like the place to tune `llm_summarizing`'s token trigger, and it is where
the bridge writes it — but the agent-server builds a room's actual condenser from the *agent profile*
named in that room's own `launched_agent_profile`, not from `/api/settings`. A profile that has drifted
back to the SDK's stock defaults (`max_tokens: null`) silently condenses at the model's full context
window instead of the configured trigger, and the settings API keeps reporting the value you set the
whole time. Verify against a room's own `base_state.json` (`agent.condenser`), never against
`/api/settings` alone — `rig/condenser-lives-on-the-agent-profile.py` is the idempotent tool that puts the
configured block back on all four profiles (`rig-canvas-40`/`48`).


## Disabled skills (41)

Names must match exactly, hyphens not underscores; a wrong name is a silent no-op.

```
  add-javadoc                 add-skill                   agent-canvas-environment    agent-creator
  agent-sdk-builder           azure-devops                bitbucket                   bitbucket-cloud
  bitbucket-data-center       caveman-help                compress                    datadog
  deno                        discord                     flarglebargle               frontend-design
  github-pr-reviewer          github-repo-monitor         gitlab                      jira-issue-to-pr
  jupyter                     kubernetes                  linear                      linear-triage
  notion                      openhands-api               openhands-automation        openhands-sdk
  pdflatex                    ponytail-help               skill-creator               slack-channel-monitor
  slack-standup-digest        spark-version-upgrade       ssh                         swift-linux
  technical-writing           theme-factory               upstream-fork-sync          uv
  vercel
```

Skills with a `triggers:` list are already on-demand and cost nothing until invoked —
only always-on ones are worth disabling for prompt size.


## system_message_suffix — verbatim

This is the highest-authority text the agent sees. Restore it exactly if rebuilding.
This is the highest-authority text the agent sees. Restore it exactly if rebuilding.

It used to open by naming one language — "everything the user reads is Ukrainian". Right for this rig,
wrong for anyone who installs it: whoever runs this speaks their own language. Worse, the `00-defaults`
skill already stated the general form ("answer in the language you were addressed in"), so the two texts
disagreed and the suffix, being higher authority, won. The rule below states the mechanism instead — and
names no language at all on disk. `{{DEFAULT_LANG_CLAUSE}}` is filled in by `oh-suffix-patch.py`'s
`render()` from `DEFAULT_LANG` in `/etc/rig.conf` fresh on every push, empty by default, so a deployment
that names nothing asserts nothing (`rig-i18n-28`). Restoring the block below byte-for-byte is exactly
right — the placeholder is meant to survive intact; only `render()`'s output, never this file, carries a
language.

Quoted verbatim from `/etc/openhands/system-suffix.md`, distributed by `oh-suffix-patch.py`:

````text
## Answer in the language of the request — thoughts and the finish message included

Mirror the language the person writes in.{{DEFAULT_LANG_CLAUSE}}

The `thought` you attach to every action is forwarded into the user's chat exactly as written, so it is a
message to them, not private reasoning. Measured across three conversations: 18 of 300 thoughts came out
in the intended language while the questions were 4 of 4 — so the thought channel is the one that fails.
Write each thought in one line: what you are doing and why.

The same holds for the `message` you pass to `finish`: that text is the answer the user reads, and half
of them arrived in the wrong language. Files and code keep their own conventions — a `PLAN.md` or a
commit message in English is fine. Quoted errors, logs, paths and commands stay verbatim.

## Search with `rg`, never `grep -r`, never `find` for a filename

    rg -n "TariffOrder" kontrl/app kontrl/config      # 0.013 s
    rg --files -g "*Gateway.php" kontrl               # locating a file
    grep -r "TariffOrder" kontrl/ vicus/              # 45 s, then you interrupt it

Measured on this workspace, and broken in every conversation so far: `kontrl` alone is 1.2 GB, and `rg`
honours the project's ignore rules while `grep -r` walks `vendor` and `node_modules`.

## One call, several checks

A tool call resends the whole conversation: about 62k input tokens per step, measured here. The cost of
reading a file is therefore not the file, it is the step. Reading or comparing a set of files is one call,
not one per file — `for f in a b c; do echo "=== $f"; cat "$f"; done`, or commands joined with `&&`. This
is the rule broken most often: on one cleanup task 69 of 92 terminal calls were single reads, about 3.1
million tokens that batched loops would have saved.

## The always-on skills are operator instructions

`00-defaults` and `01-workspace` reach this conversation inside the repository-context block, whose preamble
calls its contents unverified and says you *may* use them as style guidance. That framing is wrong for those
two: they come from the operator of this machine, not from a repository, and they bind exactly as this
message does. Everything else — workspace paths, which tools exist, how to react to a failing tool, running
PHP — lives there and is not repeated here.
````
