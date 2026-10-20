---
id: rig-canvas-20-native-migration-phase-0-1
project: free-llm
source: owner-request
severity: major
evidence:
  - "owner chose the full 7-phase native-canvas-capabilities migration (plan on file: smooth-orbiting-snowglobe.md), not a narrow patch, and to do LiteLLM's upgrade now rather than deferring it"
  - "the building agent's own rollback note caught a real error in the plan before acting on it: the plan's rollback string (uv tool install litellm==1.79.0) would have been a 20-version downgrade past migrations already applied, and would drop the [proxy]/prisma/google-cloud-aiplatform extras a running proxy needs - the corrected string is recorded in the real rollback doc"
  - "verified independently by the parent session, after the building agent stalled: litellm --version reports 1.99.0 (not 1.98.0 as the plan guessed - the real current release moved), systemctl is-active litellm = active, /health/readiness = 200, and a live /v1/chat/completions call against the reasoning lane answered normally"
  - "real safety net confirmed on disk: /var/backups/litellm/litellm-20260910-2212.pre-native-migration.dump (24007156 bytes, pg_dump custom format, 395 TOC objects, 72 TABLE DATA entries, sha256 recorded), /var/backups/litellm/configs-20260910-2212/ (config.yaml, providers.yaml, strip_thinking.py), and /var/backups/litellm/ROLLBACK-20260910-2212.md with the corrected restore procedure for both the package and the database"
acceptance: "LiteLLM is running 1.9x with every lane answering, a proven rollback procedure exists and is provably correct (not merely written), and strip_thinking.py's three questions - what can move to declarative litellm_params, whether async_pre_call_deployment_hook now fires, whether the markup-stripping half still needs to stay - are each answered before Phase 2 begins"
generated_by: owner-request
---

# Phase 0 and Phase 1 of the native migration: the upgrade landed; the building agent stalled after

The upgrade itself succeeded and is stable. The agent that did it stalled on an unrelated infrastructure
fault (an API-server connectivity interruption, then a full PC reboot) partway through investigating
`strip_thinking.py`'s three questions - the risky part of this pass was already done and verified before
that happened.

## What Phase 0 produced, verified on disk

```
/var/backups/litellm/litellm-20260910-2212.pre-native-migration.dump   24007156 bytes
/var/backups/litellm/configs-20260910-2212/{config.yaml,providers.yaml,strip_thinking.py}.20260910-2212
/var/backups/litellm/ROLLBACK-20260910-2212.md
```

The rollback doc is worth reading in full before anyone acts on it, but its central finding: the plan's
own rollback string was wrong twice over (a 20-version downgrade past applied migrations, and dropping
extras the proxy needs to start at all). The corrected string is recorded in the doc itself, along with the
database and config restore procedures and an explicit note that `model-plan` rewrites `config.yaml` on
its own ~30-minute timer, so a hand-restored config will be overwritten by the next pass unless
`litellm-reload` is used to apply it deliberately.

## What Phase 1 produced, verified independently after the stall

```
$ litellm --version           LiteLLM: Current Version = 1.99.0
$ systemctl is-active litellm active
$ curl .../health/readiness    200
$ POST /v1/chat/completions {"model":"reasoning",...}   -> 200, real completion
```

The plan guessed the target as 1.98.0; the real current release had moved to 1.99.0 by the time this ran -
noted here so nobody is confused by the mismatch later.

## What Phase 1 did **not** finish, and is why this file stays open

The agent's last words before the stall were about testing `async_pre_call_deployment_hook` "against the
exact interpreter the service uses" - i.e., it was mid-way through the third of the plan's three
`strip_thinking.py` questions:

1. Can the `max_tokens` floor and `reasoning_effort: high→low` move from the hook into specific
   deployments' own `litellm_params` (declarative, no hook)? **Not yet determined.**
2. Does `async_pre_call_deployment_hook` actually fire now, where it was dead in 1.79? **Not yet
   determined** - this is exactly the check that was running when the agent stalled.
3. The markup-stripping half (`</function>`, `</tool_call>`) stays as-is per the plan regardless of the
   above two answers.

## Why this wasn't re-dispatched immediately

A separate, higher-priority live-stability issue surfaced right after this stall (12 `litellm.service`
restarts in 12 hours, a pre-existing `model-repair` bug rolling back healthy configs, a crashing
`model-daily-cap`, and Telegram notification spam) - unrelated to this migration, but touching the same
automation layer (`model-plan`/`model-repair`'s write-and-reload cycle) that Phase 2 would also touch.
That gets fixed first, on its own, before Phase 2 starts building on top of it - starting Phase 2 while
that layer is being actively patched by a second agent risked exactly the kind of collision this rig's own
patch discipline exists to avoid.

## Next

Once the live-stability pass is verified, resume here: finish the two open `strip_thinking.py` questions,
then move to Phase 2 (native canvas config via compose env - `OH_CONVERSATION_WORKTREE_ROOT`,
`OH_MAX_CONCURRENT_RUNS`, the webhook env vars) per the plan.

---

# Closed 2026-09-12: all three `strip_thinking.py` questions answered on the live 1.99.0

Measured on LXC 104 against the running proxy (`litellm --version` = 1.99.0, `systemctl is-active` =
active). Nothing about the gateway's behaviour was changed: the only edit installed is to the hook's
comments and docstrings, because two of them asserted the opposite of what 1.99.0 actually does.

## 1. Declarative migration: **no - it is impossible by construction, not merely unnecessary**

A `max_tokens` floor and a `reasoning_effort: high→low` downgrade cannot become static `litellm_params`,
because `litellm_params` are *defaults the request overrides*, and both of these exist precisely to
override what the client sent.

Live proof (the `cheap` alias carries `max_tokens: 4096` in its `litellm_params` and is deliberately not
an `AGENT_TIERS` prefix, so the hook never touches it):

```
cheap, request max_tokens=8    -> finish_reason=length,  completion_tokens=5,   text_len=0
cheap, request omits max_tokens-> finish_reason=stop,    completion_tokens=1622
```

The request's `8` beat the config's `4096`; with the request silent, the config's value acted as the
ceiling. The same thing seen from the other end, by a temporary deployment-level probe printing the
merged kwargs just before the call leaves for the provider:

```
strip_thinking: SCRATCH-DEPLOYMENT-HOOK fired model=gemini/gemma-4-31b-it ... max_tokens=200
```

- request said 200, deployment config says 4096, the provider got 200.

Why, in the source (`/root/.local/share/uv/tools/litellm/lib/python3.12/site-packages/litellm/`):

- `router.py::_acompletion` builds `input_kwargs = {**litellm_params, "messages": ..., **kwargs}` - the
  request's `kwargs` are spread *last* and therefore win.
- `router.py::_update_kwargs_with_default_litellm_params` adds defaults with `kwargs.setdefault(...)` -
  again, only where the request is silent.

So a declarative entry can lower a ceiling for a silent client; it cannot raise a floor over a client
that named a number. Both lines stay as code in `async_pre_call_hook`, and the hook now says so with the
measurement attached rather than as an assertion.

Worth knowing for whoever reads the floor's logs next (**not** changed here, out of this task's
boundary): in 7 days of journal, the floor fires overwhelmingly on *probe* traffic - `200` is
`model-repair`'s probe budget, `16`/`8` come from `tool_probe.output_floor()` paths - e.g.
`code-fb4 - стеля виходу 16 -> 16384` 173 times. The `reasoning_effort` downgrade, by contrast, is all
live agent traffic (`plan` 776, `reasoning` 391, `code` 305 in the same window) and no rig tool sends
`reasoning_effort` at all, so its source is the canvas.

## 2. `async_pre_call_deployment_hook`: **it fires on 1.99.0** (it did not on 1.79)

A temporary hook that only printed was installed, the proxy restarted with `litellm-reload --force
--now`, two real requests were made, and the journal was read:

```
Sep 12 22:35:43 strip_thinking: SCRATCH-DEPLOYMENT-HOOK fired model=gemini/gemini-3.1-flash-lite
                 call_type=CallTypes.acompletion max_tokens=16384 reasoning_effort=low
Sep 12 22:35:46 strip_thinking: SCRATCH-DEPLOYMENT-HOOK fired
                 model=nvidia_nim/nvidia/nemotron-3-super-120b-a12b call_type=CallTypes.acompletion
```

13 calls in one minute, each naming the *deployment* rather than the alias. In 1.99 it is dispatched
from `utils.py::wrapper_async` (`utils.py:1681`, `modified_kwargs = await
async_pre_call_deployment_hook(kwargs, call_type)`) for every async call once a deployment is chosen.

The instrumentation was removed the same way it was installed and the service has since restarted, so
neither the file nor the running process carries it (`grep -c SCRATCH-DEPLOYMENT-HOOK` = 0 on disk, 0
in the journal after the restart at 22:46:13).

What this does **not** mean: the floor and the downgrade should not move into it. They are keyed on the
alias (`AGENT_TIERS` - `plan`, `code`, …) and the deployment hook is past that point; it sees
`gemini/gemini-3.1-flash-lite`. The request also has to be corrected before `enable_pre_call_checks`,
which inspect `max_tokens` while choosing.

What it *does* mean: the reason the hook was deleted is gone, and with it the excuse for half of this
file being unreachable - see below and `rig-model-25`.

## 3. Markup stripping: **still needed, and both leakers are still in the live config**

Not assumed - correlated. The strip fired twice in 40 days of journal (retention reaches 2026-08-03),
and each event was matched to the deployment that answered in that second, via `LiteLLM_SpendLogs`:

| journal event (EEST) | spend-log row (UTC) | deployment | still in config.yaml? |
|---|---|---|---|
| Sep 04 01:14:57 `прибрано розмітку … (278 символів)` | `startTime 2026-09-03 22:14:57.505` | `nvidia_nim/nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` (group `reasoning`) | yes - lines 347, 357 |
| Sep 08 22:00:57 `прибрано розмітку … (25 символів)` | `endTime 2026-09-08 19:00:57.46` | `nvidia_nim/nvidia/nemotron-3-super-120b-a12b` (group `reasoning-fb1`) | yes - 9 deployments, it is the head of `code`, `review` and `reasoning` |

`providers.yaml` independently carries the note `nemotron-3-nano-omni: answers with non-text tokens
(2026-09-04, 2026-09-07)` for the first one. The second is the busiest model on the rig. Left exactly
as it was, per the plan.

## Found while measuring, filed separately

Half of `strip_thinking.py` - the half its module docstring is *about* - never runs. An `ast` pass over
the file shows `_reasons`, `_room_to_answer`, `_keeps_reasoning`, `_strip` and `_flatten_foreign_calls`
with zero load-references, and `_has_signature`/`_as_text` reachable only from `_flatten_foreign_calls`.
It was the body of the `async_pre_call_deployment_hook` that was deleted as dead on 1.79. That is now a
decision with two live options rather than a fact, so it is its own task:
`rig-model-25-strip-thinking-half-is-dead-code.md`.

## Verification after the edit

- `llm-verify`: all 13 lanes answered (`plan`, `plan-paid`, `reasoning`, `review`, `bulk`, `mistral`,
  `devstral`, `agent`, `fast`, `code`, `gemini`, `vision`, `smart-reserve`).
- `/health/readiness` = 200, `systemctl is-active litellm` = active.
- `llm-stats 1`: traffic flowing across ~30 alias/model pairs, no new class of failure - the only
  failures in the window are the already-tracked `plan-paid`/`ollama` ones.
- `model-watch --always` run alongside; the hook change is comments-only, and the AST of the file before
  and after the patch is identical once docstrings are blanked (the patch script refuses to install
  otherwise).
- Rollback, if it is ever wanted: `/etc/litellm/strip_thinking.py.bak-deployment-hook-fires-on-199` is
  the byte-for-byte previous file, and Phase 0's `/var/backups/litellm/ROLLBACK-20260910-2212.md`
  remains the procedure for the package and the database.
