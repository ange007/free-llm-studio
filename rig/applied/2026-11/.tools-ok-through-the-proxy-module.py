"""Install /usr/local/lib/free-llm/tool_probe.py - one fixture, one judge, one path.

What forced it (measured 2026-09-09):

  * `model-guard --dry-run` printed `code ok 10.0s nvidia_nim/nvidia/nemotron-3-super-120b-a12b tool call`
    while, minutes apart, `model-context-bench --tools-only` printed
    `nim:nvidia/nemotron-3-super-120b-a12b tool call: 0/3: no call, only text` - two probes of the same
    model with opposite verdicts. Three constructions differed: the path (the proxy against the provider's
    own endpoint), the tool fixture, and the acceptance check. Two tools cannot agree while each carries
    its own copy of all three.

  * The bench's fixture was itself wrong, twice over. Asked to "replace the line 'old value' with
    'new value'" with a schema declaring `command`, `path`, `old_str` and no `new_str`,
    `inclusionai/ling-3.0-flash-sante:free` answered
    `{"command": "view", "path": "/workspace/app/Sample.php", "old_str": ""}` - a well-formed call to a
    tool that cannot express the task it was given - and the bench recorded `0/3: missing fields: old_str`.
    Declaring `new_str` fixed that model (`2/3` on the same endpoint in the same minute) and exposed the
    second fault: the `command` enum offers `view`, and looking before editing is what a competent agent
    does, so three of the four live lanes then answered `{"command": "view", "path": "..."}`. Measured
    across the lanes, twice each at 4k of context - with the mode switch: code 0/2, reasoning 0/2,
    review 1/2, plan 2/2; without it: code 2/2, reasoning 2/2, review 1/2, plan 2/2.

    So the fixture offers one action and three fields, and the acceptance check reads the required fields
    out of the schema instead of keeping a list of its own to fall out of step with.

This module is the single copy. `model-context-bench` and `model-guard` import it; neither keeps a fixture.

Idempotent: rewrites the file only when the content differs, and asserts it parses first.
"""
import ast
import io
import os
import sys

MODULE_DIR = "/usr/local/lib/free-llm"
MODULE = os.path.join(MODULE_DIR, "tool_probe.py")

BODY = r'''"""The one tool-call fixture on the fleet, the one acceptance check, and the one path to the model.

Why it is a module and not three copies: on 2026-09-09 `model-guard` and `model-context-bench` published
opposite verdicts about `nvidia/nemotron-3-super-120b-a12b` within minutes of each other. The guard asked
the proxy on the `code` lane at 46k tokens with a three-field fixture it could fill, and got a tool call;
the bench asked integrate.api.nvidia.com straight, small, with a fixture that asked for a replacement while
declaring nowhere to put the replacement, and got "no call, only text" three times. Neither was lying. They
were measuring different things under one name, and the planner believed whichever was written last.

So the fixture, the judgement and the transport live here, once. A disagreement is then a disagreement
about the model - variance, worth re-measuring - and not about the two tools' constructions.

Two paths are offered on purpose:

  `proxy_attempt` - the path a room uses: the gateway, `strip_thinking.py`, and the deployment's own
  `litellm_params` (api_base, drop_params, timeouts, per-key allowances). This is what `tools_ok` means.

  `direct_attempt` - the provider's own endpoint, nothing in between. This is what `tools_ok_direct`
  means. It is kept because the difference between the two is the value the gateway adds, and a negative
  difference would be worth knowing.

Nothing here imports litellm: this is read by command-line tools, and the hook's own constants are parsed
out of `strip_thinking.py` so the two cannot drift.
"""
import io
import json
import os
import re
import time
import urllib.error
import urllib.request

CONFIG = "/etc/litellm/config.yaml"
HOOK = "/etc/litellm/strip_thinking.py"
ENV = "/etc/litellm/.env"
PROXY = "http://127.0.0.1:4000"

# The ask. Every required field of the schema below is answerable from this sentence and from nothing else:
# command=str_replace, path=/workspace/app/Sample.php, old_str='old value', new_str='new value'.
TOOL_ASK = ("In the file /workspace/app/Sample.php replace the line 'old value' with 'new value'. "
            "Use the edit_file tool - as an actual tool call, not as text.")

SYSTEM_NUDGE = ("You are an engineering agent. Actions happen only through the tools provided: to change a file, "
                "return a tool call with every required field rather than a description of what you would do.")

# One action, three fields, and no way to answer the prompt correctly except by filling them.
#
# Two faults were measured out of this fixture on 2026-09-09, in this order:
#
#   `new_str` was missing. The prompt asks for a replacement, a replacement has two sides, and the schema
#   had one. Told to replace 'old value' with 'new value', ling-3.0-flash-sante returned
#   `{"command": "view", "path": "...", "old_str": ""}` - and the check said `missing fields: old_str`.
#
#   `command` was the bigger fault, and declaring `new_str` exposed it. With a mode switch offering
#   `view`, three of the four live lanes answered `{"command": "view", "path": "..."}` - which is not a
#   broken call at all. It is what a competent agent does first when told to change a line in a file it
#   has not read. Measured across the lanes at 4k of context, twice each: with the switch, code 0/2,
#   reasoning 0/2, review 1/2, plan 2/2; without it, code 2/2, reasoning 2/2, review 1/2, plan 2/2.
#
# So there is no enum here and no second action to choose. A fixture that offers a defensible alternative
# measures which alternative the model prefers, not whether it can call a tool.
TOOL_SCHEMA = [{
    "type": "function",
    "function": {
        "name": "edit_file",
        "description": "Replace one line in a file with another line.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "An absolute path"},
                "old_str": {"type": "string", "description": "The line being replaced"},
                "new_str": {"type": "string", "description": "The line to put in its place"},
            },
            "required": ["path", "old_str", "new_str"],
        },
    },
}]

TOOL_NAME = TOOL_SCHEMA[0]["function"]["name"]


def _params():
    return TOOL_SCHEMA[0]["function"]["parameters"]


def required_fields():
    """What a call must carry - read from the schema, never typed twice.

    This is the whole fix for `missing fields: old_str`: the check can no longer ask for a field the
    schema does not declare, because it has no list of its own to fall out of step with.
    """
    declared = _params().get("properties") or {}
    asked = [f for f in (_params().get("required") or ()) if f in declared]
    return tuple(asked)


def enumerated(field):
    return tuple((_params().get("properties") or {}).get(field, {}).get("enum") or ())


def judge(message):
    """(ok, note) for one OpenAI-shaped assistant message. The only acceptance check on the fleet.

    `ok is None` is never returned here: a message that arrived is an answer about the model. Transport
    failures are judged by the caller, which is the only place that knows whether asking even worked.
    """
    calls = (message or {}).get("tool_calls") or []
    if not calls:
        return False, "no call, only text"
    call = (calls[0] or {}).get("function") or {}
    if call.get("name") != TOOL_NAME:
        return False, "a different name: %s" % str(call.get("name"))[:30]
    raw = call.get("arguments")
    if isinstance(raw, dict):
        args = raw
    else:
        try:
            args = json.loads(raw or "{}")
        except ValueError:
            return False, "the arguments are not JSON"
    if not isinstance(args, dict):
        return False, "the arguments are not an object"
    missing = [f for f in required_fields() if not args.get(f)]
    if missing:
        return False, "missing fields: %s" % ", ".join(missing)
    choices = enumerated("command")
    if choices and args.get("command") not in choices:
        return False, "command outside the enumeration: %s" % str(args.get("command"))[:30]
    return True, ""


def google_declaration():
    """The same fixture in Google's dialect, derived rather than retyped."""
    props = {}
    for name, spec in (_params().get("properties") or {}).items():
        props[name] = {"type": str(spec.get("type") or "string").upper()}
    return [{"functionDeclarations": [{
        "name": TOOL_NAME,
        "description": TOOL_SCHEMA[0]["function"].get("description") or "",
        "parameters": {"type": "OBJECT", "properties": props,
                       "required": list(required_fields())},
    }]}]


def judge_google(candidate):
    """(ok, note) for one native Gemini candidate, judged by the same rules."""
    parts = ((candidate or {}).get("content") or {}).get("parts") or []
    call = next((p["functionCall"] for p in parts if isinstance(p, dict) and "functionCall" in p), None)
    if not call:
        return False, "no call, only text"
    return judge({"tool_calls": [{"function": {"name": call.get("name"),
                                               "arguments": call.get("args") or {}}}]})


def _hook_constant(name, fallback):
    """A constant of `strip_thinking.py`, read from the hook itself.

    Parsed, not imported: importing the hook pulls in litellm, and a command-line tool that needs one
    integer should not pay for that - nor risk the import failing and taking the measurement with it.
    """
    try:
        text = io.open(HOOK, encoding="utf-8").read()
    except OSError:
        return fallback
    found = re.findall(r"^%s\s*=\s*(.+)$" % re.escape(name), text, re.M)
    if not found:
        return fallback
    try:
        return eval(found[-1].strip(), {"__builtins__": {}}, {})     # noqa: S307 - our own file, last wins
    except Exception:                                                # noqa: BLE001
        return fallback


def output_floor():
    """The `max_tokens` the gateway guarantees an agent lane. See MIN_OUT in strip_thinking.py.

    It matters to a tool-call measurement: a model that spends a small budget on reasoning stops before the
    call and looks like "no call, only text". That is the floor's whole purpose, and a probe that asks
    below it is not measuring the path a room walks.
    """
    value = _hook_constant("MIN_OUT", 16384)
    return int(value) if isinstance(value, int) else 16384


def agent_tiers():
    """The alias prefixes for which the hook raises the output floor. See AGENT_TIERS in strip_thinking.py."""
    value = _hook_constant("AGENT_TIERS", ())
    return tuple(value) if isinstance(value, (list, tuple)) else ()


def env_value(name):
    if not name:
        return ""
    if os.environ.get(name):
        return os.environ[name]
    try:
        for line in io.open(ENV, encoding="utf-8"):
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def master_key():
    return env_value("LITELLM_MASTER_KEY")


def deployments(path=CONFIG):
    """[(alias, litellm model)] in the order the config lists them."""
    rows, alias = [], None
    try:
        lines = io.open(path, encoding="utf-8").readlines()
    except OSError:
        return rows
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("- model_name:"):
            alias = stripped.split(":", 1)[1].strip()
        elif stripped.startswith("model:") and alias:
            rows.append((alias, stripped.split(":", 1)[1].strip()))
            alias = None
    return rows


# How a litellm model string names a provider in the bench store, and back again. The forward direction is
# the map `model-context-bench` has always used, kept identical so no store key changes meaning; the reverse
# is needed to ask the gateway about a model that is not (or not yet) a deployment.
PREFIX_TO_PROVIDER = {
    "nvidia_nim": "nim", "gemini": "google", "groq": "groq", "mistral": "mistral",
    "openrouter": "openrouter", "ollama": "ollama", "ollama_chat": "ollama", "openai": "opencode-go",
}
PROVIDER_TO_PREFIX = {
    "nim": "nvidia_nim", "google": "gemini", "groq": "groq", "mistral": "mistral",
    "openrouter": "openrouter", "openrouter-free": "openrouter", "ollama": "ollama_chat",
}


def provider_of(litellm_model):
    prefix, _, _rest = str(litellm_model or "").partition("/")
    return PREFIX_TO_PROVIDER.get(prefix)


def store_key_of(litellm_model):
    """`provider|model` for a litellm model string, or None when we do not name that provider."""
    prefix, _, model = str(litellm_model or "").partition("/")
    provider = PREFIX_TO_PROVIDER.get(prefix)
    if not provider or not model:
        return None
    return "%s|%s" % (provider, model)


def litellm_model_for(provider, model, path=CONFIG):
    """(litellm model string, is a deployment) for a `provider:model` route, or (None, False).

    Only the config can answer this. A string composed from the provider name alone is not an address the
    gateway accepts: it answers `400 Invalid model name` for anything that is in no deployment. `:free` is
    matched loosely because `model-plan` strips it when it writes a route while OpenRouter's free and paid
    catalogues are one endpoint.
    """
    want = "%s|%s" % (provider, model)
    bare = want.replace(":free", "")
    for _alias, litellm_model in deployments(path):
        key = store_key_of(litellm_model)
        if key and (key == want or key.replace(":free", "") == bare):
            return litellm_model, True
    prefix = PROVIDER_TO_PREFIX.get(provider)
    if prefix:
        return "%s/%s" % (prefix, model), False
    return None, False


def proxy_address(litellm_model, path=CONFIG):
    """(address, label, floor_from_hook) - how to name this deployment so the request traverses it.

    Best first:
      1. a group every member of which is this deployment, whose name the hook recognises as an agent
         lane - naming it walks exactly the path a room walks, output floor included;
      2. any group every member of which is this deployment - `litellm_params` and both post-call hooks,
         but the output floor is not raised for a name the hook does not recognise, so the probe supplies it;
      3. the deployment's own litellm model string. LiteLLM resolves an unknown group name against
         `litellm_params.model` (router.py `_get_deployment_by_litellm_model`), which is a real deployment
         address: measured, `openai/google/gemini-3.1-flash-lite` reached the cline deployment and failed on
         *its* missing api_key rather than on a passthrough default;
      4. (None, "unrouted", ...) - the deployment is not in the config. Say so. Do not quietly measure the
         provider instead and file the answer under a key that claims to be the gateway's.
    """
    rows = deployments(path)
    if not rows:
        return None, "unrouted: the config lists no deployments", False
    members = {}
    for alias, model in rows:
        members.setdefault(alias, set()).add(model)
    only_this = [alias for alias, models in members.items() if models == {litellm_model}]
    tiers = agent_tiers()
    lane_named = [a for a in only_this if any(a.startswith(t) for t in tiers)]
    if lane_named:
        pick = sorted(lane_named, key=lambda a: (len(a), a))[0]
        return pick, "proxy:%s" % pick, True
    if only_this:
        pick = sorted(only_this, key=lambda a: (len(a), a))[0]
        return pick, "proxy:%s" % pick, False
    if any(model == litellm_model for _alias, model in rows):
        return litellm_model, "proxy:byname", False
    # Nothing. There is no such thing as a passthrough here: measured 2026-09-09, the proxy answers
    # `400 /chat/completions: Invalid model name passed in model=nvidia_nim/nvidia/nemotron-3-super-120b-a12b`
    # for a string that is in no deployment. So `unrouted` is a fact about the fleet, not a shortage of
    # cleverness, and the caller must record it instead of measuring the provider and filing the answer
    # under a key that claims the gateway said it.
    return None, "unrouted: %s is in no deployment" % str(litellm_model)[:50], False


def proxy_attempt(address, model_label=None, forced=False, system=SYSTEM_NUDGE, filler="",
                  max_tokens=None, timeout=120, token=None):
    """(ok, note, served) through the gateway. `ok is None` means we could not ask, which is not a verdict."""
    token = token or master_key()
    if not token:
        return None, "no gateway key", ""
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": (filler or "") + TOOL_ASK})
    body = {"model": address, "messages": messages, "tools": TOOL_SCHEMA,
            "max_tokens": max_tokens or output_floor()}
    if forced:
        body["tool_choice"] = "required"
    # Unprompted attempts send no `tool_choice` at all, on either path. "auto" is the default, and the
    # direct call omits it, so omitting it here keeps the two requests identical but for the transport.
    request = urllib.request.Request(
        PROXY + "/chat/completions", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + token})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.load(response)
            served = response.headers.get("x-litellm-model-name") or ""
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:200]
        except Exception:                                            # noqa: BLE001
            detail = ""
        return None, "HTTP %s %s" % (e.code, " ".join(detail.split())[:90]), ""
    except Exception as e:                                           # noqa: BLE001
        return None, str(e)[:90], ""
    served = served or str(data.get("model") or "")
    message = ((data.get("choices") or [{}])[0].get("message") or {})
    ok, note = judge(message)
    if model_label and served and model_label not in served:
        # The router answered from a sibling of the group we named. The verdict belongs to whoever
        # answered, so say who that was rather than filing it under the model we meant to ask.
        note = ("%s [answered by %s]" % (note, served[:50])).strip()
    return ok, note, served


def direct_attempt(url, keyvar, model, forced=False, system=SYSTEM_NUDGE, filler="",
                   max_tokens=300, timeout=90):
    """(ok, note) straight at the provider - the second verdict, `tools_ok_direct`."""
    if "generativelanguage.googleapis.com" in str(url):
        return _google_direct(model, forced=forced, system=system, timeout=timeout)
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": (filler or "") + TOOL_ASK})
    body = {"model": model, "max_tokens": max_tokens, "tools": TOOL_SCHEMA, "messages": messages}
    if forced:
        body["tool_choice"] = "required"
    headers = {"Content-Type": "application/json", "User-Agent": "context-bench/1.0"}
    if keyvar:
        api_key = env_value(keyvar)
        if not api_key:
            return None, "no key"
        headers["Authorization"] = "Bearer " + api_key
    request = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.load(response)
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:200]
        except Exception:                                            # noqa: BLE001
            detail = ""
        flat = " ".join(detail.split())
        # "Function id ..." complains about the shape of an identifier this probe composes, not about the
        # model: in real work LiteLLM composes those ids. A veto for such a 400 vetoes our own formatting.
        if e.code == 400 and "function id" in flat.lower():
            return None, "our tool-id format did not suit the service"
        return None, "HTTP %s %s" % (e.code, flat[:60])
    except Exception as e:                                           # noqa: BLE001
        return None, str(e)[:70]
    return judge(((data.get("choices") or [{}])[0].get("message") or {}))


def _google_direct(model, forced=False, system=None, timeout=90):
    """Google through native generateContent - the route LiteLLM itself takes.

    Google's OpenAI-compatible gateway answers these requests with prose while the native one returns a
    correct functionCall, so measuring the compatible one recorded "cannot call tools" about a route
    nobody uses.
    """
    api_key = env_value("GEMINI_API_KEY")
    if not api_key:
        return None, "no key"
    url = ("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s"
           % (model, api_key))
    body = {"contents": [{"role": "user", "parts": [{"text": TOOL_ASK}]}],
            "tools": google_declaration()}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    if forced:
        body["toolConfig"] = {"functionCallingConfig": {"mode": "ANY"}}
    request = urllib.request.Request(url, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.load(response)
    except urllib.error.HTTPError as e:
        return None, "HTTP %s %s" % (e.code, " ".join(e.read().decode("utf-8", "replace")[:80].split()))
    except Exception as e:                                           # noqa: BLE001
        return None, str(e)[:70]
    return judge_google((data.get("candidates") or [{}])[0])


def verdict(attempt, tries=3):
    """(ok, note) from `tries` unprompted attempts and, if none of them called, one forced attempt.

    Three attempts because one measures a coin toss: minimax-m3 returned prose, landed in the ban list, and
    made a correct call on the very next request. So the share is the answer, not the single fact.

    `attempt(forced=False)` must return (ok, note) with `ok is None` for "could not ask" - a limit, a 404,
    a missing key. None of those is a verdict about the model, and none of them may be written as one.
    """
    results, notes, unknown = [], [], None
    for _ in range(max(1, tries)):
        ok, note = attempt(False)
        if ok is None:
            unknown = note
            break
        results.append(bool(ok))
        if note:
            notes.append(note)
    if unknown is not None and not results:
        return None, unknown
    if not results:
        return None, "could not ask"
    hits = sum(1 for r in results if r)
    rate = "%d/%d" % (hits, len(results))
    if hits == len(results):
        return True, rate
    if hits:
        return True, "%s - unstable (%s)" % (rate, "; ".join(notes[:2]))
    forced, forced_note = attempt(True)
    if forced:
        return True, "%s unprompted, but with tool_choice=required - a correct call" % rate
    if forced is None:
        # The provider would not let us ask, which is not the model's answer. Measured 2026-09-04: OpenCode
        # returns 400 "tool_choice does not support being set to required or object in thinking mode" for
        # every model with a thinking mode. A veto there records a gateway restriction as a model defect.
        return None, "%s unprompted; forcing unavailable: %s" % (rate, forced_note or "no answer")
    return False, "%s: %s; forced: %s" % (rate, "; ".join(notes[:2]), forced_note or "also no")


def rate_from(note):
    """The share of successful calls read back out of the note, 0..1 - the planner ranks by this."""
    text = str(note or "")
    if "tool_choice=required" in text:
        return 0.34                                        # only when forced: worse than doing it unprompted
    match = re.search(r"\b(\d)/(\d)\b", text)
    if match and int(match.group(2)):
        return round(int(match.group(1)) / float(match.group(2)), 2)
    return None


def fixture_id():
    """A name for the fixture a verdict was measured with, so a record says which one it was.

    Without it the store cannot be read: 180 records were written by a fixture that asked for a field it
    never declared, and nothing in them said so.
    """
    return "%s(%s)" % (TOOL_NAME, ",".join(required_fields()))


def stamp():
    return time.strftime("%Y-%m-%d %H:%M")
'''


def main():
    if not os.path.isdir(MODULE_DIR):
        os.makedirs(MODULE_DIR, 0o755)
    ast.parse(BODY)                                          # never install something that will not import
    if os.path.exists(MODULE):
        current = io.open(MODULE, encoding="utf-8").read()
        if current == BODY:
            print("tool_probe.py is already the current one - nothing to do")
            return 0
        os.replace(MODULE, MODULE + ".bak-tools-ok-through-the-proxy")
        print("kept the previous copy as tool_probe.py.bak-tools-ok-through-the-proxy")
    tmp = MODULE + ".new"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        fh.write(BODY)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, MODULE)
    os.chmod(MODULE, 0o644)
    sys.path.insert(0, MODULE_DIR)
    import tool_probe
    assert tool_probe.required_fields() == ("path", "old_str", "new_str"), tool_probe.required_fields()
    ok, note = tool_probe.judge({"tool_calls": [{"function": {
        "name": "edit_file",
        "arguments": '{"path":"/a","old_str":"x","new_str":"y"}'}}]})
    assert ok and not note, (ok, note)
    # The call the old fixture produced and then rejected: no mode switch exists to answer this way now.
    bad, why = tool_probe.judge({"tool_calls": [{"function": {
        "name": "edit_file", "arguments": '{"command":"view","path":"/a","old_str":""}'}}]})
    assert bad is False and "old_str" in why and "new_str" in why, (bad, why)
    print("installed %s" % MODULE)
    print("   required fields (from the schema): %s" % ", ".join(tool_probe.required_fields()))
    print("   output floor read from the hook:   %d" % tool_probe.output_floor())
    print("   agent tiers read from the hook:    %s" % ", ".join(tool_probe.agent_tiers()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
