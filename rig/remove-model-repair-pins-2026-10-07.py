#!/usr/bin/env python3
"""One-shot: take the pins `model-repair` wrote out of the live policy (LXC 104, /etc/litellm/providers.yaml).

Measured 2026-10-07: `model-repair` wrote `pin_head` entries (a lane -> a substitute with a 6-7k request cap on a lane that sends 70k) and a
`# Pin written by model-repair on <date>: ...` comment block above each; the planner now refuses such pins and the blocks pile up. `model-repair`
no longer writes a pin (it records what it measured and asks the planner), so what it wrote earlier is removed here:

  * every `pin_head` entry whose comment block says `Pin written by model-repair`, entry and block together;
  * every such comment block that has no entry under it (left behind when a pin was lifted by hand).

A pin without that comment (the owner's) and every other comment are kept. If `pin_head` is left empty it is written as `pin_head: {}`.
The result is parsed, compared with the old policy (only the removed pins differ) and written through `gateway_store.write_policy`, which keeps a
backup beside the file and refuses a write that would erase more comments than are dropped here. A second copy is kept as
`providers.yaml.bak-model-repair-pins-<date>`.

Usage:  python3 this.py [--policy PATH]            dry run: says what would go, writes nothing
        python3 this.py [--policy PATH] --apply    writes. Idempotent: a policy with none of them is left as it is.
"""
import argparse
import datetime
import os
import re
import shutil
import sys

POLICY = "/etc/litellm/providers.yaml"
MARK = "Pin written by model-repair"
END_OF_BLOCK = "being forgotten"       # the last words of the comment `model-repair` wrote above a pin
BLOCK_MAX = 6                           # lines; the comment was four
ENTRY = re.compile(r"^(\s+)([^\s#:][^:]*):")


def _is_comment(line):
    return line.lstrip().startswith("#")


def remove_pins(text):
    """(new text, [tier names removed], comment lines dropped). Pure: no file is touched."""
    lines = text.splitlines(True)
    out, removed, dropped = [], [], 0
    in_pins = False
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.strip() and not line[0].isspace() and not _is_comment(line):
            in_pins = line.startswith("pin_head:")
        if not _is_comment(line):
            out.append(line)
            index += 1
            continue
        end = index
        while end < len(lines) and _is_comment(lines[end]):
            end += 1
        run = lines[index:end]
        if not any(MARK in item for item in run):
            out.extend(run)
            index = end
            continue
        # The block is the MARK line and the comment lines after it up to the one that ends the template (the
        # sentence about being forgotten), never past the run: an owner's comment written directly under a block
        # is not ours (measured: one sat under the oldest block, 13 lines).
        tail_ends_run = False
        position = 0
        while position < len(run):
            if MARK not in run[position]:
                out.append(run[position])
                position += 1
                continue
            stop = position + 1
            while stop < len(run) and stop - position < BLOCK_MAX and END_OF_BLOCK not in run[stop - 1]:
                stop += 1
            dropped += stop - position
            if out and not out[-1].strip():      # the blank line that set the block apart goes with it
                out.pop()
            position = stop
            tail_ends_run = position == len(run)
        index = end
        entry = ENTRY.match(lines[index]) if tail_ends_run and in_pins and index < len(lines) else None
        if entry:
            indent = len(entry.group(1))
            removed.append(entry.group(2).strip())
            index += 1
            while index < len(lines) and lines[index].strip() and not _is_comment(lines[index]) \
                    and len(lines[index]) - len(lines[index].lstrip()) > indent:
                index += 1
    new = "".join(out)
    # An emptied section must stay valid YAML: `pin_head:` with nothing under it parses to None.
    new = re.sub(r"^pin_head:[ \t]*\n(?=(?:[ \t]*(?:#.*)?\n)*(?:\S|\Z))", "pin_head: {}\n", new, count=1, flags=re.M)
    return new, removed, dropped


def check(old_text, new_text, removed):
    """A sentence saying what is wrong with the result, or '' when only the named pins differ."""
    import yaml
    try:
        old, new = yaml.safe_load(old_text) or {}, yaml.safe_load(new_text) or {}
    except Exception as error:                                    # noqa: BLE001
        return "the result does not parse: %s" % str(error)[:80]
    if not isinstance(new, dict):
        return "the result is not a mapping"
    old_pins, new_pins = dict(old.get("pin_head") or {}), dict(new.get("pin_head") or {})
    expect = {k: v for k, v in old_pins.items() if k not in removed}
    if new_pins != expect:
        return "pin_head differs from the old one by more than the removed pins"
    old.pop("pin_head", None)
    new.pop("pin_head", None)
    if old != new:
        return "something outside pin_head changed"
    if any(MARK in line for line in new_text.splitlines()):
        return "a model-repair comment is still there"
    return ""


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--policy", default=POLICY)
    parser.add_argument("--apply", action="store_true", help="write (default: a dry run that says what would go)")
    args = parser.parse_args()

    with open(args.policy, encoding="utf-8") as handle:
        old_text = handle.read()
    new_text, removed, dropped = remove_pins(old_text)
    if not removed and not dropped:
        print("nothing to remove: no model-repair pin or comment block in %s" % args.policy)
        return 0
    print("%s: %d pin entr%s (%s) and %d comment line(s) in %s"
          % ("removing" if args.apply else "would remove", len(removed), "y" if len(removed) == 1 else "ies",
             ", ".join(removed) or "none", dropped, args.policy))
    problem = check(old_text, new_text, removed)
    if problem:
        print("[!!] %s - nothing written" % problem)
        return 1
    if not args.apply:
        print("dry run: nothing written (--apply writes)")
        return 0

    here = os.path.dirname(os.path.abspath(__file__))
    for base in (here, os.path.join(here, "..", "devtools-stacks", "litellm"), "/usr/local/lib/free-llm", "/etc/litellm"):
        if os.path.isfile(os.path.join(base, "gateway_store.py")):
            sys.path.insert(0, base)
            break
    import gateway_store
    shutil.copy2(args.policy, "%s.bak-model-repair-pins-%s" % (args.policy, datetime.date.today().isoformat()))
    refusal = gateway_store.write_policy(new_text, "remove-model-repair-pins", path=args.policy,
                                         keep_comments=True, drop_comments=dropped)
    if refusal:
        print("[!!] %s" % refusal)
        return 1
    print("written. The planner reads the policy on its next run.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
