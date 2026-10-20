---
id: overseer-opus-2026-09-13-the-401s-are-the-panels-own-key-blob-not-a-deployment-credential
project: free-llm
source: overseer-opus-pass
severity: major   # raised from minor 2026-09-15: the caller swallows the 401 and loses its model metadata
resolved_cause_on: 2026-09-15
resolved_cause_by: failure-attribution pass, 2026-09-15
supersedes:
  - rig-overseer-2026-09-12-audit-deployment-keys-after-21-authentication-faults-in-24h
evidence:
  - "The 401s are **virtual-key** 401s, not provider 401s. `journalctl -u litellm --since '2026-09-13 02:20'` on 104, verbatim (the value is masked by LiteLLM itself): `HTTPException: 401: LiteLLM Virtual Key expected. Received=gAAA****W0Y=, expected to start with 'sk-'.` - seven distinct masked values in the sample, all beginning `gAAA`, which is the Fernet ciphertext prefix. A provider credential failure would never reach this check; this is the proxy refusing its own caller."
  - "They come from the panel host. Source address on every one: `192.168.1.232`. `pct exec 109 -- hostname -I` -> `192.168.1.232 172.23.0.1 ...`, i.e. LXC 109, where `review-server` is the only listener on 8099/8100."
  - "The request immediately preceding the burst is the one that hands out the blob: `INFO: 192.168.1.232:52974 - \"GET /key/list?return_full_object=true&size=100&page=1\"`, followed by `GET /user/daily/activity?api_key=<64-hex>&start_date=2026-08-30&end_date=2026-09-14` calls. `return_full_object=true` is what makes the stored (encrypted) key material part of the response."
  - "It is bursty, not continuous - consistent with a page render rather than a background loop: `2 at 2026-09-13T02:29`, `24 at 2026-09-13T03:18`, and none since 03:18 up to 07:20."
  - "Nothing about provider keys is failing. `/etc/litellm/providers-state.json` at 07:15:10 shows `working` for google (3 calls / 0 failed), nvidia_nim (5/0), openrouter (11/0), ollama (10/0), opencode (60/1, `HTTP 500`), mistral (5/2). No provider is in state `failing`; the only `key_present: false` entries are providers in `not_added`, which have no key by design."
  - "The superseded draft's own number does not reproduce. It cited `HTTPException 401 18, KeyNotFoundError 401 3` for 2026-09-12. Since the 2026-09-13 reboot the whole 401 population is the `gAAA` class above; `KeyNotFoundError` does not appear at all in `journalctl -u litellm --since '2026-09-13 02:20'`."
acceptance: "`journalctl -u litellm` over a 24 h window contains zero occurrences of `LiteLLM Virtual Key expected. Received=gAAA`. Checkable with one command: `pct exec 104 -- bash -lc 'journalctl -u litellm --since \"-24 hours\" | grep -c \"Virtual Key expected\"'` returning 0."
generated_by: overseer-opus-pass
proposed_on: 2026-09-13
status: done
outcome: "acceptance met: fixed by commit feb7f8e (archive: «fix: the model-info call decrypts its key too») (2026-09-22, model-info cipher shim) and activated by
  6388f65 (archive: «canvas 1.18.0 -› 1.21.0, and the model-info cipher shim is live») (2026-09-22, canvas container recreate), same root cause this file's own 2026-09-15 update
  named precisely (agent-canvas's model_info.py sending the at-rest Fernet ciphertext as a bearer
  token). 6388f65's own measurement: 'GET /v1/model/info 401s went from 265/day to zero. \"Virtual Key
  expected\" refusals since the shim: 0.' - exactly this file's acceptance ('zero occurrences of
  \"LiteLLM Virtual Key expected. Received=gAAA\" over 24h'). Closed in this same triage pass alongside
  the sibling rig-canvas-2026-09-22-the-model-list-call-sends-the-encrypted-key.md, which this file's
  own 2026-09-15 update already pointed at as covering the same call site."
---

# The 401s are the panel presenting an encrypted key blob to the gateway - no deployment credential is involved

This supersedes `rig-overseer-2026-09-12-audit-deployment-keys-after-21-authentication-faults-in-24h`.

That draft read `HTTPException 401 18, KeyNotFoundError 401 3` out of a fault histogram and concluded
"expired or misconfigured API keys across multiple deployments", with the acceptance criterion
*"401 faults drop below 5/day after key rotation and config validation"*. Rotating provider keys would
change nothing, and — given `keys-on-the-mega-mirror` records a rotation that is genuinely owed — sending
someone to rotate keys for *this* reason would have burned the real rotation's credibility on a
non-cause.

The actual log line says which side of the gateway is failing:

    HTTPException: 401: LiteLLM Virtual Key expected. Received=gAAA****W0Y=,
    expected to start with 'sk-'.

`gAAA` is the standard Fernet ciphertext prefix. Something is taking a **stored, encrypted** key value
and sending it as a bearer token. A provider credential never gets this far — it is used *outbound*, by
the router, after this check has already passed.

## Who

Every one of them comes from `192.168.1.232`, which is LXC 109 — `review-server`. And the call that hands
out the material is right there in the same log, moments before the burst:

    GET /key/list?return_full_object=true&size=100&page=1
    GET /user/daily/activity?api_key=<64-hex>&start_date=2026-08-30&end_date=2026-09-14

`return_full_object=true` includes the stored key object. Something downstream of that then uses the
stored value as if it were the plaintext `sk-…`. The pattern is bursty (2 at 02:29, 24 at 03:18, none
since), which fits a dashboard render enumerating room keys rather than a daemon loop.

## Scope, and what I deliberately did not do

I did not read or modify `review-server` — another agent is changing it tonight, and this pass was
read-only. So the *exact* call site is not named here, only the host, the preceding request and the
signature. Whoever picks this up should start at the code path behind `/key/list?return_full_object=true`
on 109.

I also did not print, copy or decode any key value; every string above is either LiteLLM's own mask
(`gAAA****W0Y=`) or a token **hash** from a URL, redacted here as `<64-hex>`.

## Severity

Minor, deliberately. It is noisy rather than harmful: the gateway correctly refuses the request, no room
lost work to it, and it stopped on its own at 03:18. But it is 26 spurious auth failures in a fault
histogram that a daily digest reads and reasons from — and it has already produced one wrong draft.

---

> A draft, not a task. Written by an Opus overseer pass on 2026-09-13 from live journals on LXC 104,
> not from a digest. The log line and source address are real output.

## Resolved cause, 2026-09-15 - it is the canvas, not `review-server`, and it did not stop

This draft was right about the *signature* and wrong about the *culprit*, and wrong that it was harmless.
Naming it properly, because "start at the code path behind `/key/list?return_full_object=true` on 109"
sends the next reader to a file that does not make these calls.

**It is not `review-server`.** `grep -n "model/info" /usr/local/bin/review-server` on 192.168.1.232
returns nothing, and its only `spend/logs` hit is a docstring at line 2370. 192.168.1.232 is LXC 109 as
this draft says, but it is a Docker host - `docker ps` lists 11 containers, all NATed behind that one
address, so "the source address is 109" does not narrow to the one listener on 8099/8100.

**It is the `agent-canvas` container - OpenHands v1.46.0.** Live capture on 104,
`tcpdump -i any -A "tcp port 4000 and src host 192.168.1.232"`, 5 minutes on 2026-09-15 ~19:00 UTC:

    GET /v1/model/info HTTP/1.1
    User-Agent: python-httpx/0.28.1
    Authorization: Bearer sk-EN3AD_...

`python-httpx` is the canvas; `review-server` and the bridge both show as `python-requests/2.34.2` and
the rig's own tools as `free-llm/1.0 (...)` in the same capture. The route is `GET /v1/model/info`, not
anything under `/key/`. `docker inspect agent-canvas` -> `ghcr.io/openhands/agent-canvas`,
`OPENHANDS_BUILD_GIT_REF=refs/tags/v1.46.0`.

**The call site.** `openhands/sdk/llm/utils/model_info.py:103`, inside
`_get_model_info_from_litellm_proxy()`:

    if secret_api_key:
        headers["Authorization"] = f"Bearer {secret_api_key}"
    response = httpx.get(f"{base_url}/v1/model/info", headers=headers)

reached from `openhands/sdk/llm/llm.py:2397`, `_init_model_info_and_caps()`, which passes `self.api_key`.

**The `gAAA` values are the canvas's own profile files, matched one to one.** `api_key` in each
`/home/openhands/.openhands/profiles/*.json` is Fernet ciphertext at rest - which is correct and by
design (`canvas-llm-profiles`' own header: "It is sent once, over the loopback, to a canvas that
encrypts it at rest"). The defect is that the *at-rest* value reaches the wire. 10 of the 17 masked
values LiteLLM rejected on 2026-09-15 match a live profile file's `api_key` tail exactly, and each of
those 10 was rejected exactly 5 times:

    rejected tail   profile file                model
    gAAA...A_Y=     bulk.json                   litellm_proxy/bulk
    gAAA..._mg=     code.json                   litellm_proxy/code
    gAAA...hnI=     fast.json                   litellm_proxy/fast
    gAAA...h2A=     plan-paid.json              litellm_proxy/plan-paid
    gAAA...g3g=     plan.json                   litellm_proxy/plan
    gAAA...uX4=     reasoning.json              litellm_proxy/reasoning
    gAAA...hl8=     review-paid.json            litellm_proxy/review-paid
    gAAA...gTk=     review.json                 litellm_proxy/review
    gAAA...YZ4=     roomkey-27193055.json       litellm_proxy/reasoning
    gAAA...AU0=     roomkey-a82e6190.json       litellm_proxy/plan

The remaining 7 are `roomkey-*` profiles minted and removed earlier the same day. Fernet output is
non-deterministic, so 17 distinct ciphertexts are not 17 distinct secrets - they are re-encryptions.

**It did not stop, and it is bursty because the cache is hourly.**
`_get_model_info_from_litellm_proxy` is `@lru_cache`d on `(secret_api_key, base_url, model, cache_key)`
with `cache_key = int(time.time() / 3600)` (`model_info.py:172`), so each profile probes once an hour.
Journal for 2026-09-15: **49 `Virtual Key expected` events in 8 distinct seconds** - bursts of ~12, the
exact number of profiles on disk - at minutes :06, :15, :28 and :35. The spend log for the 24 h to
19:13:58 UTC counts **61**. The draft's "none since 03:18" was a gap between hourly bursts, not an end.

**It is not merely noisy - this is why the severity moved to major.** `model_info.py:144` swallows the
401 at `logger.debug` and the function returns `None`; `_init_model_info_and_caps` then leaves
`_model_info = None` and `_effective_max_input_tokens = None`. The fallbacks on the way out
(`get_model_info(model.split(":")[0])`, then `model.split("/")[-1]`) look the lane up in LiteLLM's
built-in cost map as the bare word `code`, `plan`, `review` - and
`done/overseer-opus-2026-09-13-every-non-gemini-deployment-prices-at-zero...` already measured that this
rig's names are absent from that map (78 `register_model … not in built-in cost map` warnings on one
boot). So every affected LLM runs with no context-window figure and no price, and says so only at debug
level. The comment immediately above the swallow is `"Make custom proxy aliases priceable so cost
instrumentation does not silently record $0 (#4816)"` - the 401 turns that fix back off.

**Acceptance still stands as written** (zero `Virtual Key expected` in 24 h) but the work is now
locatable: it is the canvas passing a stored value where it needs a decrypted one, in a vendored
container, so the choice is an upstream fix or a rig-side workaround. Filed alongside it:
`rig-canvas-2026-09-15-the-canvas-model-info-probe-fails-254-times-a-day-and-says-nothing.md`, which
covers the same call site's other two failure modes (no key at all, and revoked room keys) and the
swallow they share.

No key value was printed, copied or decoded here: every string above is LiteLLM's own mask or a
4-character tail read from a file whose contents were never emitted.
