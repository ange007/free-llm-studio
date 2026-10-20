# -*- coding: utf-8 -*-
"""The model at the head of the agent tiers answers with rubbish, and the rescue lane is the same model.

What the owner saw in a room tonight, in this order:

    ↩️ Розмова спинилась на обірваній відповіді — попросив продовжити.
    Тричі виклик інструмента приходив текстом, тобто крок губився. Перевів цю розмову на запасний
    рівень (code-was) - він зміряний і викликає інструменти надійно.
    🤖 агент: <unk><unk><unk>… :: ( (,, -,,, with,, . (Nameom ,. Script度 …

Three facts behind it, measured here:

* the room runs on `litellm_proxy/reasoning`, because a conversation keeps the lane it was created with -
  switching the profiles to `plan` changes new rooms only;
* `reasoning`, `code` **and** `code-was` all point at
  `nvidia_nim/nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`, so the bridge's rescue moved the room from
  that model to that same model;
* the gateway counted 247 of its calls in six hours as **successful**: it answers HTTP 200 with tokens that
  are not text, which no failure-based check can see.

This is the second recorded failure of that model on agent work - the policy's own comment records the first
(2026-09-04: three test files written against invented namespaces, 10 failures out of 22). Two measured
failures of the same kind are a decision, not a coincidence, so it leaves the agent tiers. It stays in `fast`
and `bulk`, where the output is a title or a summary and its capacity is worth keeping.
"""
import io

POLICY = "/etc/litellm/providers.yaml"
KEY = "nemotron-3-nano-omni"

text = io.open(POLICY, encoding="utf-8").read()
if "  %s:" % KEY in text:
    raise SystemExit("  already denied")
if "\ndeny:\n" not in text:
    raise SystemExit("  [!!] no deny block")

ENTRY = """  %s:
    # Answers 200 with tokens that are not text. Measured 2026-09-07: a room on `reasoning` produced
    # `<unk><unk>…` and mixed-script rubbish, the provider truncated the stream three times, and the tool
    # call arrived as prose - while the gateway logged 247 successful calls in six hours, so nothing that
    # counts failures could see it. Second recorded failure of this model on agent work: on 2026-09-04 it
    # wrote three test files against invented namespaces (10 of 22 tests failed).
    # Left in `fast` and `bulk`: there the output is a title or a summary, and the capacity is worth having.
    reason: answers with non-text tokens on agent work (2026-09-07); invented namespaces (2026-09-04)
    tiers: [code, review, reasoning, plan, plan-paid]
""" % KEY

io.open(POLICY + ".bak-denynano", "w", encoding="utf-8").write(text)
io.open(POLICY, "w", encoding="utf-8", newline="\n").write(
    text.replace("\ndeny:\n", "\ndeny:\n" + ENTRY, 1))
print("  nemotron-3-nano-omni denied for the agent tiers")
