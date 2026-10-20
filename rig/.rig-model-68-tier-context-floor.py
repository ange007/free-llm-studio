#!/usr/bin/env python3
"""rig-model-68: give `eligible()`'s context gate the tier's own request size.

MEASUREMENT this patch exists to make true (docs/TASKS/rig-model-68-...):

    `eligible()` in /usr/local/bin/model-plan (line ~1318) gated a candidate's context on the single
    global `pol.get("min_context", 0)` - `providers.yaml`'s `min_context: 25000` - the same number for
    every lane. `request_tokens_for(tier, pol)` (line ~1109) already existed, already supported a
    per-tier override (`tier.get("request_tokens")`), and was already read by `over_request_cap()` and
    `size_evidence_applies()` - but not by `eligible()`'s own context check. So `codestral-latest`
    (context 32000, llm7) cleared the global 25000 floor and was eligible for
    reasoning/code/plan/review/plan-paid, lanes whose measured traffic runs to the profile's
    70000-token condensation ceiling. It failed a 34411-token request in room pie-js-15 on 2026-09-13.

Two edits to model-plan, both mechanical and both idempotent:

  1. `eligible()`     line ~1318: `pol.get("min_context", 0)` -> `request_tokens_for(tier, pol)`
  2. `volume_reserve()` line ~1423: the same, for the same reason.

(2) is not cosmetic. `volume_reserve()` reads `eligible()` *inverted* - `if eligible(...): continue`,
because a reserve is by definition a model that did not pass the threshold - and then applies its own
global context floor. Tightening only (1) would have handed every model newly rejected for context
straight to the reserve path for `code`/`review`/`reasoning` (the three tiers in `volume_reserve.tiers`),
which is where `codestral-latest` would have come back in. Both floors move together or neither does.

`request_tokens_for()` falls back to `pol.get("min_context")` when the tier has no `request_tokens`,
so on its own this change is a no-op for every lane without an override and a *loosening* for
`fast`/`bulk` (6000 < 25000). The policy half of the fix - `request_tokens: 70000` on the five
size-sensitive lanes - lives in providers.yaml and is applied by `--policy`.

The same policy edit drops `rig-model-67`'s by-name `deny: codestral-latest` for those five lanes.
It was the symptom fix for exactly this condition; leaving it in place would hide whether the
structural gate works, and a by-name deny in a hand-edited file never expires. `--prove` shows the
lane refusing the model for the structural reason instead.

Usage:
    python3 .rig-model-68-tier-context-floor.py [--plan PATH] [--policy PATH] [--check]
    python3 .rig-model-68-tier-context-floor.py --prove [MODEL ...]

Both files are backed up to `<path>.bak-rig-model-68` (mode preserved via os.chmod before os.replace),
and model-plan is `ast.parse`d before it is installed: `model-autoroute`'s timer invokes model-plan, so
a file that does not compile stops the gateway re-planning itself.
"""

import argparse
import ast
import importlib.machinery
import io
import json
import os
import re
import sys

SLUG = "rig-model-68"
PLAN = "/usr/local/bin/model-plan"
POLICY = "/etc/litellm/providers.yaml"

# The lanes whose real traffic is size-sensitive. Measured in rig-canvas-40, on 15 415 real work calls:
#   reasoning p75 53 620 / p90 59 161   code p75 70 402 / p90 79 115
#   plan      p75 57 436 / p90 85 340   review p75 65 525 / p90 83 962
# 70000 is not a percentile someone picked: it is the agent profile's configured condenser
# `max_tokens`, the ceiling the rooms are actually held at, and it sits between the p75 and the p90 of
# every one of these five lanes. `plan-paid` runs the same agent work as `plan`.
SIZE_SENSITIVE = ("plan", "code", "review", "reasoning", "plan-paid")
REQUEST_TOKENS = 70000

# rig-model-67's by-name deny, now redundant: `eligible()` refuses this model on these lanes because
# 32000 < 70000, which is a fact about the model and the lane rather than a note someone wrote down.
STALE_DENY = "codestral-latest"

OLD_ELIGIBLE = '    if (item.get("context") or 0) and item["context"] < pol.get("min_context", 0):\n'
NEW_ELIGIBLE = (
    '    # The floor is the tier\'s own request size, not one global number for every lane.\n'
    '    # `request_tokens_for` falls back to `min_context` for a tier that never asked for a stricter\n'
    '    # floor, so a lane without `request_tokens` is unchanged. rig-model-68.\n'
    '    if (item.get("context") or 0) and item["context"] < request_tokens_for(tier, pol):\n'
)

OLD_RESERVE = '        if (m.get("context") or 0) < pol.get("min_context", 0):\n'
NEW_RESERVE = (
    '        # Same floor as `eligible()`, or this path readmits exactly what that one just rejected:\n'
    '        # a reserve is chosen from the models that did NOT pass the threshold. rig-model-68.\n'
    '        if (m.get("context") or 0) < request_tokens_for(tier, pol):\n'
)


def read(path):
    with io.open(path, encoding="utf-8") as fh:
        return fh.read()


def install(path, text, compile_python):
    if compile_python:
        ast.parse(text)              # never install a model-plan that does not parse
    backup = "%s.bak-%s" % (path, SLUG)
    if not os.path.exists(backup):
        with io.open(backup, "w", encoding="utf-8", newline="") as fh:
            fh.write(read(path))
        os.chmod(backup, os.stat(path).st_mode & 0o7777)
    mode = os.stat(path).st_mode & 0o7777
    tmp = "%s.%s.tmp" % (path, SLUG)
    with io.open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    os.chmod(tmp, mode)              # mode before replace: the file is never briefly 0644 root-only
    os.replace(tmp, path)


def patch_plan(path, check):
    src = read(path)
    done, todo = [], src
    for label, old, new in (("eligible", OLD_ELIGIBLE, NEW_ELIGIBLE),
                            ("volume_reserve", OLD_RESERVE, NEW_RESERVE)):
        if new.splitlines(True)[-1] in todo:
            done.append("%s: already on request_tokens_for" % label)
            continue
        if old not in todo:
            print("[!!] %s: neither the old line nor the new one is in %s" % (label, path))
            return False
        if todo.count(old) != 1:
            print("[!!] %s: %d matches, expected 1" % (label, todo.count(old)))
            return False
        todo = todo.replace(old, new)
        done.append("%s: min_context -> request_tokens_for(tier, pol)" % label)
    ast.parse(todo)
    for line in done:
        print("   %s" % line)
    if todo == src:
        print("[ok] %s already patched" % path)
        return True
    if check:
        print("[--check] %s would be rewritten (%d -> %d bytes)" % (path, len(src), len(todo)))
        return True
    install(path, todo, compile_python=True)
    print("[ok] %s patched, backup at %s.bak-%s" % (path, path, SLUG))
    return True


def drop_stale_deny(text):
    """Remove the `deny: codestral-latest: ...` block rig-model-67 wrote, and only that block.

    Keyed on the exact two-space `  codestral-latest:` line inside `deny:`; every line indented
    deeper than it, blank lines included, belongs to it and goes with it. `codestral-2508` and the
    `agent_unfit: codestral` entry are different keys and are left alone - they say something the
    context floor does not.
    """
    lines = text.splitlines(True)
    try:
        start = next(i for i, l in enumerate(lines) if l.rstrip("\r\n") == "deny:")
    except StopIteration:
        return text, False
    head = "  %s:" % STALE_DENY
    for i in range(start + 1, len(lines)):
        if lines[i].strip() and not lines[i].startswith(" "):
            break                                   # out of the deny block
        if lines[i].rstrip("\r\n") != head:
            continue
        j = i + 1
        while j < len(lines) and (not lines[j].strip() or lines[j].startswith("    ")):
            j += 1
        return "".join(lines[:i] + lines[j:]), True
    return text, False


def patch_policy(path, check):
    """Add `request_tokens: 70000` under each size-sensitive tier, by hand-edit rules.

    Textual, not a YAML round-trip: providers.yaml is the hand-edited file and carries the reasoning
    for half its numbers in comments a dump would throw away.
    """
    src = read(path)
    lines = src.splitlines(True)
    # find the `tiers:` block and the line each tier's body starts on
    try:
        start = next(i for i, l in enumerate(lines) if l.rstrip("\r\n") == "tiers:")
    except StopIteration:
        print("[!!] no `tiers:` block in %s" % path)
        return False
    out, current, added, present = [], None, [], []
    i = start + 1
    out = lines[:start + 1]
    while i < len(lines):
        line = lines[i]
        if line.strip() and not line.startswith(" "):
            break                                   # end of the tiers block
        m = re.match(r"^  ([A-Za-z0-9_.-]+):\s*$", line)
        if m:
            current = m.group(1)
            out.append(line)
            if current in SIZE_SENSITIVE:
                body = []
                j = i + 1
                while j < len(lines) and (not lines[j].strip() or lines[j].startswith("    ")):
                    body.append(lines[j])
                    j += 1
                if any(re.match(r"^    request_tokens:", b) for b in body):
                    present.append(current)
                else:
                    out.append(
                        "    # rig-model-68 >>\n"
                        "    # What one request on this lane really carries, so `eligible()` and\n"
                        "    # `over_request_cap()` judge a candidate against this lane and not against the\n"
                        "    # global `min_context: 25000`. 70000 is the agent profile's condenser\n"
                        "    # `max_tokens` - the ceiling rooms are held at - and sits between the p75 and\n"
                        "    # p90 of this lane's measured traffic (rig-canvas-40, 15 415 work calls).\n"
                        "    # A 32000-context model clears 25000 and cannot serve this lane: that is how\n"
                        "    # codestral-latest failed a 34411-token request on 2026-09-13 (rig-model-67).\n"
                        "    request_tokens: %d\n"
                        "    # << rig-model-68\n" % REQUEST_TOKENS)
                    added.append(current)
                out.extend(body)
                i = j
                continue
        else:
            out.append(line)
        i += 1
    out.extend(lines[i:])
    text, dropped = drop_stale_deny("".join(out))
    print("   deny %s: %s" % (STALE_DENY, "dropped (rig-model-67)" if dropped else "already absent"))
    for name in present:
        print("   %s: request_tokens already set" % name)
    for name in added:
        print("   %s: request_tokens: %d" % (name, REQUEST_TOKENS))
    missing = [t for t in SIZE_SENSITIVE if t not in added and t not in present]
    if missing:
        print("[!!] tiers not found in %s: %s" % (path, ", ".join(missing)))
        return False
    if text == src:
        print("[ok] %s already patched" % path)
        return True
    if check:
        print("[--check] %s would be rewritten (%d -> %d bytes)" % (path, len(src), len(text)))
        with io.open(path + ".rig-model-68.preview", "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        print("        preview written to %s.rig-model-68.preview" % path)
        return True
    try:
        import yaml
        yaml.safe_load(text)                        # never install a policy that does not load
    except ImportError:
        pass
    install(path, text, compile_python=False)
    print("[ok] %s patched, backup at %s.bak-%s" % (path, path, SLUG))
    return True


def prove(plan_path, policy_path, wanted):
    """Ask the LIVE `eligible()` the acceptance question, lane by lane, and show its arithmetic.

    The plan's own stdout cannot answer this: the context gate returns False without a
    `denied_reason`, and the "skipped" list at line ~2676 only prints models `denied()` by a policy
    rule. So the proof calls the installed function directly, against the installed policy and the
    installed catalogue - the same three files the `--apply --write` run used.
    """
    import importlib.util
    import yaml

    spec = importlib.util.spec_from_loader(
        "model_plan", importlib.machinery.SourceFileLoader("model_plan", plan_path))
    mp = importlib.util.module_from_spec(spec)
    sys.modules["model_plan"] = mp
    spec.loader.exec_module(mp)

    pol = yaml.safe_load(io.open(policy_path, encoding="utf-8").read())
    mp.POLICY_CACHE.update(pol)
    cat = json.load(io.open(mp.CATALOG, encoding="utf-8"))
    free_providers = set(pol.get("free_providers") or [])
    items = {}
    for prov, lst in (cat.get("models") or {}).items():
        for m in lst:
            m.setdefault("provider", prov)
            if prov in free_providers:
                m["free"] = True
            items[(prov, m["id"])] = m

    tiers = pol.get("tiers") or {}
    floor_global = int(pol.get("min_context") or 0)
    print("global min_context: %d" % floor_global)
    for want in wanted:
        found = [v for k, v in items.items() if k[1] == want]
        if not found:
            print("[!!] %s is not in %s" % (want, mp.CATALOG))
            continue
        for item in found:
            ctx = item.get("context") or 0
            print("\n%s (%s)  context %d  %s the global floor of %d"
                  % (item["id"], item["provider"], ctx,
                     "clears" if ctx >= floor_global else "is under", floor_global))
            for name in sorted(tiers):
                tier = tiers[name] or {}
                probe = dict(item)
                need = mp.request_tokens_for(tier, pol)
                ok = mp.eligible(probe, tier, pol, name)
                gate = ""
                if not ok and ctx and ctx < need:
                    gate = "context %d < this lane's %d" % (ctx, need)
                elif not ok:
                    gate = probe.get("denied_reason") or "another gate"
                print("   %-10s floor %6d  eligible=%-5s %s" % (name, need, ok, gate))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", default=PLAN)
    ap.add_argument("--policy", default=POLICY)
    ap.add_argument("--check", action="store_true", help="say what would change, write nothing")
    ap.add_argument("--prove", nargs="*", metavar="MODEL",
                    help="run the acceptance question against the installed files")
    args = ap.parse_args()
    if args.prove is not None:
        prove(args.plan, args.policy, args.prove or [STALE_DENY])
        return 0
    ok = True
    print("model-plan: %s" % args.plan)
    ok = patch_plan(args.plan, args.check) and ok
    print("policy:     %s" % args.policy)
    ok = patch_policy(args.policy, args.check) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
