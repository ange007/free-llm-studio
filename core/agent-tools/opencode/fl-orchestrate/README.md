# fl-orchestrate

OpenCode Desktop 2.x plugin: configurable lane and model routing, a single Task Assessment per brief, and bounded
orchestration of child sessions, with a settings GUI. It talks to a free-llm gateway; see `docs/orchestration/` in the
free-llm repository for what it does and how.

The package is prebuilt. `dist/index.js` is the server entry (one ES module, its own code inlined) and
`dist/gui-experimental.cjs` the GUI (one CommonJS file). Nothing is compiled or installed on the machine that uses it:
OpenCode provides `@opencode/plugin` itself, which is why it is a peer dependency and stays external in the bundle.

## Install

Today the package is not on npm. Build and pack it from a checkout (Node 22):

```sh
cd agent-tools/opencode/fl-orchestrate
npm ci
npm run pack          # builds dist/ and writes fl-orchestrate-<version>.tgz
```

Then use either form:

- the tarball: `tar -xzf fl-orchestrate-<version>.tgz`, which unpacks to `package/`; give OpenCode that folder as a local
  plugin path (`"plugin": ["/path/to/package"]` in `opencode.jsonc`);
- the built folder: `npm run build`, then `node sync-local.js [target]` copies `dist/`, `package.json` and this README to
  `~/.config/opencode/fl-orchestrate` (or `FL_ORCHESTRATE_COPY`) and OpenCode loads that copy.
  `node setup.js install` does the build and links and registers the checkout itself.

Restart OpenCode after installing.

Later, when free-llm is released publicly and the package is published to npm, `opencode plugin add @<scope>/fl-orchestrate`
(or `"plugin": ["@<scope>/fl-orchestrate@^0.2"]`) installs it and OpenCode updates it on its own.

## Use

Send a task to the `fl-coordinator` agent (the default agent while the plugin is enabled and its config is valid) as a
plain message, or with `/fl-run`. Flags go at the start of the message:

- `--read` (default) and `--write`: the run reads, or may edit project files. A plain message turns write mode on by
  itself only when the assessment says the task changes files.
- `--dry`: show the plan (stages, candidate lanes, consent points, limits) and run nothing.
- `--direct`: no assessment, no questions and no plan. The task runs as exactly one stage, a researcher (read) or an
  implementer (`--write`, still followed by the tester and reviewer gates), with no research scouts. Use it to answer a
  question or do one small task; the report says `strategy: direct (forced, no assessment)`.

The run report ends the coordinator's answer with a `## Result` section: what each passed stage found.
If the plugin cannot run, use the build or plan agent directly.

The agent picker shows `fl-coordinator`, `build` and `plan`. The stage agents (`fl-planner`, `fl-implementer`,
`fl-reviewer`) are hidden subagents: the run starts them as child sessions and gives each stage its own model. The
coordinator itself may only call `fl_orchestrate` and `question`.

Ways to run a task:

| Message | What happens |
|---|---|
| plain task | assessment, then a plan of one or more stages (research, plan, implement, test, review) on lanes chosen per stage |
| `--direct <task>` | one stage, no assessment, no plan |
| `--dry <task>` | the plan only, nothing runs |
| `/fl-resume <run-id>` | continue or recover a run in this chat (after a restart, a block, or answered questions) |
| `/fl-resume <run-id> approve <nonce>` / `deny <nonce>` | answer a paid-stage request; the nonce is in the run report |

When the assessment has questions, the run waits for the answers (state `awaiting_answer`); answer in the chat and the
coordinator continues the run.

## Settings

Two sources, merged: the plugin options in `opencode.jsonc` (`"plugin": [["<path>", { ...options }]]`) and the
user-private profile `~/.config/opencode/fl-orchestrate-settings.json`, which the settings GUI writes. The assessment
block and the capability snapshot source are options only; the profile cannot set them.

| Setting | Values | Default | Meaning |
|---|---|---|---|
| Paid models (`generation.escalation.mode`) | `never`, `ask`, `auto` | `ask` | never start a paid stage / only after your approval / without asking (daily and per-run limits still apply) |
| Start per role (GUI) | free first, paid | free first | where a role's stage starts; a paid start still goes through Paid models |
| When free is unavailable (`onFreeUnavailable`) | `wait`, `subscription` | `wait` | on 429, quota or outage of every free route: wait out Retry-After or block, or move to the subscription route |
| When the subscription is unavailable (`onPaidUnavailable`) | `wait`, `next_band` | `wait` | wait or block, or move to the balance (pay-as-you-go) route |
| Questions (`questions.mode`) | `ask`, `recommended` | `ask` | ask you, or take the recommended answer as an assumption (classification questions are always asked) |
| Review independence (`escalation.independence`) | `context`, `heads`, `strict` | `heads` | how different the reviewer's model must be from the author's; `strict` applies from risk `strictRiskAtLeast` (4) |
| Assessment (`assessment.mode`, options only) | `model`, `auto`, `heuristic` | `model` | the server's classifier plans the stages / heuristic plus the classifier when the heuristic is unsure / heuristic only, no classifier call |

Free unavailability never moves a stage straight to pay-as-you-go, and a free route never escalates to a paid one by
itself: a stage moves to the next band only after quality failures (2 per route, up to `limits.maxFreeRoutesPerStage`
routes, default 3), or starts there when its role starts paid, and always through Paid models.

## Develop

`npm test` runs every plugin test; the tests import the source modules directly, and `tests/test-package.js` builds the
package in a temporary copy and checks it. `npm run build` writes `dist/` (not committed).
