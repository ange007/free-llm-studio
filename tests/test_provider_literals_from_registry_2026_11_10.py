"""rig-core-2026-11-10-provider-literals-are-read-from-the-registry: the provider names the code may not hold are the REGISTRY's, not a hand list.

`test_provider_names_are_not_in_code.py` holds a hand list of 19 names and a hand list of files; a provider added to the registry was in neither. Here the set of literals is every
`id`, `allowance`, prefix word and alias of `providers-registry.json`, plus each entry's `adapter.catalog.free_marker` and `spent_words` (read wherever they are in the entry), and every
executable file of the core's gateway directory (`core/litellm`: a `.py` file or a script with a shebang, `modelplan/` included) is scanned: a string constant of that set inside a comparison, a
`startswith`/`endswith` argument, a dict key or a tuple/list/set assigned to a name is a hit (the same syntax-tree rule as the older test, so a docstring that tells a provider's story is not).

REMAINING lists the hits that are there today, file by file, with the reason. A hit not listed fails the test; a listed one that is gone fails it too, so the list only ever shrinks.
The core files in it are the core's to change (`free-llm`, not this repo): the entries are what the core's own identity work takes out."""
import ast
import json
import os

import conftest

CORE_LITELLM = conftest.GATEWAY_DIR
REGISTRY = os.path.join(CORE_LITELLM, "providers-registry.json")

# file relative to core/litellm -> (the literals still in it, why). Measured 2026-11-10 against the pinned core; the core files are not edited from this repo (the core's identity
# and provider-map batch takes them out: `identity.names_of`, `provider_map`, the registry's `adapter` data).
_BASKET_TABLES = "a hand table of the first baskets (a name -> basket map) that predates the registry reader: to be read from `provider_map` (core identity batch)"
_BY_FILE = {
    "model-audit": (("gemini/", "google", "groq", "groq/", "mistral", "mistral/", "nim", "nvidia_nim/", "openrouter", "openrouter-free", "openrouter/"),
                    "provider_of(): the prefix -> basket ladder (lines 128-136), " + _BASKET_TABLES),
    "model-catalog": (("google", "groq", "mistral", "nim", "ollama", "openrouter"), "the catalogue's listed-basket tables (lines 104, 705): " + _BASKET_TABLES),
    "model-bootstrap": (("ollama",), "a local-basket test (lines 179, 306): to be asked of `provider_map.is_local`"),
    "model-setup": (("google", "groq", "mistral", "nim", "ollama", "openrouter"), "the setup wizard's basket tables (lines 120, 326, 340): " + _BASKET_TABLES),
    "model-repair": (("free-models-per-day",), "the spent word of a quota refusal (line 255): the registry's `spent_words`, to be read through the adapter"),
    "model-probe": (("google", "groq", "mistral", "nim", "ollama", "openrouter"), _BASKET_TABLES),
    "model-score": (("google", "groq", "mistral", "nim", "ollama", "openrouter"), _BASKET_TABLES),
    "nim-triage": (("google", "groq", "nim", "openrouter"), _BASKET_TABLES),
    "llm-verify": (("gemini", "mistral"), _BASKET_TABLES),
    "strip_thinking.py": (("mistral", "mistral/"), "a body quirk of one provider's replies: registry `adapter` data (provider-map s06)"),
    "copilot-signin": (("chatgpt", "github_copilot"), "the sign-in flow of two providers: `adapter.signin` (provider-map s08)"),
    "provider-apply": (("github_copilot", "openai_codex"), "the sign-in table: `adapter.signin` (provider-map s08)"),
    "provider-state": (("github_copilot", "openai_codex"), "the sign-in table: `adapter.signin` (provider-map s08)"),
    "modelplan/settings.py": (("cohere", "google", "openai", "xai", "zai"), "INDEX_VENDORS: vendor namespaces of a model id, rating data, not providers"),
    "quality-index-build": (("openrouter",), "a rating source's own name (its leaderboard), not a routing decision"),
    "local_window.py": (("azure",), "a cloud-host word in a local-window rule: not a registry provider's behaviour; to be read from the registry or dropped"),
    "provider-audit": (("azure/", "bedrock/", "cerebras/", "codestral/", "cohere/", "deepinfra/", "deepseek/", "featherless", "fireworks_ai/", "gemini/", "groq/", "huggingface/", "kimi",
                        "kimi_code", "lmstudio", "mistral/", "nebius/", "nvidia_nim/", "ollama/", "ollama_cloud", "openai/", "openai_codex", "opencode_go/", "opencode_zen/", "openrouter/",
                        "qwencloud", "qwencloud_coding", "sambanova/", "together_ai/", "vercel", "vertex_ai/", "xai/"),
                       "the audit compares the registry against LiteLLM's own provider names: the upstream's spellings are its subject, not a routing rule"),
    "provider-upstream": (("bedrock", "vertex_ai"), "the audit of the upstream's provider namespaces: the upstream's spellings are its subject"),
}
REMAINING = {(name, literal): why for name, (literals, why) in _BY_FILE.items() for literal in literals}


def _strings(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value
    elif isinstance(node, ast.JoinedStr):
        return
    elif isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        for item in node.elts:
            for value in _strings(item):
                yield value


def registry_literals(registry=None):
    """Every id, allowance, prefix word (with and without its slash) and alias of the registry, and every `free_marker` and `spent_words` it holds anywhere in an entry."""
    data = registry if registry is not None else json.load(open(REGISTRY, encoding="utf-8"))
    found = set()

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key in ("free_marker", "spent_words") and isinstance(value, str) and value.strip():
                    found.add(value.strip())
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    for entry in data.get("providers") or []:
        for field in ("id", "allowance", "prefix"):
            word = str(entry.get(field) or "").strip()
            if word:
                found |= {word, word.rstrip("/")}
        found |= {str(alias).strip() for alias in entry.get("aliases") or [] if str(alias).strip()}
        walk(entry)
    return {word for word in found if word}


def hits(path, literals):
    tree = ast.parse(open(path, encoding="utf-8").read(), path)
    found = set()
    for node in ast.walk(tree):
        values = []
        if isinstance(node, ast.Compare):
            for side in [node.left] + list(node.comparators):
                values += list(_strings(side))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("startswith", "endswith"):
            for arg in node.args:
                values += list(_strings(arg))
        elif isinstance(node, ast.Dict):
            values += [key.value for key in node.keys if isinstance(key, ast.Constant) and isinstance(key.value, str)]
        elif isinstance(node, ast.Assign) and isinstance(node.value, (ast.Tuple, ast.List, ast.Set)):
            values += list(_strings(node.value))
        found |= {value for value in values if value in literals}
    return found


def executable_files(base):
    """Every Python file and every shebang script under `base` (`__pycache__` skipped), as paths."""
    out = []
    for folder, dirs, names in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(names):
            path = os.path.join(folder, name)
            if name.endswith(".py"):
                out.append(path)
            elif "." not in name:
                with open(path, "rb") as handle:
                    first = handle.readline()
                if first.startswith(b"#!") and b"python" in first:
                    out.append(path)
    return out


def scan(base, literals):
    found = {}
    for path in executable_files(base):
        try:
            names = hits(path, literals)
        except (SyntaxError, UnicodeDecodeError):
            continue
        for literal in names:
            found[(os.path.relpath(path, base).replace(os.sep, "/"), literal)] = True
    return found


def test_the_literal_set_comes_from_the_registry_not_from_a_list_here():
    literals = registry_literals()
    registry = json.load(open(REGISTRY, encoding="utf-8"))
    ids = {entry["id"] for entry in registry["providers"]}
    assert ids <= literals and "nvidia_nim/" in literals
    assert {entry.get("allowance") for entry in registry["providers"] if entry.get("allowance")} <= literals
    assert "-free" in literals and "free-models-per-day" in literals, "a free marker and a spent word are provider words too"
    small = registry_literals({"providers": [{"id": "zed", "allowance": "zed-pool", "prefix": "zed/", "aliases": ["zedd"], "adapter": {"catalog": {"free_marker": "-gratis"}, "x": {"spent_words": "all-gone"}}}]})
    assert small == {"zed", "zed/", "zed-pool", "zedd", "-gratis", "all-gone"}


def test_a_hit_is_found_in_a_script_without_an_extension_and_in_a_nested_package(tmp_path):
    (tmp_path / "modelplan" / "deep").mkdir(parents=True)
    (tmp_path / "modelplan" / "deep" / "q.py").write_text('def f(p):\n    return p == "zed"\n')
    (tmp_path / "tool").write_text('#!/usr/bin/env python3\nTABLE = {"zed": 1}\n')
    (tmp_path / "notes.txt").write_text('p == "zed"')
    assert scan(str(tmp_path), {"zed"}) == {("modelplan/deep/q.py", "zed"): True, ("tool", "zed"): True}


def test_no_provider_word_of_the_registry_is_in_the_core_gateway_code_but_the_listed():
    seen = set(scan(CORE_LITELLM, registry_literals()))
    new = sorted(seen - set(REMAINING))
    gone = sorted(set(REMAINING) - seen)
    assert not new, "a provider word of the registry in code - read it from the registry through provider_map (a quirk is registry data), or list it in REMAINING with the reason: %r" % new
    assert not gone, "REMAINING lists hits that are gone - delete the entries: %r" % gone
    assert all(str(why).strip() for why in REMAINING.values()), "every remaining hit says why"
