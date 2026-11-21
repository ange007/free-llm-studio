# -*- coding: utf-8 -*-
"""Most of our denies were measured on **one** provider and are blocking the model on all of them.

The planner has supported a per-provider deny for a while, with the reason written next to the code: glm-5.2
answers in 25-130 s through NIM and in about 6 s through the subscription, so banning it everywhere threw
away the good route. But almost none of the entries use it - including several whose own reason names the
provider out loud:

    kimi-k3                 "16 requests/day on the subscription"     -> that is opencode-go, not NIM
    qwen3.8-max             "27 requests/day on the subscription"     -> opencode-go
    grok-4.5                "20 requests/day on the subscription"     -> opencode-go
    minimaxai/minimax-m3    "on NIM 24-54 s per step or a timeout;
                             the OpenRouter copy answers in 1.1 s"   -> nim only, and we needed that copy
    kimi-k2.6               "NIM returns 404 for this model"          -> nim
    deepseek-v4-flash-0731  "NIM route is dead"                       -> nim
    gemini-3.1-pro-preview  "our key has no quota for it"             -> google
    llama-3.3-70b           "Groq retires it"                          -> groq
    google/gemma-4-31b-it   measured through NIM at 32k               -> nim

So each of those gets `providers:` naming where it was actually measured. Nothing is un-banned that was
measured badly; what changes is that a model stays available through the doors we never tested.

The mapping is written out by hand rather than parsed from the reasons: a regex over prose would eventually
scope the wrong entry, and this is the file that decides where money and work go.
"""
import io
import re

POLICY = "/etc/litellm/providers.yaml"

# deny key -> the providers the measurement was actually about
SCOPE = {
    "kimi-k3": ["opencode-go"],
    "qwen3.8-max": ["opencode-go"],
    "grok-4.5": ["opencode-go"],
    "minimaxai/minimax-m3": ["nim"],
    "kimi-k2.6": ["nim"],
    "deepseek-v4-flash-0731": ["nim"],
    "deepseek-v4-pro": ["nim"],
    "gemini-3.1-pro-preview": ["google"],
    "llama-3.3-70b": ["groq"],
    "google/gemma-4-31b-it": ["nim"],
    "glm-5.2": ["nim"],
    "qwen2.5-coder": ["nim"],
}

text = io.open(POLICY, encoding="utf-8").read()
lines = text.splitlines(True)

out = []
inside_deny = False
current = None
scoped, already, untouched = [], [], []

for line in lines:
    bare = line.rstrip("\n")
    # top-level key
    if bare and not bare.startswith((" ", "#")) and bare.endswith(":"):
        inside_deny = bare == "deny:"
        current = None
        out.append(line)
        continue

    if inside_deny:
        entry = re.match(r"^  (\S[^:]*):\s*$", bare)
        if entry:
            current = entry.group(1)
            out.append(line)
            continue
        # the end of an entry: a new two-space key or a dedent
        if current and re.match(r"^    providers:", bare):
            already.append(current)
        if current and re.match(r"^    tiers:", bare):
            want = SCOPE.get(current)
            if want and current not in already:
                out.append("    # Measured on %s and nowhere else: the same model through another provider\n"
                           % ", ".join(want))
                out.append("    # is a different route with different numbers, and banning it there threw\n")
                out.append("    # away capacity we never tested.\n")
                out.append("    providers: [%s]\n" % ", ".join(want))
                scoped.append(current)
    out.append(line)

# entries that have no `tiers:` line get the scope right after their reason
text = "".join(out)
for key, want in SCOPE.items():
    if key in scoped or key in already:
        continue
    pattern = re.search(r"(\n  %s:\n(?:    [^\n]*\n)+)" % re.escape(key), text)
    if not pattern:
        untouched.append(key + " (not in the deny list)")
        continue
    block = pattern.group(1)
    if "providers:" in block:
        already.append(key)
        continue
    addition = ("    # Measured on %s only; other providers serving the same id are a different route.\n"
                "    providers: [%s]\n" % (", ".join(want), ", ".join(want)))
    text = text.replace(block, block.rstrip("\n") + "\n" + addition, 1)
    scoped.append(key)

io.open(POLICY + ".bak-scope", "w", encoding="utf-8").write(io.open(POLICY, encoding="utf-8").read())
io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text)

import yaml                                                        # noqa: E402 - after the edit on purpose
data = yaml.safe_load(io.open(POLICY, encoding="utf-8").read())
deny = data.get("deny") or {}
print("  scoped to a provider: %s" % (", ".join(sorted(set(scoped))) or "none"))
print("  already scoped: %s" % (", ".join(sorted(set(already))) or "none"))
if untouched:
    print("  not found: %s" % ", ".join(untouched))
print("  the policy parses: %d deny entries, %d of them provider-scoped"
      % (len(deny), len([1 for rule in deny.values() if isinstance(rule, dict) and rule.get("providers")])))
