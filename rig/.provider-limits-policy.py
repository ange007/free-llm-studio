#!/usr/bin/env python3
"""Write the providers' own limits into providers.yaml, per model where the provider counts per model.

Every number below was read from the provider, on the gateway (LXC 104), 2026-09-23 ~20:00-20:30 UTC -
keys read from /etc/litellm/.env by name and never printed:

  groq     one direct call each: gpt-oss-120b, gpt-oss-20b, qwen3.8-27b all answer
           `x-ratelimit-limit-tokens: 8000` and `x-ratelimit-limit-requests: 1000`, each with its own
           remaining counter (per model, not per account). A 7,000-word request: qwen3.8-27b 413 "Request too
           large ... on input tokens per minute (ITPM): Limit 7000, Requested 7026"; gpt-oss-120b 200 at 7,085
           prompt tokens. The bench's 9,570-gateway-token request: gpt-oss-120b "TPM: Limit 8000, Requested
           9903" (x1.035 of the gateway's count), qwen3.8-27b "ITPM: Limit 7000, Requested 11098" (x1.16).
           console.groq.com/docs/rate-limits (free plan): these three at 30 RPM, 1K RPD, 8K TPM.
           So `provider_tpm: 6000` was under every model's figure and `provider_request_cap: 13000` admitted
           requests each of them refuses.
  mistral  one direct call each: codestral-2508 `x-ratelimit-limit-req-minute: 125`,
           `x-ratelimit-limit-tokens-minute: 625000`; ministral-8b-2512 188 / 625000; ministral-3b-2512
           750 / 1300000; open-mistral-nemo 188 / 625000; devstral-medium-latest, devstral-2512,
           mistral-medium-latest, mistral-small-latest, magistral-medium-latest
           `x-ratelimit-limit-req-minute: 0` and 429 "Rate limit exceeded" (code 1300) on the first call -
           a zero allowance on this key, not a spent minute; mistral-large-latest 403 tier_not_allowed.
  google   no rate headers on a 200, and ai.google.dev/gemini-api/docs/rate-limits lists no numbers ("can be
           viewed in Google AI Studio", "applied per project"). Google's own 429s in LiteLLM_SpendLogs over
           20 days name the quota: `GenerateRequestsPerDayPerProjectPerModel-FreeTier` limit 20 for
           gemini-2.5-flash, gemini-3-flash-preview, gemini-3.5-flash, gemini-3.6-flash, gemini-3.7-flash,
           gemini-3.8-flash; `GenerateContentInputTokensPerModelPerMinute-FreeTier` limit 250000 for
           gemini-3.1-flash-lite, gemini-3.5-flash-lite, gemini-3.7-flash; limit 0 for the image models.
           No refusal ever named a daily or minute request quota for the flash-lite models or gemma.

Usage: .provider-limits-policy.py [PATH]   (default /etc/litellm/providers.yaml). Idempotent; exits 1 on
any anchor miss, writing nothing.
"""
import os
import shutil
import sys
import tempfile

import yaml

SLUG = "provider-limits"
PATH = sys.argv[1] if len(sys.argv) > 1 else "/etc/litellm/providers.yaml"
MARK = "# provider-limits:"

EDITS = [
    ("provider_tpm groq", "provider_tpm:\n  groq: 6000\n",
     "provider_tpm:\n"
     "  # provider-limits: per model at Groq, `x-ratelimit-limit-tokens: 8000` on gpt-oss-120b, gpt-oss-20b and\n"
     "  # qwen3.8-27b (2026-09-23); it was 6000, under every model's own figure. Per model: see per_model_providers.\n"
     "  groq: 8000\n"),
    ("provider_request_cap groq", "provider_request_cap:\n  groq: 13000\n",
     "provider_request_cap:\n"
     "  # provider-limits: Groq refuses one request larger than the model's minute budget (8000 TPM on the three\n"
     "  # models we route, 2026-09-23) - 13000 admitted requests every one of them refuses. 7000 leaves the\n"
     "  # x1.035 between the gateway's token count and Groq's; a tighter model says so under model_limits.\n"
     "  # model-plan writes the tightest cap onto the row as max_input_tokens, so the router refuses in 0 s.\n"
     "  groq: 7000\n"),
    ("model_limits", "model_request_cap:\n  gemma: 6000\n",
     "model_request_cap:\n  gemma: 6000\n"
     "# provider-limits: providers that count provider_rpm / provider_tpm per model, not per account - each model\n"
     "# answers with its own x-ratelimit-* counter (groq, mistral) or its 429 names a ...PerModel... quota\n"
     "# (google), 2026-09-23. model-plan shares a minute budget among the groups spending one model.\n"
     "per_model_providers:\n"
     "- groq\n"
     "- google\n"
     "- mistral\n"
     "# provider-limits: a model's own figures where the provider states them per model. rpm/tpm per minute,\n"
     "# request_cap the largest single request (tokens as the gateway counts them) the model accepts.\n"
     "model_limits:\n"
     "  groq:\n"
     "    # x-ratelimit-limit-tokens 8000, -requests 1000/day (2026-09-23); 30 RPM from Groq's free-plan table.\n"
     "    gpt-oss-120b: {rpm: 30, tpm: 8000, request_cap: 7000}\n"
     "    gpt-oss-20b: {rpm: 30, tpm: 8000, request_cap: 7000}\n"
     "    # 413 \"on input tokens per minute (ITPM): Limit 7000, Requested 7026\" (2026-09-23); Groq counts\n"
     "    # x1.16 of the gateway's tokens for this model (11098 for 9570), so 7000 of Groq's is ~6000 of ours.\n"
     "    qwen3.8-27b: {rpm: 30, tpm: 8000, request_cap: 6000}\n"
     "  mistral:\n"
     "    # x-ratelimit-limit-req-minute / -tokens-minute on one direct call each (2026-09-23).\n"
     "    codestral-2508: {rpm: 125, tpm: 625000}\n"
     "    codestral-latest: {rpm: 125, tpm: 625000}\n"
     "    ministral-8b-2512: {rpm: 188, tpm: 625000}\n"
     "    ministral-3b-2512: {rpm: 750, tpm: 1300000}\n"
     "    open-mistral-nemo: {rpm: 188, tpm: 625000}\n"),
    ("deny mistral zero allowance", "  mistral-large-2512:\n",
     "  # provider-limits: a zero allowance on our Mistral key, measured 2026-09-23 with one direct call each:\n"
     "  # `x-ratelimit-limit-req-minute: 0` and 429 \"Rate limit exceeded\" (code 1300) on the first call of a\n"
     "  # quiet minute, while codestral-2508 on the same key answered 200 with a limit of 125. The same 10 of 10\n"
     "  # 429s were measured on devstral-medium-latest by the snippet bench the same afternoon. Every hop that\n"
     "  # named `devstral` or `mistral` (mistral-medium-latest) added a failure and a retry to its chain.\n"
     "  devstral:\n"
     "    reason: \"x-ratelimit-limit-req-minute: 0 on our key - 429 to the first call of a quiet minute while codestral answers (2026-09-23)\"\n"
     "    providers:\n"
     "    - mistral\n"
     "    kind: 'structural'\n"
     "    recheck_after: '2026-10-23'\n"
     "  mistral-medium:\n"
     "    reason: \"x-ratelimit-limit-req-minute: 0 on our key - 429 to the first call of a quiet minute while codestral answers (2026-09-23)\"\n"
     "    providers:\n"
     "    - mistral\n"
     "    kind: 'structural'\n"
     "    recheck_after: '2026-10-23'\n"
     "  mistral-small:\n"
     "    reason: \"x-ratelimit-limit-req-minute: 0 on our key - 429 to the first call of a quiet minute (2026-09-23)\"\n"
     "    providers:\n"
     "    - mistral\n"
     "    kind: 'structural'\n"
     "    recheck_after: '2026-10-23'\n"
     "  magistral:\n"
     "    reason: \"x-ratelimit-limit-req-minute: 0 on our key - 429 to the first call of a quiet minute (2026-09-23)\"\n"
     "    providers:\n"
     "    - mistral\n"
     "    kind: 'structural'\n"
     "    recheck_after: '2026-10-23'\n"
     "  mistral-large-2512:\n"),
    ("model_capacity google",
     "  gemini-3.5-flash-lite: 1000\n  gemini-3.5-flash: 20\n  gemini-3.6-flash: 20\n  gemini-3.1-flash-lite: 1000\n  gemini: 20\n",
     "  # provider-limits: Google's daily allowance per model, from Google's own 429s in LiteLLM_SpendLogs\n"
     "  # (2026-09-04..23; ai.google.dev lists no numbers, and a 200 carries no rate headers):\n"
     "  #   CONFIRMED 20/day (`GenerateRequestsPerDayPerProjectPerModel-FreeTier` limit 20): gemini-2.5-flash,\n"
     "  #     gemini-3-flash-preview, gemini-3.5-flash, gemini-3.6-flash, gemini-3.7-flash, gemini-3.8-flash.\n"
     "  #   CONFIRMED 250000 input tokens/min per model (`GenerateContentInputTokensPerModelPerMinute-FreeTier`):\n"
     "  #     gemini-3.1-flash-lite, gemini-3.5-flash-lite, gemini-3.7-flash.\n"
     "  #   UNCONFIRMED: the flash-lite 1000/day and gemma 14400/day below - no Google refusal ever named a daily\n"
     "  #     request quota for them; the most Google served in one Pacific day was 351 (3.5-flash-lite) and\n"
     "  #     179 (3.1-flash-lite), and 16 in one minute (3.5-flash-lite), so those are lower bounds only.\n"
     "  gemini-3.5-flash-lite: 1000   # UNCONFIRMED (>= 351/day served)\n"
     "  gemini-3.5-flash: 20          # confirmed, Google 429 quota limit 20\n"
     "  gemini-3.6-flash: 20          # confirmed, Google 429 quota limit 20\n"
     "  gemini-3.1-flash-lite: 1000   # UNCONFIRMED (>= 179/day served)\n"
     "  gemini: 20                    # confirmed for every non-lite flash that has been refused\n"),
]


def main():
    with open(PATH, encoding="utf-8") as fh:
        text = fh.read()
    done = [label for label, anchor, new in EDITS if new in text]
    if len(done) == len(EDITS):
        print("already installed in %s" % PATH)
        return 0
    if done:
        print("partly installed in %s (%s) - restore %s.bak-%s first" % (PATH, ", ".join(done), PATH, SLUG))
        return 1
    for label, anchor, new in EDITS:
        if text.count(anchor) != 1:
            print("anchor miss (%s): %d copies in %s" % (label, text.count(anchor), PATH))
            return 1
        text = text.replace(anchor, new, 1)
    pol = yaml.safe_load(text)
    assert pol["provider_tpm"]["groq"] == 8000 and pol["provider_request_cap"]["groq"] == 7000
    assert pol["model_limits"]["groq"]["qwen3.8-27b"]["request_cap"] == 6000
    assert pol["per_model_providers"] == ["groq", "google", "mistral"]
    assert pol["deny"]["devstral"]["providers"] == ["mistral"] and "mistral-large-2512" in pol["deny"]
    assert pol["model_capacity"]["gemini"] == 20 and pol["model_capacity"]["gemini-3.5-flash-lite"] == 1000
    backup = PATH + ".bak-" + SLUG
    if not os.path.exists(backup):
        shutil.copy2(PATH, backup)
    mode = os.stat(PATH).st_mode & 0o7777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(PATH)), prefix=".providers.")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, PATH)
    with open(PATH, encoding="utf-8") as fh:
        check = fh.read()
    assert all(new in check for label, anchor, new in EDITS), "post-install: a block is missing"
    assert yaml.safe_load(check)["model_limits"]["mistral"]["codestral-2508"]["rpm"] == 125
    assert (os.stat(PATH).st_mode & 0o7777) == mode, "post-install: mode changed"
    print("installed in %s (backup %s)" % (PATH, backup))
    return 0


if __name__ == "__main__":
    sys.exit(main())
