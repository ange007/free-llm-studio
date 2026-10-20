---
id: rig-canvas-2026-09-15-the-canvas-model-info-probe-fails-254-times-a-day-and-says-nothing
project: free-llm
source: failure-attribution pass, 2026-09-15
severity: major
related:
  - overseer-opus-2026-09-13-the-401s-are-the-panels-own-key-blob-not-a-deployment-credential
  - done/overseer-opus-2026-09-13-every-non-gemini-deployment-prices-at-zero-so-the-paid-ceiling-cannot-bind
evidence:
  - "254 of the day's 462 failures are one client making one call. `LiteLLM_SpendLogs` on 104, 24 h window ending 2026-09-15 19:13:58 UTC: 2294 calls, 462 failed. Grouping the three unattributed classes by `metadata->'error_information'->>'error_message'` accounts for **all of them with no residue**: `Exception` 151 = 146 `No api key passed in.` + 5 `Malformed API Key passed in. Ensure Key has \\`Bearer \\` prefix.`; `HTTPException` 61 = 61 `401: LiteLLM Virtual Key expected. Received=gAAA****…=`; `KeyNotFoundError` 47 = 47 `Authentication Error, Invalid proxy server token passed.` The 146 + 61 + 47 = 254 all carry an empty `model_group` - they die before a deployment is chosen, which is why `usage.json`'s day rows show them under alias `?`."
  - "All of them are `GET /v1/model/info`, and the pairing is exact rather than inferred. A script walking `journalctl -u litellm --since today` on 104 and pairing each `user_api_key_auth(): Exception occured - …` line with the access line that follows it: `129 401 /v1/model/info … No api key passed in.`, `37 401 /v1/model/info … Virtual Key expected. Received=<FERNET>`, `23 401 /v1/model/info … Invalid proxy server token`, `16 401 /chat/completions … Invalid proxy server token`, `1 401 /v1/models … Malformed API Key` (that last one from 192.168.1.162 itself, not the canvas). Route totals for the same day: `GET /v1/model/info` 250 × 200 and **191 × 401**."
  - "The client is the `agent-canvas` container, OpenHands v1.46.0. `tcpdump -i any -A \"tcp port 4000 and src host 192.168.1.232\"` on 104, 5 minutes on 2026-09-15 ~19:00 UTC, captured `GET /v1/model/info HTTP/1.1` with `User-Agent: python-httpx/0.28.1`. In the same capture `review-server` and the Telegram bridge are `python-requests/2.34.2` and the rig's own tools are `free-llm/1.0 (+https://github.com/free-llm; model routing gateway)`, so the user-agent separates them. `docker inspect agent-canvas` -> `ghcr.io/openhands/agent-canvas`, `OPENHANDS_BUILD_GIT_REF=refs/tags/v1.46.0`."
  - "One call site, three broken credentials. `openhands/sdk/llm/utils/model_info.py:103` (in the container, `/usr/local/lib/python3.13/site-packages/`): `response = httpx.get(f\"{base_url}/v1/model/info\", headers=headers)`, with `headers[\"Authorization\"]` set at line 100 only `if secret_api_key`. Reached from `openhands/sdk/llm/llm.py:2397`, `_init_model_info_and_caps()`, which passes `self.api_key`. So: `self.api_key` unset -> no header -> the 146; `self.api_key` still the at-rest Fernet ciphertext -> the 61; `self.api_key` a room key the gateway has since deleted -> the 47."
  - "The 401 is swallowed at debug level and the caller loses its model metadata. `model_info.py:144-149` catches everything into `logger.debug(f\"Error fetching model info from proxy: {e}\")` and returns `None`. `llm.py:2397-2410`: `self._model_info = get_litellm_model_info(...)`, then `_effective_max_input_tokens` is only filled `if … self._model_info is not None`. The fallbacks after the proxy attempt (`model_info.py:180-192`) look the lane up in LiteLLM's built-in cost map as the bare word - `code`, `plan`, `review` - and `done/overseer-opus-2026-09-13-every-non-gemini-deployment-prices-at-zero…` already measured 78 `register_model: model=<name> not in built-in cost map` warnings on one boot for exactly these names. The comment directly above the swallow reads `Make custom proxy aliases priceable so cost instrumentation does not silently record $0 (#4816)`."
  - "It is hourly-bursty because the probe is cached per hour, not per call. `model_info.py:170-176`: `cache_key = int(time.time() / 3600)` fed to an `@lru_cache`d function keyed on `(secret_api_key, base_url, model, cache_key)`. Minute-of-hour histogram from the journal for 2026-09-15: the ciphertext failures are 49 events in **8 distinct seconds** (bursts of ~12, the exact number of files in `/home/openhands/.openhands/profiles/`), at :06, :15, :28, :35. The keyless ones are 138 events over **70 distinct minutes**, i.e. a steady trickle rather than one enumeration."
  - "It costs the rig no provider capacity. Every one of the 254 is refused by the proxy's own auth check before routing - `died_before_routing` is 254 of 254 in the same query - so none of them reaches a provider or consumes a free-tier allowance. The cost is metadata, not quota."
  - "**The construction path is named, and it is one function.** `openhands/sdk/tool/builtins/vision_inspect.py:95`, `_candidate_vision_profiles()`, iterates every saved profile and builds *two* throwaway LLMs per profile: `LLM(model=model, base_url=summary.get(\"base_url\"))` (line 106 - **no api_key at all**), and, when that one is not vision-capable, `store.load(name)` (line 111 - **no cipher**, so `api_key` stays the at-rest Fernet ciphertext). Every `LLM` construction fires the probe: `llm.py:733` `@model_validator(mode=\"after\") _post_init` -> `_refresh_litellm_metadata()` (line 785) -> `_init_model_info_and_caps()` (line 791). Reproduced on demand in the live container, 2026-09-15 19:40:42 UTC, with a 20-minute pre-window measured empty: one call to `_candidate_vision_profiles()` produced **12 rows of `401: LiteLLM Virtual Key expected. Received=gAAA…` and 8 of `No api key passed in.`** in `LiteLLM_SpendLogs`, and returned `[]`. 12 = the number of files in `/home/openhands/.openhands/profiles/`; 8 rather than 12 because the SDK's own `@lru_cache` is keyed on `(secret_api_key, base_url, model, hour)` and the keyless constructions collapse onto 8 distinct `(model, base_url)` pairs while 12 distinct ciphertexts never collapse. The day's own table agrees exactly: 12 distinct `Received=gAAA****…=` values at 5 rows each = 60, i.e. five sweeps."
  - "**No rig configuration can switch it off.** `agent/base.py:590-600` attaches the tool when `not self.llm.vision_is_active() and has_vision_profile_available()`, and `has_vision_profile_available()` *is* the sweep. `vision_is_active()` is `not self.disable_vision and self._model_features().supports_vision` (`llm.py:2531`), and every lane on this rig is `litellm_proxy/<alias>`, which litellm cannot report as vision-capable - so the gate is true on every agent, on every conversation, forever. `include_default_tools` and `filter_tools_regex` are both applied *after* the gate. The sweep therefore runs, costs up to 20 refused HTTP requests, and returns `[]` every single time: measured `vision candidates: []`."
  - "**The consequence in the title is real; the one in the body is not.** Route totals on 104 for 2026-09-15: `GET /v1/model/info` **260 × 200** against **232 × 401**. The 200s are the rooms: an agent LLM carries a decrypted room key, its probe succeeds, and it gets its `max_input_tokens` and its price. Every failing call belongs to an object built inside `_candidate_vision_profiles()` and discarded two lines later. So no room is running unpriced because of this, and `$0` cost instrumentation is not a consequence of these 254. What is left is still worth fixing: 254 rows a day - a fifth of all traffic and more than half of all failures - that hid the 130 real ones, and a Fernet token from this rig's own at-rest store put on the wire as a bearer credential to another host, where the gateway quotes it back into `LiteLLM_SpendLogs` (masked) and from there into the MEGA-synced `usage.json` unless redacted."
acceptance: "One call to `_candidate_vision_profiles()` in the `agent-canvas` container adds **zero** rows to `LiteLLM_SpendLogs` whose `error_message` is `No api key passed in.` or starts with `401: LiteLLM Virtual Key expected` - measured the same way this task's own reproduction was (empty 20-minute pre-window, quoted counts before and after). Then, over a following full day, `usage.json`'s `failures.day` carries neither message. The `KeyNotFoundError` third of the original 254 is **not** in scope here: it was the room-key sweep and is closed in `done/rig-canvas-2026-09-15-a-room-key-is-deleted-while-the-room-is-still-using-it.md`. A fix must survive `docker compose up --force-recreate` and say in its own text how it is reapplied."
generated_by: failure-attribution pass
proposed_on: 2026-09-15
---

# One call the canvas makes fails 254 times a day, in three different ways, and tells nobody

Nearly a fifth of this gateway's traffic fails daily and the largest part of it has never been named.
Measured on 104 over the 24 h ending **2026-09-15 19:13:58 UTC**: 2294 calls, **462 failed**. Of those,
130 are genuinely exhausted free-tier capacity (a known, separate problem) - and **254 are one container
making one HTTP request**:

    reason              cause                                     n
    Exception           no Authorization header at all          146
    HTTPException       Fernet ciphertext sent as the key        61
    KeyNotFoundError    sk- key that is not in the key table     47
    ------------------------------------------------------------ 254   (residue: 0)

The class names are why nobody got here sooner. `Exception` is not a cause; the message underneath it
is. `docs/TASKS/done/rig-model-2026-09-15-a-failure-count-without-a-cause…` (filed from the same pass)
makes `usage.json` carry that message so the next reader does not need this file.

## One call site

`openhands/sdk/llm/utils/model_info.py:103`, in the `agent-canvas` container (OpenHands v1.46.0):

    if secret_api_key:
        headers["Authorization"] = f"Bearer {secret_api_key}"

    response = httpx.get(f"{base_url}/v1/model/info", headers=headers)

called from `llm.py:2397` (`_init_model_info_and_caps`) with `self.api_key`. The three buckets are three
states of that one variable:

| `self.api_key` is… | the proxy answers | n/day |
|---|---|---|
| unset | `Exception: No api key passed in.` | 146 |
| the stored Fernet ciphertext | `401: LiteLLM Virtual Key expected. Received=gAAA****…=` | 61 |
| a room key the gateway has deleted | `KeyNotFoundError: … not found in db` | 47 |

The middle row is already filed on its own as
`overseer-opus-2026-09-13-the-401s-are-the-panels-own-key-blob-not-a-deployment-credential`, whose
2026-09-15 update names the ten profile files whose `api_key` tails match the rejected values one to one.

## Why this is more than log noise

    except Exception as e:
        logger.debug(
            f"Error fetching model info from proxy: {e}", exc_info=True, stack_info=True,
        )

`model_info.py:144`. The function returns `None`, and `_init_model_info_and_caps` then leaves both
`_model_info` and `_effective_max_input_tokens` unset. The fallback path asks LiteLLM's built-in cost map
for the bare lane name - `code`, `plan`, `review` - and this rig's lane names are measurably not in it
(78 `not in built-in cost map` warnings on one boot, `done/overseer-opus-2026-09-13-every-non-gemini-
deployment-prices-at-zero…`).

So an affected agent runs **with no context-window figure and no price**, and the only trace is a
`logger.debug` line. The comment immediately above the swallow says the call exists so that "cost
instrumentation does not silently record $0". When it 401s, it silently records $0.

It costs no provider quota - all 254 are refused before routing - so this is a correctness and
observability problem, not a capacity one.

## What it does not appear to be

The keyless case is not the critic: `settings.json` has `verification.critic_enabled: false` and
`critic_api_key: null`, so that LLM is not being constructed. The condenser has no separate LLM
(`agent_settings.condenser` carries only sizes). `agent_settings.llm.api_key` is present (ciphertext).
The 138 keyless events spread over 70 distinct minutes, unlike the ciphertext bursts, so they are not one
enumeration - most likely an LLM built per conversation or per sub-agent from a document whose `api_key`
was dropped rather than decrypted. **Naming which construction path leaves it unset is the first piece of
work here**, and it is cheap: raise `model_info.py:144` from `debug` to `warning` and read one day.

## Why this was not fixed in the pass that found it

The defect is inside a vendored container image, so the options are an upstream fix, a pinned patch, or a
rig-side workaround - a judgement about how this rig should behave, not a one-line misconfiguration. The
third bucket (revoked room keys) is filed separately as
`rig-canvas-2026-09-15-a-room-key-is-deleted-while-the-room-is-still-using-it.md` because its cause is on
the rig's side of the line, in the room key lifecycle.

---

> Written 2026-09-15 from live measurement on LXC 104 and 109: `LiteLLM_SpendLogs`, `journalctl -u
> litellm`, a 5-minute `tcpdump` on port 4000, and the container's own installed source. Every count
> above is real output. No key value was printed, copied or decoded - the only key material quoted is
> LiteLLM's own mask.

---

# Update 2026-09-15, 20:00 UTC — the construction path is named, and one third of this is gone

## What was asked for is answered

This file said: *"Naming which construction path leaves it unset is the first piece of work here."* It
is one function, and it does not need a day of logs to see — it reproduces on demand.

`openhands/sdk/tool/builtins/vision_inspect.py:95`:

    def _candidate_vision_profiles() -> list[str]:
        store = LLMProfileStore()
        for summary in store.list_summaries():
            ...
            llm = LLM(model=model, base_url=summary.get("base_url"))   # no api_key at all
            if llm.vision_is_active():
                profiles.append(name); continue
            llm = store.load(name)                                     # no cipher: ciphertext stays
            if llm.vision_is_active():
                ...

and every `LLM(...)` validation calls the proxy, because `llm.py:733`'s `@model_validator(mode="after")`
ends in `_refresh_litellm_metadata()` -> `_init_model_info_and_caps()`. Run it once, in the live
container, against a twenty-minute window measured empty first:

    before (20 min):   (0 rows)
    $ docker exec -u openhands agent-canvas python3 -c \
        'from openhands.sdk.tool.builtins.vision_inspect import _candidate_vision_profiles;
         print("vision candidates:", _candidate_vision_profiles())'
      … [Profile Store] Loaded profile `bulk` … `code` … `fast` … `plan-paid` … `plan` …
        `reasoning` … `review-paid` … `review` … `roomkey-27193055` … `roomkey-53e0caf7` …
        `roomkey-7e80f8e9` … `roomkey-a82e6190`
      vision candidates: []
    after:
      msg                            | n  | latest
      401: LiteLLM Virtual Key exp…  | 12 | 2026-09-15 19:40:42.309
      No api key passed in.          |  8 | 2026-09-15 19:40:42.230

Twelve profiles, twelve ciphertext 401s, eight keyless ones — the keyless constructions collapse onto
eight distinct `(model, base_url)` pairs through the SDK's own hourly `lru_cache`, while twelve
distinct ciphertexts cannot collapse at all. That is why the day's table holds exactly twelve
`Received=gAAA****…=` values at five rows each: **five sweeps, sixty rows**, and the "bursts of ~12 in
8 distinct seconds" this file already measured.

And it never finds anything. `[]` is not bad luck: every profile on this rig is `litellm_proxy/<lane>`,
which litellm cannot report as vision-capable, so the answer is `[]` on every run — and, by the same
fact, the gate that calls it (`agent/base.py:590`, `not self.llm.vision_is_active() and
has_vision_profile_available()`) is true on every agent forever. The rig pays up to twenty refused
requests, per conversation that builds its tools, for an empty list.

## Two corrections to this file

**The severity claim in "Why this is more than log noise" does not hold.** `GET /v1/model/info` on
2026-09-15: **260 × 200** against **232 × 401**. The 200s are the rooms — an agent LLM carries a
decrypted room key, its probe succeeds, and it gets its context window and its price. Every failing
call belongs to an object constructed inside `_candidate_vision_profiles()` and dropped two lines
later. No room runs unpriced because of this. The `$0` instrumentation problem is real and is filed
elsewhere (`done/overseer-opus-2026-09-13-every-non-gemini-deployment-prices-at-zero…`); it is not
downstream of these 254.

**The third bucket is closed and is not this bug.** The 47 `KeyNotFoundError` were the room-key sweep
revoking a key seconds after minting it —
`done/rig-canvas-2026-09-15-a-room-key-is-deleted-while-the-room-is-still-using-it.md`, closed today.
Whatever is done here, the arithmetic to beat is **207**, not 254.

What remains is still worth fixing, and the second half of it is the more interesting one:

* 207 refused requests a day, a fifth of all traffic on this gateway and — until this pass — the
  largest unattributed slice of its failures, standing in front of the 130 that are real;
* a **Fernet token out of this rig's own at-rest store, sent to another host as a bearer credential**.
  The gateway does the right thing and refuses it, but it also quotes it back (masked) into
  `LiteLLM_SpendLogs`, and from there into the MEGA-synced `usage.json` — redacted only because
  `rig/.a-class-name-is-not-a-cause.py` added `gAAA… -> <ciphertext>` today, for this exact reason.
  That is upstream sending our encrypted secret somewhere it was never meant to go, and it is worth an
  upstream report on its own terms, not just a local workaround.

## Why it is still not fixed, stated precisely

Nothing the rig configures reaches it: `include_default_tools` and `filter_tools_regex` are applied
*after* the gate, `disable_vision` only makes the gate *more* likely to fire, and the profiles cannot
be written in a way that avoids it. So the change has to be inside the container, and:

* a `docker cp` into `site-packages` does not survive `docker compose up --force-recreate`, and does
  not even take effect before then — the agent server has already imported the module, so it needs a
  restart regardless;
* the durable shape is a **compose bind-mount** — the pattern this stack already uses twice
  (`gen-image`, `rg` at `devtools-stacks/agent-canvas/compose.yaml`) — plus a `canvas-verify` check
  that the mounted copy still matches the image's own file outside the patched hunk, so an image bump
  fails loudly instead of silently pinning old code. The image is digest-pinned (`rig-canvas-27`), so
  that coupling is a reviewed event rather than a surprise;
* **adding a volume recreates `agent-canvas`.** Four rooms were running at the time of writing. That
  is the whole reason this is still in `proposed/`: the fix needs a maintenance window, not a decision.

## The change to make in that window

Smallest honest patch, and it is a refusal rather than a redesign: never put a credential on the wire
that cannot be one. Wrap `get_litellm_model_info` so that a `secret_api_key` which is empty, or which
begins `gAAAAA` (a Fernet token at rest — never a LiteLLM virtual key), returns `None` without calling
anything. Downstream behaviour is byte-identical to today's: `model_info.py:144` already swallows the
failure and returns `None`. What changes is that 207 refused HTTP requests a day become zero requests,
and this rig's ciphertext stops leaving the host. It loses nothing, because a probe with no key or
with a ciphertext key could never have succeeded.

Upstream deserves both bugs reported whatever is done locally: `store.load(name)` without a cipher in
`_candidate_vision_profiles`, and a network call fired from a Pydantic `model_validator` so that
merely constructing an `LLM` — including when one is re-validated inside another model — talks to a
remote host.

## Closed 2026-10-13 (triage): done

Evidence: 94e7cf6a (archive: «fix: agent-canvas's vision-profile probe sends the gateway key it…»), feb7f8e1 (archive: «fix: the model-info call decrypts its key too») _apply_model_info_cipher canvas_ui_tool.py:184; 0 model/info lines in 24h agent-canvas logs
