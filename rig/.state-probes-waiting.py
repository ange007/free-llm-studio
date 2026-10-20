# -*- coding: utf-8 -*-
"""A provider stuck on "waiting" forever is the same lie as "not added". Ask it once.

Cerebras has a key, three rated models and a route, and answers `402 Payment required to access this
resource` on every completion. LLM7 has a key, 44 models, and answers `402 Insufficient balance` because its
million-token day is spent. In both cases the planner correctly refuses to route there - so no traffic
appears, so the state stays `waiting`, so the panel says "waiting" about something that will never work
until a person does something.

So `provider-state` makes one small call per waiting provider: ten tokens, the cheapest model it lists, and
the answer recorded as it came. `waiting` then means "asked, nothing yet"; a provider that refuses says why,
in its own words, on the page where the key was entered.

One call per provider per pass, only for providers that have a key and no traffic today. A provider that is
working is never probed - its traffic is the answer.
"""
import ast
import io

TOOL = "/usr/local/bin/provider-state"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(TOOL, encoding="utf-8").read())

HELPER = lf('''
def probe(item, catalogue_ids):
    """One ten-token completion, to turn "waiting" into an answer. Returns (ok, note)."""
    base = item.get("api_base")
    if not base:
        return None, ""
    model = (catalogue_ids or [None])[0]
    if not model:
        return None, "no model to ask with"
    key = ""
    for name in item.get("env") or []:
        key = env_value(name)
        if key:
            break
    if not key and item.get("secret") is not False:
        return None, ""

    body = json.dumps({"model": model, "max_tokens": 10,
                       "messages": [{"role": "user", "content": "say ready"}]}).encode()
    request = urllib.request.Request(base.rstrip("/") + "/chat/completions", data=body,
                                     headers={"Content-Type": "application/json"})
    if key:
        request.add_header("Authorization", "Bearer " + key)
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            answer = json.load(response)
        text = ((answer.get("choices") or [{}])[0].get("message") or {}).get("content")
        return True, ("answered: %s" % str(text)[:40]) if text else "answered with no text"
    except urllib.error.HTTPError as error:
        detail = ""
        try:
            payload = json.load(error)
            detail = str((payload.get("error") or payload).get("message") or "")[:70]
        except Exception:                                         # noqa: BLE001
            detail = ""
        return False, ("HTTP %s%s" % (error.code, (" - " + detail) if detail else ""))
    except Exception as error:                                    # noqa: BLE001
        return False, str(error)[:70]


def env_value(name):
    try:
        for line in io.open(ENV_FILE, encoding="utf-8"):
            if line.strip().startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def catalogue_ids_for(basket):
    try:
        data = json.load(io.open(CATALOGUE, encoding="utf-8"))
    except Exception:                                             # noqa: BLE001
        return []
    items = (data.get("models") or {}).get(basket) or []
    return [str(item.get("id")) for item in items if isinstance(item, dict) and item.get("id")]

''')
if "def probe(item, catalogue_ids)" not in text:
    text = text.replace(lf("\ndef main():"), HELPER + lf("\ndef main():"), 1)

OLD = lf('''        if not key_present:
            state = "not_added"
        elif calls == 0:
            state = "waiting"''')
NEW = lf('''        note = ""
        if not key_present:
            state = "not_added"
        elif calls == 0:
            # Nothing has routed here, so ask once: `waiting` for ever is as unhelpful as `not added`.
            ok, note = probe(item, catalogue_ids_for(basket))
            if ok is False:
                state = "failing"
            elif ok is True:
                state = "waiting"
                note = note or "answered a probe; nothing has routed here yet"
            else:
                state = "waiting"''')
if "ask once: `waiting` for ever" in text:
    print("  the state tool already probes")
else:
    assert OLD in text, "the state decision is not as expected"
    text = text.replace(OLD, NEW, 1)

OLD = lf('''            "last_error": row.get("last_error") or "",''')
NEW = lf('''            "last_error": row.get("last_error") or (note if state == "failing" else ""),
            "note": note,''')
if '"note": note,' not in text:
    assert OLD in text, "the row is not as expected"
    text = text.replace(OLD, NEW, 1)

for module in ("urllib.request", "urllib.error"):
    if "import " + module not in text:
        text = text.replace("\nimport subprocess", "\nimport subprocess\nimport " + module, 1)

ast.parse(text)
io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
print("  provider-state asks a waiting provider once, and records what it said")
