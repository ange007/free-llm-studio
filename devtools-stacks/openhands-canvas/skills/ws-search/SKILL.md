---
name: ws-search
description: 'How to search code: grep from a point, not from the repository root; the project map before any
  exploration; "it only affects this" requires a grep.'
triggers:
- grep
- rg
- пошук
- знайти
- search
- find
- радіус
- blast radius
- карта проекту
- project map
---

# ws-search

## Search with `grep`, never from a repository root

    grep -rn "TariffOrder" kontrl/app kontrl/config        # fast: source directories only
    grep -r "TariffOrder" kontrl/ vicus/                   # 45 s, then you interrupt it

`grep` skips nothing on its own, and `kontrl` alone is 1.2 GB, so exclude the heavy directories yourself:
`--exclude-dir={.git,vendor,node_modules,dist}`. `rg` is not installed in your container — `grep` is what you
have. Aim it at the directories that hold source: `app config database routes resources`.

## Start from the project map, not from exploration

At the root of every project there is `PROJECT-MAP.md` — a generated file: the layout of the directories, the
routes with their declaration counts, the models with their tables, how many controllers and migrations there
are, which npm scripts exist, and what of the shared code is wired in. It survives a compaction of the history,
unlike what you read yourself.

**Read it first and do not re-verify what it already says.** Measured: a past task spent most of its fifty-eight
steps working out where things were — and after a compaction worked it out a second time.

If a line in the map does not match reality, **fix that line** and move on. The generator rewrites everything
except the section after the marker "below — by hand": put there what the files do not show (decisions, traps,
why it is done this way). The generator itself: `project-map <project>`.

## "It only affects this" is a claim that must have a grep behind it

When a change touches something shared — a method, a class, a config key, a route — find its callers (`grep`,
`git log -S`) and say what else now behaves differently. A blast radius is not estimated by eye: a change that
works where it was tested breaks where nobody looked.
