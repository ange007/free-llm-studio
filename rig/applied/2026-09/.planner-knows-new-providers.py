# -*- coding: utf-8 -*-
"""The planner had no route for a new provider, so it dropped it without a word.

Cerebras had a working key, three models in the catalogue and inherited ratings up to 69 - above the agent
floor - and `model-plan` never mentioned it. Not "rejected", not "too slow": absent. Its `PREFIX`, `KEY_ENV`
and `API_BASE` maps are hand-written per provider, and a basket missing from them cannot be turned into a
`model_list` entry, so it is skipped silently.

That is the last thing standing between "a key was added from the panel" and "the router uses it". So:

* the three maps learn every provider the registry knows, read from the registry rather than typed here -
  the registry already carries the prefix, the env variable and the base URL for each;
* and a basket with no route now says so out loud instead of vanishing, because "silently skipped" is the
  hardest kind of failure to find.
"""
import ast
import io
import json

TOOL = "/usr/local/bin/model-plan"
REGISTRY = "/etc/litellm/providers-registry.json"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(TOOL, encoding="utf-8").read())

HELPER = lf('''
def learn_providers_from_registry():
    """Teach PREFIX / KEY_ENV / API_BASE every provider the registry knows.

    These three maps used to be hand-written, and a basket missing from them was dropped without a message:
    Cerebras had a key, three rated models and no route. The registry already carries the prefix, the
    variable and the base URL for each provider, so this reads them instead of asking anybody to remember.
    Hand-written entries win - they encode exceptions the registry does not know about.
    """
    try:
        import json as _json
        data = _json.load(open("/etc/litellm/providers-registry.json", encoding="utf-8"))
    except Exception:                                             # noqa: BLE001 - then nothing is learned
        return 0
    learned = 0
    for item in data.get("providers") or []:
        basket = item.get("allowance") or item.get("id")
        if not basket:
            continue
        if item.get("prefix") and basket not in PREFIX:
            PREFIX[basket] = item["prefix"]
            learned += 1
        env = (item.get("env") or [None])[0]
        if env and basket not in KEY_ENV and item.get("secret") is not False:
            KEY_ENV[basket] = "os.environ/" + env
        if item.get("api_base") and basket not in API_BASE:
            # Only where the prefix is generic: a provider LiteLLM knows natively brings its own endpoint.
            if str(item.get("prefix") or "").startswith("openai/"):
                API_BASE[basket] = item["api_base"]
    return learned


_LEARNED = learn_providers_from_registry()
''')
if "def learn_providers_from_registry(" not in text:
    anchor = lf("\ndef denied(")
    assert anchor in text, "the anchor moved"
    text = text.replace(anchor, HELPER + anchor, 1)
    print("  the planner learns providers from the registry")

# and a basket with no route is reported rather than dropped
OLD = lf('''def as_entry(alias, item):''')
NEW = lf('''def route_missing(item):
    """A candidate whose provider has no route: say so, once per provider, instead of dropping it."""
    provider = item.get("provider")
    if provider in PREFIX:
        return False
    if provider not in route_missing.said:
        route_missing.said.add(provider)
        print("   %s has candidates but no route (prefix/key/base unknown) - it will not be used"
              % provider)
    return True


route_missing.said = set()


def as_entry(alias, item):''')
if "def route_missing(" not in text:
    assert OLD in text, "as_entry is not where expected"
    text = text.replace(OLD, NEW, 1)
    print("  a provider with no route is reported")

ast.parse(text)
io.open(TOOL + ".bak-learn", "w", encoding="utf-8").write(lf(io.open(TOOL, encoding="utf-8").read()))
io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
print("  model-plan parses")

# what it now knows
data = json.load(io.open(REGISTRY, encoding="utf-8"))
print("  registry providers: %d" % len(data.get("providers") or []))
