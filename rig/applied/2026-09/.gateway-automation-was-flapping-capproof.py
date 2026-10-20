#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Prove the `NameError` at model-daily-cap:644 is gone, at that exact site, in that exact file.

The crashing branch needs two things at once: a run that actually removed a model (`changed` non-empty) and
a `policy-drift` that exits non-zero. `policy-drift` exits 0 on this gateway right now, so the branch cannot
be reached by simply running the tool - and forcing it by capping a live model would take real deployments
out of the chains to make a point.

So the branch is executed instead: the real source lines are lifted out of the installed file and run inside
that file's own module namespace, which is the same scope line 644 resolves `say` from. Against the backup
this reproduces the journal verbatim; against the installed file it prints. Nothing is stubbed - the
`policy-drift` subprocess is the real one.
"""
import importlib.machinery
import importlib.util
import io
import re
import subprocess
import sys
import textwrap
import traceback

NEW = "/usr/local/bin/model-daily-cap"
OLD = "/usr/local/bin/model-daily-cap.bak-gateway-automation-was-flapping"


def block_from(path):
    """The real `if drift.returncode:` body, lifted from the file and dedented so it can be exec'd."""
    lines = io.open(path, encoding="utf-8").read().splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == 'say("")')
    end = next(i for i in range(start, len(lines))
               if "the policy and the applied config disagree" in lines[i])
    got = "\n".join(lines[start:end + 1])
    print("    lines %d-%d of %s:" % (start + 1, end + 1, path))
    for line in got.splitlines():
        print("      | " + line)
    return textwrap.dedent(got)


def run_against(path):
    # Neither file ends in `.py`, so the default loader lookup returns no spec at all; name the loader.
    spec = importlib.util.spec_from_file_location(
        "dailycap_under_test", path,
        loader=importlib.machinery.SourceFileLoader("dailycap_under_test", path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)                       # `main()` is guarded by __name__, so nothing runs
    print("    module-level `say` bound: %s" % ("yes" if hasattr(module, "say") else "NO"))
    drift = subprocess.run(["python3", "/usr/local/bin/policy-drift"],
                           capture_output=True, text=True, timeout=120)
    module.__dict__["drift"] = drift                      # the one name the block reads from around it
    print("    real policy-drift exit=%d, %d line(s) of output"
          % (drift.returncode, len((drift.stdout or "").splitlines())))
    try:
        exec(compile(block_from(path), path, "exec"), module.__dict__)   # noqa: S102 - that is the point
    except NameError:
        print("    --> CRASHED, exactly as the journal says:")
        for line in traceback.format_exc().strip().splitlines()[-3:]:
            print("        " + line)
        return False
    print("    --> completed without a traceback")
    return True


def main():
    print("=== the file as it was, before tonight's patch ===")
    old_ok = run_against(OLD)
    print()
    print("=== the file as it is now ===")
    new_ok = run_against(NEW)
    print()
    if old_ok:
        print("[!!] the backup did not crash - the bug was not what we think it was")
        return 1
    if not new_ok:
        print("[!!] the installed file still crashes")
        return 1
    print("the old file raises NameError at that line; the installed one does not")
    return 0


if __name__ == "__main__":
    sys.exit(main())
