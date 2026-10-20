# -*- coding: utf-8 -*-
"""Carry health.json to the panel host, and record today's capacity findings in rig-model-04.

The carrier already moves the registry, the provider state and the request/result files. `health.json` is
the same kind of thing - written on the gateway, read by a person on the panel - and without it the answer
to "why is this model low in the queue" stays on a host nobody looks at.

`rig-model-04-more-free-capacity` gets what today measured, because two of its assumptions were wrong:

* LLM7 was counted as ~12-25 agent steps a day. It is now the primary of the `fast` lane and a fallback in
  five chains, and the reason it was invisible was five separate faults in our own tooling, not its
  allowance;
* OpenRouter was treated as capacity without a ceiling. Its free tier is **one allowance across all `:free`
  models** - and we spent the day at five times it: 4,818 attempts, 4,196 refusals, 622 answers.
"""
import io
import os

# ---------------------------------------------------------------- the carrier
CARRIER = "/usr/local/bin/provider-request-carry"
text = io.open(CARRIER, encoding="utf-8").read().replace("\r\n", "\n")

if "health.json" in text:
    print("  the carrier already moves health.json")
else:
    # Carried exactly like the provider state: pulled from the gateway, written into the mirror.
    OLD = None
    for anchor in ('providers-state.json', 'provider state carried'):
        if anchor in text:
            OLD = anchor
            break
    if not OLD:
        print("  [!!] the carrier does not look as expected - health.json not wired")
    else:
        marker = "provider state carried"
        index = text.find(marker)
        line_start = text.rfind("\n", 0, index)
        # Find the block that pulls providers-state.json and copy its shape for health.json.
        block_start = text.rfind("\n", 0, text.rfind("providers-state.json", 0, index))
        block = text[block_start:text.find("\n", index) + 1]
        new_block = (block.replace("providers-state.json", "health.json")
                          .replace("provider state carried", "route health carried"))
        text = text[:text.find("\n", index) + 1] + new_block + text[text.find("\n", index) + 1:]
        io.open(CARRIER + ".bak-health", "w", encoding="utf-8").write(
            io.open(CARRIER, encoding="utf-8").read())
        io.open(CARRIER, "w", encoding="utf-8", newline="\n").write(text)
        print("  the carrier moves health.json alongside the provider state")

# ---------------------------------------------------------------- the task file
PATH = "/mnt/mega/free-llm/docs/TASKS/rig-model-04-more-free-capacity.md"
if not os.path.exists(PATH):
    print("  rig-model-04 is not where this expects it")
    raise SystemExit(0)

text = io.open(PATH, encoding="utf-8").read().replace("\r\n", "\n")
BLOCK = """
## 2026-09-08: where the capacity actually went

Two of this file's assumptions were wrong, and both were about our own tooling rather than about providers.

**LLM7 was not a small provider - it was an invisible one.** It is enabled, marked free and has a documented
million tokens a day, and it appeared in **no chain at all**. Five faults, each invisible on its own:

1. `model-probe`'s endpoint table was nine hand-written entries and LLM7 was not among them, so
   `model-context-bench llm7:codestral-latest` answered `unknown service` - and an unranked model earns a
   place only through our own measurement at agent size. No endpoint, no measurement, no route. The table is
   built from the registry now: **46 endpoints**.
2. `provider-discover` never wrote `free` on the rows it enrolled, and LLM7 prints 0.01 per 1M tokens next
   to models that answer on a free token - so the planner read a price and concluded "paid provider with
   paid requests off".
3. `provider_request_cap: llm7: 200` - the policy believed it accepted requests of 200 tokens. Measured:
   200, 1k, 4k, 8k, 16k and **30k all answer** (0.5-2.5 s); 60k is refused as a context window. The cap is
   30,000 now.
4. traffic was attributed by the first segment of the model name, which is `openai` for all twenty-three
   OpenAI-compatible providers - so its calls landed in a bucket nobody reads, and the panel said "waiting"
   about a provider that was answering.
5. and in my own patch for (1), `io` was not imported and a bare `except Exception` swallowed the
   `NameError`: eight endpoints instead of forty-six, silently.

Result: `llm7 | codestral-latest` is the primary of `fast` and a fallback in five chains, `provider-state`
reads `working 6/0`. Its real shape, measured: 3 of 44 models answer on a free token, the 40-per-minute limit
is enforced **per second** so a burst reads as 429, and `mistral-Nemo-Instruct-2407` refuses tools (denied on
this provider).

**OpenRouter's free tier is one allowance, not one per model.** Today: 4,818 attempts, 4,196 refusals, 622
answers - five times the documented 1,000 requests a day for an account with credits. Nothing compared the
day's traffic with `capacity[basket]`, so the chains kept routing there and every step paid a 429 before
falling through. `model-daily-cap` now parks a refusal storm (200+ failures with under 10% answers) and
pauses a basket whose shared daily allowance is spent, both without probing - a spent window is a fact about
a clock, and a request sent to find out is one more error in the log.

**And a new tool for the general case**: `model-health` sorts every failure into `throttled`, `too_big`,
`payment`, `gone`, `broken` or `other`, and only `broken` counts against a model. It keeps a 24-hour health
per route (`(ok+1)/(ok+broken+2)`, and 1.0 when nothing broke) which the planner multiplies the score by, so
a flaky model drifts down the queue rather than being banned; and it rests a route for 30 minutes when it
broke five times in half an hour, answered nothing, and the same model answered nowhere else. It refuses to
write a rest that would leave a lane with no head. First run over a real day: 37 routes, **zero** broken
attempts - today's four thousand failures were all windows, which is exactly the distinction the tool exists
to make.

### What is still missing, and needs a person

* **SambaNova**: no key. Its free developer tier is also gone - the page we linked answers 404 and
  `cloud.sambanova.ai/plans/pricing` prices per token, so it is a paid reserve now, not free capacity.
* **Cerebras**: key present, 402 on every model - the account needs billing enabled before its free tier
  answers. 16 attempts today, all refused.
* **W&B Inference**: recorded as `unknown` rather than free, because nobody has verified it serves anything
  without a card. One key and one probe would settle it.
"""

if "where the capacity actually went" in text:
    print("  rig-model-04 already carries today's findings")
else:
    io.open(PATH, "w", encoding="utf-8", newline="\n").write(text.rstrip() + "\n" + BLOCK)
    print("  rig-model-04 records what became capacity and what still needs a person")
