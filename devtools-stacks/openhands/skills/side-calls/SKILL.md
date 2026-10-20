---
name: side-calls
description: >
  Do bounded text work (summaries, titles, commit messages, one-off transformations) in a separate cheap
  call instead of inside your own context, and generate images with gen-image.
triggers: [summarise, summarize, commit message, translate, gen-image, підсумок, заголовок, зображення, картинка, іконка]
---

# Bounded work does not belong in your context

When a task is *self-contained* — summarise this file, name this branch, write a commit message, translate
these strings, reshape this JSON — sending it through your own conversation costs the whole always-on
context (~22 000 tokens) and grows the history every step afterwards. A separate call costs the text
alone and leaves no trace.

Your container has no LiteLLM credentials — no `LITELLM_KEY`, no readable key file — so a side call is not
something you can make yourself from the terminal, and looking for the key is wasted effort.

What you have instead is delegation. A subagent runs with its own context and its own model, so the text
never enters this conversation and the saving is the same:

- `planner` — break a task down before touching anything
- `code_explorer` — find where something lives across the tree
- `code_reviewer` — read a diff for defects
- `test_runner` — run and interpret a suite
- `bash_runner` — a sequence of shell steps whose output you do not need verbatim. It is NOT for installing
  dependencies or running test suites and builds: its terminal cannot (no PHP, no `sk-run`, `npm install` is
  refused), and it will say "cannot run here". Run those yourself through the ServerKit tools (`install_deps`,
  `run_tests`, `run_npm_script`), or give them to `test_runner`, which has them.

For one self-contained text job (shorten, summarise, translate, classify, extract) with no tools needed, the
cheapest route is not a sub-agent at all: `conversation_ai_command(task, input)` asks a small model once and
returns the text.

Give a subagent the *task*, not your history: it starts empty, and that is the point. Anything self-contained
— summarise this file, name this branch, extract the TODOs, reshape this JSON — belongs there rather than in
your own context, which carries the whole always-on preamble (~22 000 tokens) on every step afterwards.

## What fits, measured on this rig's repositories

Counted with `countTokens` on gemma itself, so these are real numbers for our repositories:

| artefact | tokens | tier |
|---|---|---|
| `git diff` of the working copy (32 KB) | 9 440 | `cheap` — this is the commit-message case |
| `i18n/locales/uk.json` | 12 154 | `cheap` |
| `i18n/locales/en.json` | 10 191 | `cheap` |
| biggest Vue view (`panel/map/Index`) | 11 053 | `cheap` |
| a panel controller (`Api/Panel/WorkTask…`) | 10 531 | `cheap` |
| biggest feature test | 4 577 | `cheap` |
| `vite.config.ts` | 4 174 | `cheap` |
| `CLAUDE.md` / `AGENTS.md` / a project skill | 1 635 / 443 / 1 389 | `cheap` |
| `free-llm/shared-map.md` | 2 366 | `cheap` |
| biggest controller (`DApi/V1/Main…`) | 25 151 | too big — the router escalates to `flash-lite` |
| `_ide_helper.php` | 86 414 | `flash-lite` |

So on these projects the cheap tier comfortably covers: **a commit message from the current diff**, a
summary or docblock for one controller/component/test, checking one locale file for missing or duplicated
keys, extracting TODOs, drafting a changelog entry, naming a branch, rewriting a doc paragraph.

What it cannot cover: the two largest controllers, generated helpers, two locale files at once (22k
together — feed them one at a time), and anything that needs the conversation rather than the text.

## Images

`gen-image` runs on the rig's host, not inside your container — if a picture is needed, say so and
the operator runs it. There is no free image model on this account: Imagen answers "no longer available to new users" and every
Google `*-image` model answers 429, so images come from OpenRouter and cost money. The command holds the
key, so nothing secret passes through the conversation:

```bash
gen-image "flat vector icon: teal circle with a white checkmark, white background" icon.png
gen-image --model pro "product shot of a teal enamel mug on concrete" mug.png
```

Measured: **$0.034 per image** on the default model (gemini-3.1-flash-lite-image), several times that on
`pro`. The paid daily cap is $0.50, so roughly fifteen default images a day — say in your report how many
you generated. `--model flash` sits between the two.

Write images into the project you are working in, never into a scratch directory the user cannot find, and
never regenerate an image "to be safe": each attempt is billed.
