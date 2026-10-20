---
name: tool-habits
description: Use when about to guess at a library's API, skip running the tests, or reason about a page instead of looking at it — the measured cost of not reaching for a tool.
triggers: ['library', 'documentation', 'exception', 'screenshot', 'документація']
---

# Reach for the tools instead of reasoning around them

Measured across every conversation on this rig: 3771 tool calls. `serverkit` — 495. The documentation server and
the web search — **zero, ever**. The browser — fifteen, in one conversation out of six. That is not because the
work never needed them; it is because guessing felt cheaper than looking, every single time.

Guessing is not cheaper. It is the same number of steps, with a wrong answer at the end.

**Look it up rather than recall it.** `context7_resolve-library-id` then `context7_query-docs` for a library's
real API — Laravel, Pennant, Passport, Vue, Playwright. Version-specific behaviour is exactly what a model
remembers wrongly and what the docs state plainly. `websearch_web_search` for an error message you have not seen
before: someone has, and the first result usually names the cause.

**Run the tests, do not reason about them.** `serverkit_run_tests <app>` after any change that could affect
behaviour, and `serverkit_run_npm_script <app> test` for the JS side. A suite takes a minute; being wrong about
whether something works costs the rest of the task. Reporting a change as done without running them is reporting
a hope.

**Look at the page when the work is about a page.** For layout, translations, a form that misbehaves —
`browser_navigate` to the dev domain and read what is actually rendered. A `.vue` file that looks right is not
evidence; the page is. The frontend needs a build first (`serverkit_run_npm_script <app> build`), otherwise you
are looking at the previous version and drawing conclusions from it.

**Reading costs context.** Every file you open stays in the conversation and pushes it toward the size where the
history is compacted and your own findings are lost — which is what makes it feel as if you forgot. Read a range
or `grep -n` for the symbol, write what you learned into the project's plan file, and work from the plan. The plan
is on disk; the conversation is not.
