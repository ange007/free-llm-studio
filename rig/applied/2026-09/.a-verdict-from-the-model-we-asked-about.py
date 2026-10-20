#!/usr/bin/env python3
"""A tool-call verdict must describe the model it is filed under.

Measured on LXC 104, 2026-09-13 00:04 EEST. `model-context-bench --tools-only
nim:nvidia/nemotron-3-super-120b-a12b` printed `tool call: True 3/3 via proxy:review-fb2` and wrote
`tools_ok: true` to bench-big.json under `nim|nvidia/nemotron-3-super-120b-a12b` - while the record's own
`tools_served` said `openai/deepseek-v4.1-flash`. A different model answered and the verdict was filed
under nemotron's key.

The mechanism, read out of the live config rather than guessed:

    router_settings:
      model_group_alias:
        code-fb1: code      code-fb2: code            plan-fb1: plan    plan-fb2: plan
        review-fb1: review  review-fb2: review        reasoning-fb2: reasoning

`tool_probe.proxy_address` prefers a group whose only member is the deployment and whose name the hook
recognises as an agent lane - and every `<lane>-fbN` name is exactly that. But LiteLLM rewrites a name
through `model_group_alias` *before* it routes, so naming `review-fb2` asks the `review` group, whose head
today is `opencode-go deepseek-v4.1-flash`. The probe's preferred rung is the one rung that cannot reach
the deployment it names. nemotron's only single-member group is `review-fb2`, so every gateway measurement
of it went to the review lane instead.

This is the same disease `rig-model-06` exists to cure - a verdict measured somewhere other than where it
is filed - so it is fixed here rather than left as a note.

Two changes, because one alone is not enough:

  A. `tool_probe.group_aliases()` reads `router_settings.model_group_alias`, and `proxy_address` refuses a
     group name the router rewrites. nemotron then falls to rung 3, `proxy:byname`
     (`nvidia_nim/nvidia/nemotron-3-super-120b-a12b`), which the 2026-09-09 measurement in the task file
     proved reaches the deployment itself. Without this the deployment becomes unmeasurable, not merely
     honest.

  B. `model-context-bench.measure_tools` compares the model that actually answered against the model it
     asked about, and voids the gateway verdict when they differ. An alias rewrite is not the only way a
     sibling can answer - a 429 on the deployment falls through the group's fallback chain after the
     request is already in flight - and no address-picking rule can prevent that. `None` is "we could not
     ask about this model", which `merge_record` already files as `tools_last_error` while leaving any
     known verdict alone; a wrong `true` is what this task exists to stop.

Idempotent: both edits are skipped when already present. `ast.parse` before install, backup to
`.bak-a-verdict-from-the-model-we-asked-about`, `os.replace` after `fsync`.
"""
import ast
import io
import os
import shutil
import sys

SLUG = "a-verdict-from-the-model-we-asked-about"
MODULE = "/usr/local/lib/free-llm/tool_probe.py"
BENCH = "/usr/local/bin/model-context-bench"

DEPLOYMENTS_TAIL = "    return rows\n\n\n# How a litellm model string names a provider"

GROUP_ALIASES_FN = '''    return rows


def group_aliases(path=CONFIG):
    """Every group name `router_settings.model_group_alias` rewrites, as a set.

    Such a name is not an address for the deployment that happens to be its only member: the router
    replaces the name before it routes, so the request is served by whatever the alias points at.
    Measured 2026-09-13 - `review-fb2`, whose only member is nvidia_nim/nvidia/nemotron-3-super-120b-a12b,
    is aliased to `review`; a probe naming it was answered by openai/deepseek-v4.1-flash, the review
    lane's head, and the 3/3 was filed under nemotron.
    """
    names, indent = set(), None
    try:
        lines = io.open(path, encoding="utf-8").readlines()
    except OSError:
        return names
    for line in lines:
        if not line.strip():
            continue
        here = len(line) - len(line.lstrip())
        if indent is None:
            if line.strip() == "model_group_alias:":
                indent = here
            continue
        if here <= indent:
            break
        key = line.strip().split(":", 1)[0].strip()
        if key:
            names.add(key)
    return names


# How a litellm model string names a provider'''

ONLY_THIS_ANCHOR = (
    "    only_this = [alias for alias, models in members.items() "
    "if models == {litellm_model}]\n")

ONLY_THIS_PATCHED = (
    "    only_this = [alias for alias, models in members.items() "
    "if models == {litellm_model}]\n"
    "    # A name `model_group_alias` rewrites is not this deployment's address: the router swaps the\n"
    "    # name before routing, so the request goes wherever the alias points. Measured 2026-09-13 -\n"
    "    # `review-fb2` (only member nvidia_nim/nvidia/nemotron-3-super-120b-a12b) is aliased to\n"
    "    # `review`, and a probe naming it was answered by openai/deepseek-v4.1-flash, filed as 3/3\n"
    "    # under nemotron. Dropping these leaves rung 3, `proxy:byname`, which does reach the deployment.\n"
    "    redirected = group_aliases(path)\n"
    "    only_this = [alias for alias in only_this if alias not in redirected]\n")

BENCH_ANCHOR = "        ok, note = tool_probe.verdict(through_the_gateway)\n"

BENCH_PATCHED = (
    "        ok, note = tool_probe.verdict(through_the_gateway)\n"
    "        # Whoever answered owns the verdict. The router can serve a request from a sibling of the\n"
    "        # group named - an alias rewrite before routing, or a fallback after a 429 once the request\n"
    "        # is already in flight - and a verdict filed under the name we asked for would then describe\n"
    "        # a different model. Voided rather than attributed: `None` means \"could not ask about this\n"
    "        # one\", which `merge_record` files as `tools_last_error` without disturbing what is known.\n"
    "        answered = served[-1] if served else \"\"\n"
    "        if ok is not None and answered and model.replace(\":free\", \"\").lower() "
    "not in answered.lower():\n"
    "            ok, note = None, \"not measured: %s answered instead of %s\" % (answered[:60], model[:60])\n"
    "            path = \"%s -> served by %s\" % (path, answered[:40])\n")


def patch(path, edits):
    """edits: [(name, anchor, replacement)]; an anchor must appear exactly once unless already applied."""
    original = io.open(path, encoding="utf-8").read()
    text = original
    for name, anchor, replacement in edits:
        if replacement in text:
            print("   %-22s already present" % name)
            continue
        count = text.count(anchor)
        assert count == 1, "%s: anchor found %d time(s), expected 1" % (name, count)
        text = text.replace(anchor, replacement)
        print("   %-22s installed" % name)
    if text == original:
        return False
    ast.parse(text)                          # never install a file that will not import
    backup = "%s.bak-%s" % (path, SLUG)
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
        print("   backup -> %s" % backup)
    tmp = "%s.tmp-%s" % (path, SLUG)
    with io.open(tmp, "w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    shutil.copymode(path, tmp)
    os.replace(tmp, path)
    return True


def main():
    print("== %s ==" % MODULE)
    module_text = io.open(MODULE, encoding="utf-8").read()
    assert "def proxy_address(" in module_text, "tool_probe has no proxy_address"
    edits = []
    if "def group_aliases(" not in module_text:
        assert module_text.count(DEPLOYMENTS_TAIL) == 1, "the anchor after deployments() is not unique"
        edits.append(("group_aliases", DEPLOYMENTS_TAIL, GROUP_ALIASES_FN))
    else:
        print("   %-22s already present" % "group_aliases")
    edits.append(("proxy_address filter", ONLY_THIS_ANCHOR, ONLY_THIS_PATCHED))
    changed_module = patch(MODULE, edits)

    print("== %s ==" % BENCH)
    changed_bench = patch(BENCH, [("served check", BENCH_ANCHOR, BENCH_PATCHED)])

    sys.path.insert(0, os.path.dirname(MODULE))
    sys.modules.pop("tool_probe", None)
    import tool_probe
    aliases = tool_probe.group_aliases()
    print()
    print("group_aliases(): %d name(s) the router rewrites" % len(aliases))
    print("   a sample: %s" % ", ".join(sorted(aliases)[:6]))
    for lm in ("nvidia_nim/nvidia/nemotron-3-super-120b-a12b",
               "openrouter/inclusionai/ling-3.0-flash-vl:free"):
        print("proxy_address(%s)" % lm)
        print("   -> %s" % (tool_probe.proxy_address(lm),))
    print()
    print("changed: module=%s bench=%s" % (changed_module, changed_bench))
    return 0


if __name__ == "__main__":
    sys.exit(main())
