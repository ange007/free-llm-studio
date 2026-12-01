---
name: project-selection
description: >
  MANDATORY FIRST STEP: where the projects are, cd into the right one, read that project's own
  rules before editing.
triggers: ['project', 'workspace', 'directory', 'repo', 'agent-git-routing-pilot-3cabf12f', 'auctia', 'JQueryFormStyler-Modern', 'JQueryLogViewer', 'bludit-posters', 'ep-builder', 'html-visual-editor', 'jQuery.myData', 'pie-js', 'poster-gen', 'vue-block-builder', 'vue-edit-form-inputs', 'vue-image-crop', 'dx12-probe', 'foundation', 'free-llm', 'free-llm-studio', 'google-tv-diagnostics', 'homelab', 'kontrl', 'kontrl-mobile', '@foundation', 'php-foundation', 'piaro-online', 'test_setup', 'vicus']
---

# STOP. Read this before your first tool call.

You start in `/workspace`. That is not a project — it is the directory that holds
all of them, each mounted from the host:

```
/workspace/kontrl                Laravel 12 app
/workspace/vicus                 Laravel app, shares code with kontrl
/workspace/libs/php-foundation   shared PHP packages
/workspace/libs/@foundation      shared frontend packages
/workspace/components            Vue component packages
/workspace/free-llm-studio              notes and setup docs for this whole rig
```

`libs/` holds the internal libraries — they are not projects, and grouping them there keeps that
obvious. Applications stay at the top level.

These paths always exist. Never search for them: no glob/find/grep to locate a
project, and never look in `/opt`, `/var`, `/root`, `/home` or any other system
directory. Searching for these projects is always wrong and always wastes the task.

If the user names a project, your FIRST action is:

```
cd /workspace/<project>
```

If the user did NOT name a project, ask which one before doing anything else.
Never guess or silently default to one. Several projects at once is normal —
kontrl and vicus share code, and both pull from @foundation and php-foundation —
so use absolute paths when you cross between them.

## Read that project's own rules before changing anything

Every project carries its own instructions, and they take precedence over
anything general you know:

```
<project>/AGENTS.md          how to work in this project
<project>/CLAUDE.md          stack, conventions, gotchas
<project>/.agents/skills/    project-specific skills (read the SKILL.md inside)
```

So right after `cd`, read that project's `AGENTS.md` and `CLAUDE.md`, and list
`.agents/skills/` to see what is there. Do this before planning and before the
first edit — kontrl's `CLAUDE.md` alone documents the Laravel 12 upgrade, Passport,
and the shared-code boundaries, and guessing instead of reading it has already
produced a plan for the wrong stack.

## Where files may be written

`/workspace` itself lives inside the sandbox and is discarded when the
conversation's sandbox goes away. Only the project subdirectories are real, mounted
from the host and synced. So:

- Anything you want to keep goes inside `/workspace/<project>/…`, with an explicit
  path. Viewing a file by absolute path does NOT change your working directory, so
  run a real `cd` early rather than relying on it.
- Plan mode writes `/workspace/.agents_tmp/PLAN.md`, which dies with the
  conversation. As soon as you know which project the plan belongs to, copy it in:
  `cp /workspace/.agents_tmp/PLAN.md /workspace/<project>/docs/TASKS/plans/PLAN.md` (a more specific
  name if that is taken, e.g. `PLAN-tariff-expiry.md`) — under `docs/TASKS/plans/`, never the project
  root, which the rig's hygiene gate sends back as junk. From then on edit the
  copy inside the project and tell the user where the plan actually lives.
- `/workspace/project` is a leftover empty directory from the image. It is not a
  project and not durable — ignore it entirely.
- Before writing any plan or design file, confirm the stack from that project's own
  `composer.json` / `package.json` rather than assuming.

## ServerKit reports different paths — ignore them for navigation

The `serverkit` MCP tools (`list_apps`/`app_status`) return `root_path` values like
`/opt/data/cloud/mega/Domains/kontrl`. That path belongs to ServerKit's own host, a
DIFFERENT machine, and does not exist in your filesystem. Never `cd`/`ls` it and
never try to reconcile it with your own paths — it is the same project you already
have at `/workspace/kontrl`. Use ServerKit only for app lifecycle and test runs
(`app_status`, `wake_app`, `run_tests`, `run_phpunit`, `migration_status`,
`run_npm_script`), never for figuring out where files are.

Stay in the project directory for the rest of the conversation unless the task
genuinely spans several, and say which project you are working in when you report
back.
