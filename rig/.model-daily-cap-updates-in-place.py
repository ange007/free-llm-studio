#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""`model-daily-cap`'s `add_block()` always appends a fresh deny entry right after `deny:\\n` and never
checks whether the model already has one. `deny:` is a YAML mapping, so a second `<model>:` key is not a
second rule - `yaml.safe_load` keeps only the last and the rest are dead weight, invisible until someone
reads the raw file. Measured live (rig-repo-31, and again here): `gemini-3.5-flash` reached six copies in
one day, from two different call sites (the counts-based path and `probe_primaries`) each finding the
model not yet blocked and adding another. Collapsing the data once (`.deny-keeps-one-copy.py`) does not
stop the next run from doing it again - only the writer can.

The fix reuses `drop_block()`, already relied on elsewhere in this same file for date-rollover restores: it
finds every existing `  <model>:` block that carries `# auto: daily limit` and removes it. Calling it from
`add_block()` before inserting the fresh entry makes a repeated call idempotent - update in place - instead
of additive, and self-heals any copies that already accumulated even if the cleanup script above is never
run.

Verified by direct import: `add_block()` is called twice in a row against the same model in a scratch copy
of the module, and the result must hold exactly one entry both times, with the newer reason surviving. Not
tested with `--dry-run` because `add_block()` is only ever reached on the non-dry-run branch. `.bak-<slug>`
kept beside the file, `bash`-free (this file is Python, so `ast.parse`, not `bash -n`), `os.replace` after
`fsync`.
"""
import ast
import importlib.util
import io
import os
import sys

TOOL = "/usr/local/bin/model-daily-cap"
BACKUP = TOOL + ".bak-model-daily-cap-updates-in-place"

OLD = '''def add_block(policy_text, model, used, cap, today):
    model = catalogue_id_for(model)
    entry = (
        "  %s:\\n"
        "    %s\\n"
        "    # Spent %d of %d in a day \u2014 after that the provider returns 429, and every step pays with an\\n"
        "    # error before the chain moves on. It clears itself the next day.\\n"
        # A quoted scalar, not a comment: `reason: # auto: \u2026` parses to null, and every reader then
        # printed "forbidden by the policy" instead of the evidence.
        "    reason: \\"daily limit (%s), spent %d of %d\\"\\n"
        "    tiers: [code, review, reasoning, plan, fast, bulk, plan-paid]\\n"
        % (model, MARK, used, cap, today, used, cap))
    return policy_text.replace("deny:\\n", "deny:\\n" + entry, 1)
'''

NEW = '''def add_block(policy_text, model, used, cap, today):
    model = catalogue_id_for(model)
    entry = (
        "  %s:\\n"
        "    %s\\n"
        "    # Spent %d of %d in a day \u2014 after that the provider returns 429, and every step pays with an\\n"
        "    # error before the chain moves on. It clears itself the next day.\\n"
        # A quoted scalar, not a comment: `reason: # auto: \u2026` parses to null, and every reader then
        # printed "forbidden by the policy" instead of the evidence.
        "    reason: \\"daily limit (%s), spent %d of %d\\"\\n"
        "    tiers: [code, review, reasoning, plan, fast, bulk, plan-paid]\\n"
        % (model, MARK, used, cap, today, used, cap))
    # Update in place, not append beside: a second `<model>:` key under `deny:` does not add a second
    # rule, it silently shadows the first - measured, this is how `gemini-3.5-flash` reached six copies
    # in one day (rig-repo-31). `drop_block` already finds and removes every existing auto-daily-limit
    # copy of this exact model; doing that first makes a repeated call idempotent instead of additive,
    # and self-heals any copies that accumulated before this fix existed.
    policy_text, _ = drop_block(policy_text, model)
    return policy_text.replace("deny:\\n", "deny:\\n" + entry, 1)
'''


def self_test():
    """Import the *patched* source as a scratch module and prove add_block() is now idempotent."""
    patched_source = io.open(TOOL, encoding="utf-8").read().replace(OLD, NEW, 1)
    spec = importlib.util.spec_from_loader("mdc_scratch", loader=None)
    mod = importlib.util.module_from_spec(spec)
    sys.argv = ["model-daily-cap"]
    exec(compile(patched_source, TOOL, "exec"), mod.__dict__)

    base = "enabled: true\ntiers: {}\ndeny:\n  other-model:\n    reason: unrelated\n    tiers: [code]\n"
    once = mod.add_block(base, "gemini-3.5-flash", 22, 20, "2026-09-12")
    assert once.count("  gemini-3.5-flash:") == 1, "first call should add exactly one entry"

    twice = mod.add_block(once, "gemini-3.5-flash", 20, 20, "2026-09-12")
    assert twice.count("  gemini-3.5-flash:") == 1, \
        "second call must update in place, not append a second copy"
    assert "spent 20 of 20" in twice and "spent 22 of 20" not in twice, \
        "the newer reason must replace the older one, not sit beside it"
    assert twice.count("  other-model:") == 1, "an unrelated entry must be left alone"


def main():
    text = io.open(TOOL, encoding="utf-8").read()
    if NEW in text:
        print("already installed: %s already updates in place" % TOOL)
        return
    if OLD not in text:
        sys.exit("refusing: add_block() is not the body this patch was measured against")

    self_test()
    print("self-test passed: add_block() is idempotent against a scratch copy")

    new_text = text.replace(OLD, NEW, 1)
    ast.parse(new_text, filename=TOOL)

    io.open(BACKUP, "w", encoding="utf-8", newline="\n").write(text)

    tmp = TOOL + ".tmp-updates-in-place"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(new_text)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, 0o755)
    os.replace(tmp, TOOL)
    print("patched add_block() in %s to update an existing deny entry instead of appending beside it" % TOOL)
    print("kept the previous file as %s" % BACKUP)


if __name__ == "__main__":
    main()
