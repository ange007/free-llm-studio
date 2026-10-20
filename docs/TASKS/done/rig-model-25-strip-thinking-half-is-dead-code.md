---
id: rig-model-25-strip-thinking-half-is-dead-code
project: free-llm
source: rig-canvas-20
severity: minor
depends_on: []
evidence:
  - "an `ast` pass over the live `/etc/litellm/strip_thinking.py` (2026-09-12) lists five module-level
    functions with zero load-references anywhere in the file: `_reasons`, `_room_to_answer`,
    `_keeps_reasoning`, `_strip`, `_flatten_foreign_calls`. `_has_signature` (2 references) and `_as_text`
    (1) are reachable only from `_flatten_foreign_calls`, so they are dead too, transitively. The
    constants `STRIP_KEYS`, `STRIP_PART_TYPES`, `KEEPERS`, `REASONERS` and `NL` are each referenced only
    by those functions."
  - "the module docstring - 20 lines, the longest and most carefully written explanation in the file -
    describes exactly this half: stripping `thinking_blocks`/`reasoning_content` for providers that answer
    400 on them, and flattening another vendor's tool calls into prose so Gemini can resume a fallback
    chain. None of it runs. The class below implements only the output floor, the `reasoning_effort`
    downgrade, markup stripping and out-of-schema argument trimming."
  - "it was the body of `async_pre_call_deployment_hook`, removed while that callback was dead on LiteLLM
    1.79. That reason expired: on 1.99.0 the callback fires - measured 2026-09-12, 13 calls in one minute,
    dispatched from `utils.py::wrapper_async` (`utils.py:1681`), each naming the chosen deployment
    (`gemini/gemini-3.1-flash-lite`, `nvidia_nim/nvidia/nemotron-3-super-120b-a12b`). Full measurement in
    docs/TASKS/done/rig-canvas-20-native-migration-phase-0-1.md."
  - "the failure it was written against has not recurred: `journalctl -u litellm` back to 2026-08-03 holds
    232 occurrences of «Function call is missing a thought_signature in functionCall parts», the last on
    2026-08-19 - none in the 24 days since the code stopped running. So the rig currently pays nothing for
    the gap, and nothing proves the code would still be correct if switched back on."
  - "Gemini is not hypothetical on this gateway: `plan`'s primary deployment is
    `gemini/gemini-3.1-flash-lite`, and Gemini deployments sit in several fallback chains, which is the
    shape that produced the 400 in the first place (a fallback asked to continue a history whose tool calls
    were made by NIM or a subscription model and therefore carry no `thought_signature`)."
acceptance: "strip_thinking.py contains no function that cannot run: either the Gemini half is wired back
into async_pre_call_deployment_hook and proven to work by a real two-turn tool-call conversation that
starts on a non-Gemini deployment and finishes on a Gemini one, or it is deleted together with the part of
the module docstring that describes it, with the explanation preserved in a task file and in
/usr/local/bin/retired/ with its .why"
generated_by: rig-canvas-20
---

# Half of `strip_thinking.py` is a careful explanation of something that does not happen

The file's own stated principle - *«код, який не може виконатись, гірший за відсутній: його читають як
місце, де живе поведінка»* - is currently violated by the file itself, and by its largest comment.

## What is actually live, and what is not

Live, in `StripThinking`:

* `async_pre_call_hook` - the `max_tokens` floor (`MIN_OUT`) and `reasoning_effort: high→low`, keyed on
  `AGENT_TIERS`. (Proven irreducible to declarative `litellm_params` in rig-canvas-20 - the request always
  overrides a deployment default, so a floor can only exist as code.)
* `async_post_call_success_hook` - markup stripping (`</function>`, `</tool_call>`, …) and trimming tool
  call arguments to the keys the request's own schema allows.

Not live, though the module docstring is about it:

```
_reasons              0 load-references   <-- never used
_room_to_answer       0                   <-- never used  (an older copy of the floor logic)
_keeps_reasoning      0                   <-- never used
_strip                0                   <-- never used  (drops thinking_blocks/reasoning_content)
_flatten_foreign_calls 0                  <-- never used  (the Gemini fallback fix)
_has_signature        2                   (only from _flatten_foreign_calls)
_as_text              1                   (only from _flatten_foreign_calls)
```

`_room_to_answer` is worth calling out separately: it is a *second, divergent* implementation of the live
floor - same `MIN_OUT`, different print text, no `AGENT_TIERS` check, operating on `kwargs` rather than
`data`. Whichever way this task goes, that one is simply stale and should not survive it.

## The decision this task exists to make

Two honest options, and the point is to pick one **with a measurement**, not by taste:

1. **Wire it back.** The callback it was written for works again on 1.99.0. Re-attaching
   `async_pre_call_deployment_hook` puts the provider name back in scope, which is the one thing the
   proxy-level hook cannot see. Cost: it is a real behaviour change on live traffic, on the busiest path,
   and it has to be proven by a conversation that starts its tool calls on a non-Gemini deployment and
   then continues on a Gemini one - not by the code merely loading.
2. **Delete it.** 24 days without the failure it guards against is a fair argument that routing, not this
   code, is what keeps the chain healthy now. Cost: the knowledge in the docstring is real and was paid
   for twice; it must survive the deletion, in a task file and in `/usr/local/bin/retired/` with its
   `.why`, or the next person will rediscover it the expensive way.

Doing neither is the only option that is certainly wrong, and it is the current state.

## Not part of this

The duplicated `MIN_OUT = 16384` (assigned twice, at both ends of the constants block) is harmless today
only because `tool_probe.py::_hook_constant` evaluates the *last* assignment it finds. Both copies agree,
so nothing is broken - but `tool_probe.py` parses this file's source text for `MIN_OUT` and `AGENT_TIERS`,
so whoever edits the constants block has to keep those two names exactly where a source-text parser can
still find them.

## Resolved 2026-09-13 - deleted, live, on the rebooted rig

Option 2 (delete). The rig had been down for hours (NFS-hard-deadlock incident) and this was the first
live pass since the investigation above; everything below was measured against the running gateway on
LXC 104, not inferred.

**Removed**, confirmed via `ast` against the live file immediately before patching: `_reasons`,
`_room_to_answer`, `_keeps_reasoning`, `_strip`, `_flatten_foreign_calls`, `_has_signature`, `_as_text`,
and the constants `NL`, `STRIP_KEYS`, `STRIP_PART_TYPES`, `KEEPERS`, `REASONERS`. Zero references to any
of these names remain in `/etc/litellm/strip_thinking.py` (`grep -c` for each returns 0), and an AST
source-segment comparison of the retained functions (`_schema_keys`, `_free_form`, `_clean_markup`,
`async_pre_call_hook`, `async_post_call_success_hook`) against the pre-patch file showed them
byte-for-byte unchanged.

**`MIN_OUT`/`AGENT_TIERS` untouched**, as required: `grep -c 'MIN_OUT = 16384'` on the live file still
returns 2, `AGENT_TIERS` is still a bare top-level assignment in the same place, and
`tool_probe.py::_hook_constant` was exercised directly after the patch - `MIN_OUT` -> `16384`,
`AGENT_TIERS` -> `('code', 'review', 'plan', 'reasoning', 'smart', 'deep-review', 'devstral', 'mistral')`.

**Preserved**, per the acceptance criterion: the full removed source, verbatim, at
`/usr/local/bin/retired/strip-thinking-gemini-flatten.py` on the gateway host (parses standalone with
`ast.parse`), with its `.why` beside it; the module docstring was rewritten to describe only what the file
does now, plus the measurement that justified the removal (232 occurrences of the 400 before 2026-08-19,
0 in the 24+ days since); and this task file.

**Patch script**: `rig/strip-thinking-half-is-dead-code.py` - idempotent (a second run against the
already-patched file printed "вже застосовано" and exited 0 without touching it), `ast.parse`s the new
source before writing, writes via a temp file + `fsync` + `os.replace`, and left
`/etc/litellm/strip_thinking.py.bak-model-25-strip-thinking-dead-half` beside the live file. Tested first
against a throw-away copy inside the container (byte-identical, modulo a Windows-vs-Linux line-ending
artifact in local-only testing, to the version installed for real).

**Service restarted and verified healthy**: `litellm-reload --force` (the plain digest check only covers
`config.yaml`/`providers.yaml`, not this hook, so `--force` was needed) restarted `litellm.service` at
`2026-09-13 03:09:00`; `/health/liveliness` returned `200`; `journalctl` since the restart shows no
`strip_thinking`-related error, only a pre-existing, unrelated `codestral-latest` / `inclusionai/...`
"LLM Provider NOT provided" config issue that already had **1075** occurrences going back to 2026-08-03 -
not a regression. `llm-verify` across all 13 lanes (`plan`, `plan-paid`, `reasoning`, `review`, `bulk`,
`mistral`, `devstral`, `agent`, `fast`, `code`, `gemini`, `vision`, `smart-reserve`) exited `0` with no
failures.

**Both surviving live behaviours fired**, proven by a direct request through the running proxy
(never printing the master key, read the same way `llm-verify` reads it, from `/etc/litellm/.env`) and
matched in the journal:

```
strip_thinking: code - стеля виходу 8 -> 16384, інакше відповідь обрізає
strip_thinking: code - міркування high -> low
```

The repo mirror `devtools-stacks/litellm/strip_thinking.py` (kept identical to the live file per
`rig-repo-31`) was updated to match in the same change.
