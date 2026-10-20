#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""providers.yaml's `deny:` block holds `gemini-3.5-flash` as a duplicate YAML key - six copies by the
time this ran (rig-repo-31 measured four, hours earlier; `model-daily-cap` kept appending). A duplicate
mapping key is not six rules, it is one: `yaml.safe_load` silently keeps only the last and drops the rest,
which is why nothing routing on this policy ever behaved differently from what one copy would give it.

Verified before writing anything: every copy scopes the identical `tiers` list
(`[code, review, reasoning, plan, fast, bulk, plan-paid]`), so which one YAML happens to honour has never
mattered - only the file's honesty about what is actually parked has. This script collapses every copy
down to the one `yaml.safe_load` already treats as live (textually the *last* block found - lifted from the
file's own bytes, never retyped, so no character can drift in transcription) and refuses to write unless
`yaml.safe_load` proves the parsed `deny` mapping is unchanged by the collapse.

The root cause - `model-daily-cap`'s `add_block()` always appending after `deny:\n` with no check for an
existing entry - is fixed separately by `.model-daily-cap-updates-in-place.py`. This script only cleans up
what had already accumulated before that fix existed.

Block-finding reuses the exact rule `model-daily-cap` already relies on for its own date-rollover restores:
a line matching `  <model>:` followed within a few lines by `# auto: daily limit`. Idempotent - a second run
finds at most one copy and does nothing. `.bak-<slug>` kept beside the file, `os.replace` after `fsync`.
"""
import io
import os
import sys

import yaml

POLICY = "/etc/litellm/providers.yaml"
BACKUP = POLICY + ".bak-deny-keeps-one-copy"
MARK = "# auto: daily limit"
MODEL = "gemini-3.5-flash"


def blocks_of(model, text):
    """Every `  <model>:` block carrying MARK, as (start, end) line-index spans."""
    lines = text.splitlines(True)
    spans = []
    index = 0
    while index < len(lines):
        if lines[index].rstrip("\n") == "  %s:" % model and MARK in "".join(lines[index:index + 6]):
            start = index
            index += 1
            while index < len(lines) and (lines[index].startswith("    ") or lines[index].startswith("  #")):
                index += 1
            spans.append((start, index))
            continue
        index += 1
    return lines, spans


def main():
    text = io.open(POLICY, encoding="utf-8").read()
    try:
        before = yaml.safe_load(text) or {}
    except Exception as exc:                                      # noqa: BLE001
        sys.exit("refusing: the live policy does not even parse today - %s" % exc)

    lines, spans = blocks_of(MODEL, text)
    if len(spans) <= 1:
        print("nothing to do: %d auto-daily-limit block(s) for %s" % (len(spans), MODEL))
        return

    last_start, last_end = spans[-1]
    kept = "".join(lines[last_start:last_end])

    drop_ranges = set()
    for s, e in spans:
        drop_ranges.update(range(s, e))
    out, inserted = [], False
    for i, line in enumerate(lines):
        if i in drop_ranges:
            if not inserted and i == spans[0][0]:
                out.append(kept)
                inserted = True
            continue
        out.append(line)
    new_text = "".join(out)

    try:
        after = yaml.safe_load(new_text) or {}
    except Exception as exc:                                      # noqa: BLE001
        sys.exit("refusing to install: the collapsed text does not parse - %s" % exc)
    if before.get("deny") != after.get("deny"):
        sys.exit("refusing: the parsed `deny` mapping changed - collapsing must never change live behaviour")

    io.open(BACKUP, "w", encoding="utf-8", newline="\n").write(text)

    tmp = POLICY + ".tmp-deny-keeps-one-copy"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(new_text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, POLICY)
    print("collapsed %d copies of %s's auto-daily-limit deny entry into 1" % (len(spans), MODEL))
    print("verified: parsed `deny` mapping is byte-identical before and after")
    print("kept the previous file as %s" % BACKUP)


if __name__ == "__main__":
    main()
