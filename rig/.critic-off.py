# -*- coding: utf-8 -*-
"""Turn off a critic that has been failing on every step since it was switched on.

Found while chasing the `unknown` rows in the spend log. The canvas log says it plainly, once per
evaluation:

    ✗ Critic evaluation failed: Client error '401 Unauthorized' for url
      'https://llm-proxy.app.all-hands.dev/vllm/classify'

The settings explain why: `critic_enabled: true`, `critic_model_name: litellm_proxy/critic`, but
`critic_server_url: null` and `critic_api_key: null`. With no server URL the SDK's API critic falls back to
All-Hands' hosted classifier, which we have no account for - so every step made an HTTPS call with retries
that could only end in 401. The `critic` alias in our own gateway was never reached, because LiteLLM does
not implement `/vllm/classify`; the critic is not a chat completion.

So it goes off, together with the iterative refinement that depends on it. If the critic is wanted later,
it needs a server that speaks that endpoint - and that is a decision with a price tag, not a flag.
"""
import json
import urllib.request

BASE = "http://localhost:8000/api"


def req(path, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(BASE + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        raw = response.read().decode()
    return json.loads(raw) if raw.strip() else {}


settings = req("/settings")
agent = settings.get("agent_settings") or {}
verification = dict(agent.get("verification") or {})
print("before: critic_enabled=%s refinement=%s server_url=%s"
      % (verification.get("critic_enabled"), verification.get("enable_iterative_refinement"),
         verification.get("critic_server_url")))

if verification.get("critic_enabled") is False:
    raise SystemExit("  already off")

verification["critic_enabled"] = False
verification["enable_iterative_refinement"] = False
req("/settings", "PATCH", {"agent_settings": {"verification": verification}})

after = ((req("/settings").get("agent_settings") or {}).get("verification") or {})
print("after:  critic_enabled=%s refinement=%s"
      % (after.get("critic_enabled"), after.get("enable_iterative_refinement")))
