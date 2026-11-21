#!/usr/bin/env python3
"""Report the usage-snapshot generator's exit status instead of discarding it.

Measured (rig-autodispatch-2026-09-22-the-budget-gate-cannot-refuse-and-never-learns-which-lane.md):
`litellm-usage-push` line 28 runs `model-usage-json` inside the gateway with all output and exit status
discarded (`>/dev/null 2>&1`), then unconditionally pulls and pushes whatever `/etc/litellm/usage.json`
contains, printing "usage snapshot copied: N bytes, version 2" whether the generator succeeded or not.

If the generator dies - a missing `.env`, Postgres down, a decrypt failure - the transport still reports
success, and `budget_ok()`'s 60-minute `written`-age check is the only thing standing between the
dispatcher and a snapshot that stopped updating. That check is real and correct (kept as-is here); this
patch is about not hiding the failure from the operator and the log, not about changing what gets pushed.

Effect: the generation step's exit status is captured and logged. A nonzero status prints an explicit
`[!!]` line naming it, same style as the two existing failure branches just below it (`no snapshot on`,
`could not place the snapshot on`). Nothing about the pull/push logic changes - a failed generation still
leaves the *previous* (older) file on disk, which is exactly the case the `written`-age check exists for.

Idempotent: re-running makes no further change.
"""

import hashlib
import os
import shutil
import sys

SLUG = "the-generator-failure-is-not-silent"
TARGET = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin/litellm-usage-push"

OLD = (
    "pct exec \"$SRC_CT\" -- bash -lc 'set -a; . /etc/litellm/.env; set +a; "
    "/usr/local/bin/model-usage-json' >/dev/null 2>&1\n"
)
NEW = (
    "if ! pct exec \"$SRC_CT\" -- bash -lc 'set -a; . /etc/litellm/.env; set +a; "
    "/usr/local/bin/model-usage-json' >/dev/null 2>&1; then\n"
    "  # Not fatal on its own - the previous file (older `written`) is still on disk, and\n"
    "  # budget_ok()'s 60-minute age check is what actually protects the dispatcher from it.\n"
    "  # This line exists so the failure is visible instead of silently discarded.\n"
    "  echo \"  [!!] usage-snapshot generator failed on $SRC_CT - pushing whatever is already there\"\n"
    "fi\n"
)


def main():
    if not os.path.exists(TARGET):
        print("FAILED: %s does not exist on this host" % TARGET)
        return 1
    src = open(TARGET, encoding="utf-8").read()
    before = hashlib.md5(src.encode()).hexdigest()

    if "usage-snapshot generator failed on" in src:
        print("already patched (%s), nothing to do" % before)
        return 0
    if OLD not in src:
        print("FAILED: the generation-line anchor was not found - refusing to guess")
        return 1

    out = src.replace(OLD, NEW, 1)
    tmp_check = TARGET + ".syncheck-" + SLUG
    with open(tmp_check, "w", encoding="utf-8") as fh:
        fh.write(out)
    rc = os.system("bash -n %s" % tmp_check)
    os.remove(tmp_check)
    if rc != 0:
        print("FAILED: bash -n rejected the patched script")
        return 1

    mode = os.stat(TARGET).st_mode
    backup = "%s.bak-%s" % (TARGET, SLUG)
    if not os.path.exists(backup):
        shutil.copy2(TARGET, backup)

    tmp = TARGET + ".tmp-" + SLUG
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(out)
    os.chmod(tmp, mode & 0o7777)
    os.replace(tmp, TARGET)

    live = open(TARGET, encoding="utf-8").read()
    assert "usage-snapshot generator failed on" in live, "the change is not live"
    assert live != open(backup, encoding="utf-8").read(), "live file equals its backup"
    if os.system("bash -n %s" % TARGET) != 0:
        raise SystemExit("live file failed bash -n after install")

    print("patched %s -> %s (backup %s)"
          % (before, hashlib.md5(live.encode()).hexdigest(), backup))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
