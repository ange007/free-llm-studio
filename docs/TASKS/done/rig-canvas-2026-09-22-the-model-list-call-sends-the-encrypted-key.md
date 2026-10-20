---
id: rig-canvas-2026-09-22-the-model-list-call-sends-the-encrypted-key
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "The day's usage snapshot showed 300 of 1730 calls failing (17.3%), the largest block being 267
    under an alias the reader could not name. `llm-stats` derives that alias as
    `COALESCE(NULLIF(model_group,''), model)`, so `?` means **both were empty** - the request failed
    before any model was resolved."
  - "Confirmed in the gateway's spend log: 288 rows in 24 h with `model_group`, `model`,
    `custom_llm_provider`, `call_type` and `user_api_key_alias` **all empty**, every one `status:
    failure`. The stored traceback names the point of failure exactly:
    `litellm/proxy/auth/user_api_key_auth.py:1616 -> raise Exception(\"No api key passed in.\")`."
  - "Counted by source and path from the gateway journal over 24 h:
    **265  192.168.1.232  GET /v1/model/info**
    21   127.0.0.1      GET /v1/models
    2    192.168.1.232  POST /chat/completions
    1    192.168.1.247  GET /v1/models
    1    192.168.1.247  GET /health"
  - "The 265 are not keyless - they carry the **Fernet ciphertext**:
    `401: LiteLLM Virtual Key expected. Received=gAAA****yqg=, expected to start with 'sk-'`.
    That is the same defect as `room-delegation-04`: a caller passing the canvas's stored `api_key`
    verbatim instead of decrypting it. The sub-agent path was fixed 2026-09-22 by the
    `OH_EXTRA_PYTHON_PATH` cipher shim; **this path was not**, and it is a different one - the canvas
    asking the gateway what models exist, roughly every 5 minutes."
  - "By reason across the whole journal window: 405 `No api key passed in`, 308 `Virtual Key expected`."
acceptance: "`GET /v1/model/info` from 192.168.1.232 stops returning 401, and the daily failure rate in
  the usage snapshot drops by the corresponding count - both read from the same two sources used here,
  the gateway journal and the snapshot, not inferred."
generated_by: measurement
proposed_on: 2026-09-22
status: done
outcome: "fixed by commit feb7f8e (archive: «fix: the model-info call decrypts its key too») (2026-09-22, 'fix: the model-info call decrypts its key too': a narrow
  shim on model_info.py's _get_model_info_from_litellm_proxy that decrypts a gAAA-prefixed value before
  it is sent) and activated by commit 6388f65 (archive: «canvas 1.18.0 -› 1.21.0, and the model-info cipher shim is live») (2026-09-22, canvas container force-recreated to pick up
  the shim). 6388f65's own measurement: 'GET /v1/model/info 401s went from 265/day to zero. \"Virtual
  Key expected\" refusals since the shim: 0.' This is exactly this file's acceptance criterion, read
  from the same two sources (gateway journal, usage snapshot) the file specifies."
---

# The model-list call sends the encrypted key, 265 times a day

These calls cost nothing in tokens - they are rejected at auth before a model is chosen - but they are
92% of the rig's daily failures, they make the 17.3% failure rate unreadable, and they mean something
worse than noise: **the canvas cannot read the gateway's model list at all.**

Anything that decides which lane to use from `/v1/model/info` is working blind or from a cache it can
never refresh. That is worth checking before this is treated as cosmetic.

## Why it is probably a small fix

`room-delegation-04` established the mechanism completely: decryption in the SDK is driven by a Pydantic
validation context, `LLMProfileStore.load(name, cipher=…)` is the only thing that sets it, and `Cipher`
comes from `OH_SECRET_KEY`. Every call site that passes `cipher=` works; the one that does not, does
not. The sub-agent path was the known offender and is now shimmed via `OH_EXTRA_PYTHON_PATH` →
`/opt/rig-tools/canvas_ui_tool.py`.

This is a second call site with the same omission. Find what on the canvas issues `/v1/model/info`,
check whether it resolves its key through the same profile store, and if so whether the existing shim
can cover it rather than adding a second one. Two shims doing the same job would be worse than one.

## The other 21

`127.0.0.1 → GET /v1/models` with **no key at all**, on the gateway itself. A different caller and a
different bug - something local polling the proxy without credentials. Small, but it should be named
rather than left in the noise, because "21 unexplained failures a day" is how the 265 started.
