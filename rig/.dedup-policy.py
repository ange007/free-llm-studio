# -*- coding: utf-8 -*-
"""providers.yaml carries the whole document twice. Work out which copy the gateway has been obeying, and
keep exactly one.

How it got that way: the file was written twice in one pass during yesterday's translation, so the mirror got
a doubled copy too (818 lines there, 800 here). YAML does not complain about a repeated key - the last
occurrence wins - so nothing broke loudly, which is exactly why it survived a day. What it does mean is that
every hand edit and every tool edit has been landing in whichever copy the tool's parser reached first, while
the routing obeyed the other one.

This only inspects and de-duplicates. It restarts nothing: the proxy reads `config.yaml`, and `providers.yaml`
is policy for the tools around it.
"""
import io
import subprocess
import sys

PATH = "/etc/litellm/providers.yaml"
HEADER = "# Which services may be used at all."

lines = io.open(PATH, encoding="utf-8").read().splitlines(True)
starts = [i for i, line in enumerate(lines) if line.startswith(HEADER)]
print("document headers at lines: %s (of %d lines)" % ([i + 1 for i in starts], len(lines)))
if len(starts) != 2:
    raise SystemExit("  [!!] expected exactly two copies - stopping rather than guessing")

first, second = lines[:starts[1]], lines[starts[1]:]


def facts(name, block):
    text = "".join(block)
    print("\n%s: %d lines" % (name, len(block)))
    for key in ("opencode-go:", "  reasoning:", "pin_head:"):
        hits = [l.rstrip() for l in block if l.startswith(key) or l.lstrip().startswith(key.strip())]
        print("  %-14s %s" % (key, (hits[:2] or ["-"])))
    print("  deny entries:  %d" % sum(1 for l in block if l.startswith("  ") and l.rstrip().endswith(":")
                                      and not l.startswith("    ")))
    print("  2026-09-07 in: %s" % ("yes" if "2026-09-07" in text else "no"))
    print("  2026-09-06 in: %s" % ("yes" if "2026-09-06" in text else "no"))


facts("copy A (first, overridden by the second)", first)
facts("copy B (last - what the parser obeys)", second)

if "--write" not in sys.argv:
    print("\ninspection only; pass --write to keep copy B alone")
    raise SystemExit(0)

io.open(PATH + ".bak-doubled", "w", encoding="utf-8").write("".join(lines))
io.open(PATH, "w", encoding="utf-8", newline="\n").write("".join(second))
print("\nkept copy B; the doubled original is in providers.yaml.bak-doubled")

check = subprocess.run(
    [sys.executable, "-c",
     "import yaml,io,collections,sys\n"
     "text=io.open('%s',encoding='utf-8').read()\n"
     "data=yaml.safe_load(text)\n"
     "top=[l.split(':')[0] for l in text.splitlines() if l and l[0].isalpha() and ':' in l]\n"
     "dupes={k:c for k,c in collections.Counter(top).items() if c>1}\n"
     "print('top-level keys: %%d, repeated: %%s' %% (len(top), dupes or 'none'))\n"
     "print('tiers: %%s' %% sorted((data.get('tiers') or {}).keys()))\n"
     "print('paid.opencode-go: %%s' %% (data.get('paid') or {}).get('opencode-go'))\n"
     "print('pin_head: %%s' %% (data.get('pin_head') or {}))\n"
     "print('deny: %%d models' %% len(data.get('deny') or {}))\n" % PATH],
    capture_output=True, text=True)
print((check.stdout + check.stderr).strip())
