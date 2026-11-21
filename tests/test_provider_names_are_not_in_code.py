"""No provider name is written into a conditional, a comparison, a prefix test or a lookup table of the gateway files
that read the registry through `provider_map` (rig-model-2026-10-04-provider-map-s01 / s02 / s03).

Owner principle 2026-10-04: behaviour is derived from the registry and from what a provider answers; a real quirk is
registry data, never `if provider == "ollama"`. The check is on the syntax tree, so a comment or a docstring that tells
the story of a provider is not code and is not flagged; what is flagged is a string constant naming a provider inside a
comparison (`==`, `in`, `not in`), a `startswith`/`endswith` argument, a dict key or a tuple/list/set assigned to a name.

REMAINING lists what is still there, file by file, with the slice that removes it: the one source of quota state (s04), the
serving headers (s05), body quirks (s06), sign-in (s08). A literal that is not listed fails the test; a listed one that is
gone fails it too, so the list cannot go stale and only ever shrinks."""
import ast
import os

import conftest

LITELLM = conftest.GATEWAY_DIR
FILES = [conftest.gateway_file(name) for name in (
    "provider_map.py", "plan_limits.py", "capability_carry.py", "quota_gate.py", "last_chance.py", "lane_policy.py", "lane_roles.py", "last-chance-scrub",
    "latency_plan.py", "local_window.py", "model-plan", "model-daily-cap", "model-usage-json",
    "provider-state", "model-context-bench", "chain-audit", "policy-drift", "model-watch", "model-guard", "model-refusals",
    "model-autoroute", "model-widen", "model-repair",
    # 2026-11-10 (one source of provider identity): the files whose provider tables became registry data - the body quirks, the sign-in, a direct
    # call's endpoint and key, the free band
    "strip_thinking.py", "model-probe", "model-score", "nim-triage", "provider-apply", "capability_carry.py", "model-context-bench",
    "free_tier.py", "gateway_store.py",
    # 2026-11-10 part two: the listing parsers became the registry's listing description (s07), the sign-in allow-list the registry's (s08)
    "model-catalog", "model-audit", "oh-model-audit", "rig-api", "provider-discover")] + [
    os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-autodispatch")] + [
    os.path.join(conftest.GATEWAY_DIR, name) for name in ("budget_gate.py", "prune_guard.py", "tool_probe.py")] + [
    os.path.join(conftest.GATEWAY_LIB, name) for name in ("identity.py", "spend_window.py")]


def package_files(litellm):
    """Every Python file under `modelplan/`, the package the planner is being split into: held to the rule from the day a module is
    there. The explicit list above names files of one directory; a module that moved out of `model-plan` into this package would
    have left the check, and the owner's "no provider-specific code" rule with it."""
    out = []
    for base, dirs, names in os.walk(os.path.join(litellm, "modelplan")):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        out += [os.path.join(base, name) for name in sorted(names) if name.endswith(".py")]
    return out


def key_of(path):
    """What REMAINING calls a file: its name, or `modelplan/<path>` for one inside the package."""
    relative = os.path.relpath(path, LITELLM).replace(os.sep, "/")
    return relative if relative.startswith("modelplan/") else os.path.basename(path)


FILES += package_files(LITELLM)

# The bridge's own readers of a price class (2026-10-22, audit F2): what a deployment, a lane or a profile may cost is read from the planner's stamp
# (`model_info.price_class`, through `rigcore.common.ladder`), never from the name of a provider. The money guards below are held to the same rule.
RIGCORE = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore")
FILES += [os.path.join(RIGCORE, *name.split("/")) for name in (
    "gateway.py", "common/ladder.py", "dispatcher/laneread.py", "telegram/commands_settings.py", "review/independence.py", "panel/attemptlane.py",
    "panel/dispatching.py", "dispatch.py", "lanes.py", "panel/models.py", "panel/allmodels.py", "panel/carried_registry.py")]

PROVIDER_LITERALS = {
    "ollama", "ollama_chat", "lmstudio", "nvidia_nim", "nim", "gemini", "google", "openrouter", "openrouter-free", "mistral",
    "groq", "cloudflare", "opencode-go", "opencode", "github_copilot", "llm7", "openai", "vertex_ai", "hosted_vllm"}
NAMED = PROVIDER_LITERALS | {name + "/" for name in PROVIDER_LITERALS}

# (file, literal) -> why it is still there, and which slice takes it out
REMAINING = {
    ("modelplan/settings.py", "google"): "INDEX_VENDORS: vendor namespaces of a model id, rating data, not providers",
    ("modelplan/settings.py", "openai"): "INDEX_VENDORS: vendor namespaces of a model id, rating data, not providers",
    ("model-catalog", "ollama"): "the local runtime's own lister (its tags, then each model's /api/show); every other account is the registry's listing",
}


def hits(path):
    source = open(path, encoding="utf-8").read()
    tree = ast.parse(source, path)
    found = set()

    def strings(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value
        elif isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            for item in node.elts:
                for value in strings(item):
                    yield value

    for node in ast.walk(tree):
        values = []
        if isinstance(node, ast.Compare):
            for side in [node.left] + list(node.comparators):
                values += list(strings(side))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("startswith", "endswith"):
            for arg in node.args:
                values += list(strings(arg))
        elif isinstance(node, ast.Dict):
            values += [key.value for key in node.keys if isinstance(key, ast.Constant) and isinstance(key.value, str)]
        elif isinstance(node, ast.Assign) and isinstance(node.value, (ast.Tuple, ast.List, ast.Set)):
            values += list(strings(node.value))
        found |= {value for value in values if value in NAMED}
    return found


def test_the_migrated_files_name_no_provider_in_a_conditional_or_a_table():
    offences, seen = [], set()
    for path in FILES:
        name = key_of(path)
        for literal in sorted(hits(path)):
            seen.add((name, literal))
            if (name, literal) not in REMAINING:
                offences.append("%s: %r" % (name, literal))
    assert not offences, ("a provider name in code - derive it from the registry through provider_map (a quirk is a registry "
                          "field): " + "; ".join(offences))
    stale = sorted(set(REMAINING) - seen)
    assert not stale, "REMAINING lists literals that are gone - delete the entries: %r" % stale


def test_the_provider_readers_name_no_provider_not_even_the_generic_prefix():
    """C11 of the identity cutover: the generic words are the registry's `endpoint.generic_prefixes`; provider_map and identity name none."""
    for path in (os.path.join(LITELLM, "provider_map.py"), os.path.join(LITELLM, os.pardir, "lib", "identity.py")):
        source = open(path, encoding="utf-8").read()
        names = {node.value for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Constant) and isinstance(node.value, str)}
        assert not (names & NAMED), (path, names & NAMED)


def test_the_planner_package_is_inside_the_scan(tmp_path):
    """Armed on a scratch tree (a provider name in a conditional, two levels down) and on the real package."""
    deep = tmp_path / "modelplan" / "deep"
    deep.mkdir(parents=True)
    (deep / "quirk.py").write_text('def f(provider):\n    return provider == "ollama"\n')
    (tmp_path / "modelplan" / "__pycache__").mkdir()
    (tmp_path / "modelplan" / "__pycache__" / "x.py").write_text("")
    found = package_files(str(tmp_path))
    assert [os.path.basename(p) for p in found] == ["quirk.py"]
    assert hits(found[0]) == {"ollama"}
    assert key_of(os.path.join(LITELLM, "modelplan", "deep", "quirk.py")) == "modelplan/deep/quirk.py"
    assert key_of(os.path.join(LITELLM, "model-plan")) == "model-plan"
    assert os.path.join(LITELLM, "modelplan", "__init__.py") in FILES
