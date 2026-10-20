#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Remove the four orphaned deployments of a denied model from the live config.

`plan-fb-nim`, `reasoning-fb-nim`, `review-fb-nim` and `code-fb-nim` all carry
`nvidia_nim/minimaxai/minimax-m3`, which `providers.yaml` denies for the `nim` provider
(*"on NIM 24-54 s per step or a timeout; the OpenRouter copy answers in 1-3 s"*). Measured on the live
gateway 2026-09-10 12:31 (`rig/.four-orphans-answer-410-probe.py`), one request per name:

    plan-fb-nim        HTTP 410    1.2s  Nvidia_nimException - 410 Gone - The model 'minimaxai/mi...
    reasoning-fb-nim   HTTP 410    0.1s  Nvidia_nimException - 410 Gone - The model 'minimaxai/mi...
    review-fb-nim      HTTP 410    0.1s  Nvidia_nimException - 410 Gone - The model 'minimaxai/mi...
    code-fb-nim        HTTP 410    0.1s  Nvidia_nimException - 410 Gone - The model 'minimaxai/mi...

Each is the only deployment of its own group, no `fallbacks`, `content_policy_fallbacks` or
`context_window_fallbacks` row names any of them, and `model_group_alias` maps nothing onto them - so only
a direct call by name reaches one, and `model-prune` does exactly that every day at 10:20:

    2026-09-10T10:24:56 plan-fb-nim did not answer, but this is not "gone" (HTTP 429 ... No deployments
                        available for selected mo) - not counted

`rpm: 1` plus `enable_pre_call_checks` means the router refuses before the provider is asked, so the
failure reaches `model-prune` as a 429, never as the 410 it needs on three separate days; and its own rule
"the last remaining deployment of an alias is never removed" would refuse anyway. That is why they have sat
there.

**This pass removes exactly those four and nothing else.** The fifth denied deployment - the `minimax`
group's own `nvidia_nim/minimaxai/minimax-m3` - is deliberately left alone: it is the only deployment its
group has, `fallbacks` names `minimax` from `critic`, and removing it turns a 68.8 s answer into
`Invalid model`. That is the owner's decision, not this pass's.

Text edits by line index, because the four blocks are contiguous and every other byte of the file should
stay as the guards wrote it. Idempotent. `yaml.safe_load` before installing, `os.replace` after `fsync`,
`.bak-four-orphans-answer-410` beside the file, and the restart goes through
`/usr/local/bin/litellm-reload --now`, the only door.
"""
import io
import os
import subprocess
import sys

import yaml

LIVE = "/etc/litellm/config.yaml"
# A dry run against a copy, with the reload stubbed - the same order `rig-model-14` used before it unrouted
# anything: `FOUR_ORPHANS_CONFIG=/tmp/dry.yaml python3 .four-orphans-answer-410.py`.
CONFIG = os.environ.get("FOUR_ORPHANS_CONFIG") or LIVE
DRY = CONFIG != LIVE
BACKUP = CONFIG + ".bak-four-orphans-answer-410"
TARGETS = ["reasoning-fb-nim", "review-fb-nim", "code-fb-nim", "plan-fb-nim"]
MODEL = "nvidia_nim/minimaxai/minimax-m3"
KINDS = ("fallbacks", "content_policy_fallbacks", "context_window_fallbacks")

text = io.open(CONFIG, encoding="utf-8").read()
before = yaml.safe_load(text) or {}
entries = before.get("model_list") or []
router = before.get("router_settings") or {}
alias = router.get("model_group_alias") or {}
names_before = [str(item.get("model_name")) for item in entries]

present = [name for name in TARGETS if name in names_before]
if not present:
    print("already removed: none of %s is in %s - nothing to do" % (", ".join(TARGETS), CONFIG))
    sys.exit(0)
assert present == TARGETS, "expected all four or none, found %r" % present

# Nobody may be routed to them. If that has changed since the measurement, refuse: removing a name a chain
# still resolves is exactly the defect `rig-model-14` found in naive removal.
for name in TARGETS:
    same = [item for item in entries if str(item.get("model_name")) == name]
    assert len(same) == 1, "%s has %d deployments, not 1" % (name, len(same))
    got = str((same[0].get("litellm_params") or {}).get("model"))
    assert got == MODEL, "%s carries %s, not %s" % (name, got, MODEL)
for kind in KINDS:
    for row in router.get(kind) or []:
        for head, chain in (row or {}).items():
            assert head not in TARGETS, "%s: %s is a chain head" % (kind, head)
            named = [n for n in (chain or []) if n in TARGETS]
            assert not named, "%s: %s -> %s names %s" % (kind, head, chain, named)
for key, target in alias.items():
    assert key not in TARGETS and str(target) not in TARGETS, \
        "model_group_alias %s -> %s names one of them" % (key, target)

# The blocks, by line index. Each runs from its `- model_name:` line to the line before the next entry.
lines = text.splitlines(True)
starts = {}
for index, line in enumerate(lines):
    for name in TARGETS:
        if line == "- model_name: %s\n" % name:
            assert name not in starts, "%s appears twice as a block head" % name
            starts[name] = index
assert sorted(starts) == sorted(TARGETS), "block heads found: %r" % sorted(starts)

blocks = []
for name in TARGETS:
    start = starts[name]
    end = start + 1
    while end < len(lines) and not lines[end].startswith("- "):
        end += 1
    body = "".join(lines[start:end])
    assert MODEL in body, "the block for %s does not carry %s:\n%s" % (name, MODEL, body)
    assert "api_key: os.environ/NVIDIA_NIM_API_KEY" in body, "unexpected block for %s:\n%s" % (name, body)
    blocks.append((start, end, name, end - start))

print("removing %d block(s) from %s:" % (len(blocks), CONFIG))
for start, end, name, size in blocks:
    print("   lines %d-%d (%d)  %s" % (start + 1, end, size, name))

for start, end, _name, _size in sorted(blocks, reverse=True):
    del lines[start:end]
new = "".join(lines)

after = yaml.safe_load(new) or {}             # refuse to install something the proxy cannot parse
kept = after.get("model_list") or []
assert len(kept) == len(entries) - 4, "model_list %d -> %d, expected -4" % (len(entries), len(kept))
assert [str(i.get("model_name")) for i in kept] == [n for n in names_before if n not in TARGETS], \
    "the remaining deployments are not the same list minus the four"
assert kept == [i for i in entries if str(i.get("model_name")) not in TARGETS], \
    "a deployment other than the four changed"
assert after.get("router_settings") == router, "router_settings changed and must not have"
for key in set(before) | set(after):
    if key != "model_list":
        assert before.get(key) == after.get(key), "top-level %r changed" % key

# And the rig-model-14 question, asked the alias-aware way: an alias onto a live group still resolves.
resolvable = {str(i.get("model_name")) for i in kept} | set(alias)
dangling = [(kind, head, n)
            for kind in KINDS
            for row in (after.get("router_settings") or {}).get(kind) or []
            for head, chain in (row or {}).items()
            for n in (chain or []) if n not in resolvable]
assert not dangling, "chain links resolving to nothing after removal: %r" % dangling
print("chain links resolving to nothing after removal: 0")

if not os.path.exists(BACKUP):
    with io.open(BACKUP, "w", encoding="utf-8") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    print("backup: %s" % BACKUP)

tmp = CONFIG + ".tmp-four-orphans"
with io.open(tmp, "w", encoding="utf-8") as fh:
    fh.write(new)
    fh.flush()
    os.fsync(fh.fileno())
os.chmod(tmp, os.stat(CONFIG).st_mode & 0o7777)
os.replace(tmp, CONFIG)
print("deployments %d -> %d | fallbacks %d | content_policy %d | context_window %d | aliases %d"
      % (len(entries), len(kept), len(router.get("fallbacks") or []),
         len(router.get("content_policy_fallbacks") or []),
         len(router.get("context_window_fallbacks") or []), len(alias)))

if DRY:
    print("dry run against %s: the reload is stubbed, the live config was not touched" % CONFIG)
    sys.exit(0)

done = subprocess.run(["/usr/local/bin/litellm-reload", "--now",
                       "--why", "four orphaned deployments of a denied model removed (410 Gone)"],
                      capture_output=True, text=True)
print("litellm-reload exit %d" % done.returncode)
for line in ((done.stdout or "") + (done.stderr or "")).splitlines():
    print("   " + line)
sys.exit(done.returncode)
