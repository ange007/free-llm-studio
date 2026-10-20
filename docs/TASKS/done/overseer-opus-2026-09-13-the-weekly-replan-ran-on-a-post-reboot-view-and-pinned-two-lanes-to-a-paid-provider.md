---
id: overseer-opus-2026-09-13-the-weekly-replan-ran-on-a-post-reboot-view-and-pinned-two-lanes-to-a-paid-provider
project: free-llm
source: overseer-opus-pass
severity: major
evidence:
  - "`model-autoroute-apply.timer` is **weekly**, and it fired three hours after the hard reboot. `systemctl list-timers --all` on 104: `Sun 2026-09-20 05:11:31 EEST   6 days  Sun 2026-09-13 05:18:42 EEST 1h 58min ago  model-autoroute-apply.timer`. The hypervisor came back at 02:12:22 EEST (`rig-host-32`); 104's uptime at 07:15 EEST was `5:02`, i.e. booted ~02:13."
  - "During that run the provider registry was unreadable. `journalctl -u model-autoroute-apply`, 2026-09-13: `05:19:25 model-autoroute[6540]:   [!] the provider registry could not be read: Expecting value: line 1 column 1 (char 0)` - a `json.loads` on an empty string. `/etc/litellm/providers-registry.json` is 53679 bytes now (mtime 07:15:07), so it was repopulated later, after the decision had been taken."
  - "The catalogue the planner ranked on had collapsed. `rig-health` on 104: `Sep 12 06:10:13 ... catalogue: 1134 models from 17 services` -> `Sep 13 06:10:15 ... catalogue: 245 models from 7 services`. `/etc/litellm/model-catalog.json` mtime `2026-09-13 05:18:46`, i.e. written by this run."
  - "Diffing the mirrored `devtools-stacks/litellm/providers-state.json` (committed) against the live file gives the same 889-model gap: BEFORE `{'working': 8, 'failing': 1, 'not_added': 40}` total 1134; AFTER `{'working': 6, 'waiting': 3, 'not_added': 40}` total 245. The providers that went to zero: `zenmux 187`, `deepinfra 188`, `cline_pass 145`, `huggingface 139`, `novita 113`, `vercel 64`, `kilo 23`, `ollama_cloud 19`, plus `cerebras 3 -> 0` and `llm7 3 -> 0`; `groq` went `working -> waiting` (`answered with no text`)."
  - "Its output moved two lanes onto a paid provider. `journalctl -u model-autoroute-apply`, `05:22:07 ... changed:` `review: ling-3.0-flash-sante:free -> deepseek-v4.1-flash` and `reasoning: deepseek-v4.1-flash -> glm-5.3`. `rig-health` at 06:10:15 then said so out loud: `[!] tier review is led by a paid model (deepseek-v4.1-flash) - no free one passed today` and `[!] tier reasoning is led by a paid model (glm-5.3) - no free one passed today`. Neither warning appears in the 11th's or the 12th's run of the same tool."
  - "Both are opencode, not OpenAI. From `/etc/litellm/config.yaml`: 16 deployments carry `api_base: https://opencode.ai/zen/go/v1`, including `review <- openai/deepseek-v4.1-flash` and `reasoning <- openai/glm-5.3`. `providers-state.json` marks `opencode` with `paid_on: true`."
  - "The new routing is already carrying live traffic. `LiteLLM_SpendLogs` since 2026-09-13 02:22 UTC: `reasoning | openai/glm-5.3 | success | 4`, `review | openai/deepseek-v4.1-flash | success | 2`, `plan-paid | openai/qwen3.8-max | success | 1`."
  - "And it will not be revisited for a week: the next `model-autoroute-apply` is `Sun 2026-09-20 05:11:31 EEST`."
acceptance: "Either (a) `model-autoroute-apply` is re-run by hand once the catalogue is healthy - `rig-health` on 104 reports a catalogue with more than 7 services - and afterwards `rig-health` no longer prints `tier review is led by a paid model` or `tier reasoning is led by a paid model`; or (b) if the free deployments genuinely cannot serve those tiers, that is recorded in the task file as the intended state. Checkable either way by one `pct exec 104 -- rig-health` run whose `needs attention` block is quoted."
generated_by: overseer-opus-pass
proposed_on: 2026-09-13
status: done
outcome: "resolved the same day this was written: commit 07bba1b (archive: «rig-model-36: the weekly plan refuses a catalogue it knows is…») (2026-09-13, 'rig-model-36: the weekly
  plan refuses a catalogue it knows is incomplete') restored the registry, rebuilt the catalogue to
  17/1139 and re-ran the planner on complete data - 'review is back on a free head. reasoning stays
  paid - the complete catalogue says so too, so it was never a corrupted-data pin,' which satisfies both
  branches of this file's acceptance at once (branch a for review, branch b for reasoning). The same
  commit also ships this file's own suggested structural fix: model-autoroute now checks the registry
  before gathering anything, retries three times, and refuses to propose or install when it cannot be
  read, so the previous plan stands instead of ranking on a partial catalogue."
---

# The weekly re-plan fired three hours after the hard reboot, ranked on a catalogue that had lost 889 models, and put two lanes on a paid provider until the 20th

`model-autoroute-apply` is the only weekly timer on the gateway. It rebuilds the whole routing table from
the catalogue, the bench and the provider registry, installs it, verifies the tiers and keeps it. It
happened to land at **05:18:42 on 2026-09-13**, about three hours after the hypervisor was hard-rebooted -
and the state it read was still coming back.

Two things about that state are measured, not inferred:

    05:19:25  [!] the provider registry could not be read: Expecting value: line 1 column 1 (char 0)

and, from `rig-health`'s own daily line on either side of the reboot:

    Sep 12 06:10:13   catalogue: 1134 models from 17 services
    Sep 13 06:10:15   catalogue:  245 models from  7 services

## What is *not* claimed here

I cannot prove the reboot emptied `providers-registry.json` - I only have the error at 05:19 and a healthy
53 KB file two hours later. It is consistent with the crash-truncation pattern this rig has seen before,
but that is a hypothesis and the task should not be written as if it were established.

I also want to be precise about the 889 models, because it is easy to over-read: almost all of them belong
to providers in state `not_added` (`zenmux`, `deepinfra`, `cline_pass`, `huggingface`, `novita`, `vercel`,
`kilo`, `ollama_cloud`). Those are *candidates* the catalogue enumerates, not routable deployments. Losing
them does not take a single route away. **It changes what the planner had to choose from.**

## What *is* claimed, and is checkable in one command

The run's own `changed:` block:

    review:    ling-3.0-flash-sante:free  ->  deepseek-v4.1-flash
    reasoning: deepseek-v4.1-flash        ->  glm-5.3

Both of those are opencode (`api_base: https://opencode.ai/zen/go/v1`, `paid_on: true`). `rig-health`
independently flagged both on its next run, and had flagged neither on the 11th or the 12th. The
config is live, is serving (`reasoning | openai/glm-5.3 | success | 4` since 02:22 UTC), and the timer
that would revisit it does not fire again until **2026-09-20**.

## Why this is worth a person's time rather than a shrug

Read together with the sibling finding
(`overseer-opus-2026-09-13-every-non-gemini-deployment-prices-at-zero-...`), the consequence is not just
"two lanes cost money". It is that these two lanes now run on the one provider whose consumption the
gateway's dollar accounting cannot see at all, for seven days, because a weekly job caught the rig at its
worst minute. The reboot fallout is the trigger; the *design* issue behind it is that a weekly, config-
rewriting job has no precondition on the health of the inputs it ranks.

A cheap, separate improvement someone may want to file on its own: `model-autoroute-apply` printed
`the provider registry could not be read` and then carried on to install a new config anyway. Refusing to
apply a weekly re-plan when a required input failed to parse would have avoided this entirely.

---

> A draft, not a task. Written by an Opus overseer pass on 2026-09-13 from live measurement on LXC 104,
> not from a digest. The journal lines and file mtimes quoted above are real output. The causal link
> between the reboot and the empty registry is explicitly *not* proven - check it before repeating it.
