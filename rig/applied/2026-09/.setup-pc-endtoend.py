# -*- coding: utf-8 -*-
"""Quote the end-to-end run, and the two things it taught, on the page a Windows reader will follow.

`llm-claude --show` proves configuration, not routing. What the task's acceptance asks for is an agent that
starts and answers with nothing typed, so that is what is quoted here - a real `claude -p` through the
launcher, on the `lane` alias, with the gateway's own view of what it cost.

Two facts came out of that run and belong next to it:

* the cost Claude Code prints is its own estimate against Anthropic's price list, not what happened. It said
  0.137 USD; the gateway's key shows `spent 0.0`, because a free model bills zero. Without this note the
  first reader to look at that number will think the free routing does not work;
* `-p "prompt"` did not reach the agent at all until the launcher stopped declaring parameters. A
  `[Parameter()]` attribute makes a PowerShell script an advanced function, and `-p` then uniquely
  prefix-matches the common parameter `-PipelineVariable`, which eats the next token. Anybody writing their
  own wrapper will hit exactly this, so it is written down rather than left as a fixed bug.
"""
import io

PAGE = "/mnt/mega/free-llm/SETUP-PC.md"
text = io.open(PAGE, encoding="utf-8").read().replace("\r\n", "\n")

ANCHOR = """The key lives in `client.env` and nowhere else: not in the environment of your shell, not in its history."""

BLOCK = """That is configuration. The proof that it *routes* is an agent that starts and answers with nothing typed -
measured 2026-09-08 on this workstation:

```
> llm-claude -p "reply with the single word ready" --max-turns 4 --output-format json
{"type":"result","subtype":"success","is_error":false,"num_turns":3,"result":"ready",
 "duration_ms":62729,"total_cost_usd":0.137313,
 "modelUsage":{"lane":{"inputTokens":44421,"outputTokens":270,"contextWindow":200000}}}
```

**Ignore `total_cost_usd`.** It is the client's own estimate against Anthropic's price list for a model that
was never called. The gateway's answer for the same session, from the key itself:

```
> workstation-key --name pc
  alias     pc
  rpm       60 | budget 2.0 USD / 30d | spent 0.0
```

`spent 0.0` is the real number: a free lane bills zero, which is the whole point. The 2 USD budget is a
tripwire - if it ever moves, something is routing to a paid model and the key stops instead of the bill
growing.

Sixty-two seconds for one word is also real, and normal for a free reasoning head: it thinks out loud first.
If that matters for a particular task, `--lane fast` picks the quick lane for one session.

If you write your own PowerShell wrapper, know this one: do **not** declare parameters for the arguments you
pass through. A `[Parameter()]` attribute turns the script into an advanced function, which brings
PowerShell's common parameters with it - and `-p` then uniquely prefix-matches `-PipelineVariable` and
swallows the next token. `llm-claude -p "..."` reached Claude Code as a bare `--print` with no prompt until
the launcher was changed to read `$args` and take the agent name from an environment variable.

"""

if "Ignore `total_cost_usd`" in text:
    print("  the page already quotes the end-to-end run")
else:
    assert ANCHOR in text, "the anchor paragraph is not as expected"
    io.open(PAGE, "w", encoding="utf-8", newline="\n").write(text.replace(ANCHOR, BLOCK + ANCHOR, 1))
    print("  SETUP-PC.md quotes the end-to-end run, the real cost and the -p trap")

print("  %d lines" % len(io.open(PAGE, encoding="utf-8").read().splitlines()))
