"""Is the whole OpenRouter free lane down, or particular models on it?

The two failures look the same to a caller and mean opposite things. An account-level cap
(`free-models-per-day...`) closes the lane: nothing free will answer until the window resets. An upstream
throttle (`limit_source: upstream_provider_shared_pool`) is one model behind one provider being busy, and the
lane is otherwise fine — in which case waiting for that exact model to come back is the wrong thing to wait for.

So: every OpenRouter deployment in the config, one short call each, and the refusal classified.
"""
import io
import json
import re
import time
import urllib.error
import urllib.request

KEY = [l.split("=", 1)[1].strip().strip('"')
       for l in io.open("/etc/litellm/.env", encoding="utf-8") if l.startswith("LITELLM_MASTER_KEY")][0]


def openrouter_aliases():
    """alias -> route, for every deployment that goes through OpenRouter."""
    out, alias, route = {}, None, ""
    for line in io.open("/etc/litellm/config.yaml", encoding="utf-8"):
        stripped = line.strip()
        if stripped.startswith("- model_name:"):
            alias, route = stripped.split(":", 1)[1].strip(), ""
        elif stripped.startswith("model:") and alias and not route:
            route = stripped.split(":", 1)[1].strip()
            if route.startswith("openrouter/"):
                out[alias] = route
    return out


def classify(body):
    text = str(body)
    if "free-models-per-day" in text or "free-models-per-min" in text:
        return "ACCOUNT: the free lane's own cap"
    if "upstream_provider_shared_pool" in text:
        found = re.search(r'"provider_name":"([^"]+)"', text)
        return "UPSTREAM: %s is busy (shared pool)" % (found.group(1) if found else "the provider")
    if "rate-limited upstream" in text:
        return "UPSTREAM: rate-limited"
    if "No endpoints found" in text:
        return "ROUTE: no such route"
    if "402" in text or "credit" in text.lower():
        return "CREDIT: the model is not free on this key"
    return "OTHER: " + text[:70]


def probe(alias, timeout=12):
    body = json.dumps({"model": alias,
                       "messages": [{"role": "user", "content": "say ok"}],
                       "max_tokens": 8}).encode()
    request = urllib.request.Request("http://localhost:4000/v1/chat/completions", data=body, headers={
        "Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    started = time.time()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response.read()
        return "ok", time.time() - started, ""
    except urllib.error.HTTPError as e:
        return "%d" % e.code, time.time() - started, classify(e.read()[:900])
    except Exception as e:                                        # noqa: BLE001
        return "----", time.time() - started, "no answer within %ds (%s)" % (timeout, str(e)[:40])


rows = openrouter_aliases()
print("OpenRouter deployments in the config: %d" % len(rows))
alive, verdicts = 0, {}
for alias, route in sorted(rows.items()):
    code, took, why = probe(alias)
    if code == "ok":
        alive += 1
    kind = "ok" if code == "ok" else why.split(":")[0]
    verdicts[kind] = verdicts.get(kind, 0) + 1
    print("  %-18s %-5s %5.1fs  %-52s %s" % (alias, code, took, route.replace("openrouter/", ""), why))

print("\nanswering: %d of %d | verdicts: %s"
      % (alive, len(rows), ", ".join("%s x%d" % (k, v) for k, v in sorted(verdicts.items()))))
