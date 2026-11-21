#!/usr/bin/env python3
"""`rig-health` has crashed at line 27 every day since 2026-09-08. Bind `urllib` where the call needs it,
and give the unit the failure notifier every other gateway unit already has.

**What broke.** `rig/user-agent-everywhere.py` inserts a `_install_user_agent()` helper plus a module-scope
call to it "after the last import line, so `urllib` is bound and nothing runs before it". That comment
holds for twenty-one of the twenty-two tools it patched. It does not hold for `rig-health`, whose only
`import urllib.request` sits *indented inside* `openrouter_balance()` - so the script's scan for lines
starting at column 0 with `import ` landed the block after `import sys`, and the call at module scope
reaches for a name nothing at module scope ever bound:

    Traceback (most recent call last):
      File "/usr/local/bin/rig-health", line 27, in <module>
        _install_user_agent()
      File "/usr/local/bin/rig-health", line 22, in _install_user_agent
        opener = urllib.request.build_opener()
    NameError: name 'urllib' is not defined. Did you forget to import 'urllib'?

**Why the import moves rather than the call going away.** The patch's whole point is a *default opener*:
`install_opener` is process-global, so `urlopen` inside a helper nobody remembers - here
`openrouter_balance()`, which calls a provider API behind a CDN - picks the header up without being
touched. Deleting the top-level call would make the file load and silently restore the bug the patch
existed to fix, because the function-local `import urllib.request` re-binds the name locally but installs
no opener. So: add `import urllib.request` at module scope, keep the call. The now-redundant local import
stays where it is - it is harmless, and this script's job is the one-line fix, not tidying.

**Why `ast.parse` could not have caught it.** `urllib` is a valid *name* to a parser; the failure is an
unresolved *reference*, and only the interpreter resolves references. So this script adds a second gate
after `ast.parse`: it really imports the candidate file in a subprocess, and refuses to install if the
import raises. `rig-health`'s module scope is side-effect-free by the rig's own convention (everything
real is behind `if __name__ == "__main__"`), which is what makes that gate safe to run here.

**Second half of the bug.** `rig-health.service` was the only one of the gateway's fifteen units with no
`OnFailure=rig-notify@%n.service`, which is why six days of tracebacks reached nobody. The drop-in is
copied byte-for-byte from `model-health.service.d/50-notify-on-failure.conf` rather than retyped, so it
cannot drift from the other fourteen.

Idempotent: re-running prints "nothing to do" for whichever half is already in place.
`ast.parse` and a real import before installing, `.bak-<slug>` beside the file, `os.replace` after `fsync`.
"""
import ast
import io
import os
import subprocess
import sys

SLUG = "rig-health-16-notify-never-fires-and-a-parse-cannot-catch-why"
TARGET = os.environ.get("RIG_HEALTH", "/usr/local/bin/rig-health")

# The drop-in is copied from a unit that already has it, so "matching the other fourteen" is a fact
# rather than a claim about what I typed.
TEMPLATE = "/etc/systemd/system/model-health.service.d/50-notify-on-failure.conf"
DROPIN_DIR = "/etc/systemd/system/rig-health.service.d"
DROPIN = os.path.join(DROPIN_DIR, "50-notify-on-failure.conf")

ANCHOR = "import sys"                       # the last module-scope import in the file
WANT = "import urllib.request"
CALL = "_install_user_agent()"

# An explicit `SourceFileLoader`, not `spec_from_file_location`: the candidate is a `.tmp-<slug>` file,
# and file-location lookup picks its loader from the extension - it would find none and hand back a spec
# with `loader=None`, which is a crash in the gate rather than a verdict about the file.
PROBE = (
    "import importlib.machinery, importlib.util, sys\n"
    "loader = importlib.machinery.SourceFileLoader('_rig_health_probe', sys.argv[1])\n"
    "spec = importlib.util.spec_from_loader(loader.name, loader)\n"
    "module = importlib.util.module_from_spec(spec)\n"
    "loader.exec_module(module)\n"
    "print('imported ok')\n"
)


def fix_script():
    """Bind `urllib` at module scope. Returns 0 on success or if already done, 1 on refusal."""
    text = io.open(TARGET, encoding="utf-8").read()
    lines = text.split("\n")

    if WANT in [line.rstrip() for line in lines]:
        print("%s already imports urllib.request at module scope - nothing to do" % TARGET)
        return 0

    # The call this fix exists to serve must actually be there, at column 0, exactly once.
    calls = [i for i, line in enumerate(lines) if line.rstrip() == CALL]
    assert len(calls) == 1, "expected exactly one module-scope %r, found %d" % (CALL, len(calls))

    where = [i for i, line in enumerate(lines) if line.rstrip() == ANCHOR]
    assert len(where) == 1, "expected exactly one %r at column 0, found %d" % (ANCHOR, len(where))
    index = where[0]
    assert index < calls[0], "the anchor is below the call it must precede (%d vs %d)" % (index, calls[0])
    assert lines[index] == ANCHOR, "the anchor drifted: %r" % lines[index]

    lines[index:index + 1] = [ANCHOR, WANT]
    out = "\n".join(lines)
    assert out.count("\n%s\n" % WANT) == 1, "the import did not land exactly once"
    assert out.count(CALL) == text.count(CALL), "the call was duplicated or lost"
    assert len(out) == len(text) + len(WANT) + 1, "more changed than one inserted line"

    tmp = TARGET + ".tmp-" + SLUG
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(out)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, 0o755)

    # Gate one: syntax. This is the gate every patch script in this rig already runs.
    try:
        ast.parse(out)
    except SyntaxError as error:
        os.unlink(tmp)
        print("REFUSED: ast.parse objected: %s" % str(error)[:200])
        return 1
    print("ast.parse: ok")

    # Gate two: a real import, which is the only thing that resolves a name. This is the gate that
    # would have caught the original bug in seconds.
    done = subprocess.run([sys.executable, "-c", PROBE, tmp],
                          capture_output=True, text=True, check=False, timeout=60)
    if done.returncode != 0:
        os.unlink(tmp)
        print("REFUSED: the file does not import:\n%s" % (done.stderr or "")[-600:])
        return 1
    print("real import: ok (%s)" % (done.stdout or "").strip())

    backup = TARGET + ".bak-" + SLUG
    if not os.path.exists(backup):
        with io.open(backup, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.chmod(backup, 0o755)
        print("kept %s" % backup)
    os.replace(tmp, TARGET)
    print("installed %s (line %d: %s)" % (TARGET, index + 2, WANT))
    return 0


def fix_unit():
    """Give rig-health.service the notifier drop-in the other fourteen units have."""
    if os.path.exists(DROPIN):
        print("%s already exists - nothing to do" % DROPIN)
        return 0
    assert os.path.exists(TEMPLATE), "no template to copy from: %s" % TEMPLATE
    template = io.open(TEMPLATE, encoding="utf-8").read()
    assert "OnFailure=rig-notify@%n.service" in template, "the template has no OnFailure: %r" % template[:200]

    os.makedirs(DROPIN_DIR, exist_ok=True)
    tmp = DROPIN + ".tmp-" + SLUG
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(template)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, 0o644)
    os.replace(tmp, DROPIN)
    assert io.open(DROPIN, encoding="utf-8").read() == template, "the drop-in does not match the template"
    print("installed %s (byte-identical to %s)" % (DROPIN, TEMPLATE))

    done = subprocess.run(["systemctl", "daemon-reload"], capture_output=True, text=True,
                          check=False, timeout=120)
    if done.returncode != 0:
        print("WARNING: daemon-reload failed: %s" % (done.stderr or "")[:300])
        return 1
    print("daemon-reload: ok")
    return 0


def main():
    rc = fix_script()
    if rc:
        return rc
    return fix_unit()


if __name__ == "__main__":
    sys.exit(main())
