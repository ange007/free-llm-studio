#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stop litellm-usage-push (serv1) from hiding a crashing usage generator.

Task: rig-host-2026-09-29-a-crashing-usage-generator-stops-every-room-without-a-word.

MEASURED (serv1, 2026-09-29 13:33-15:54): /usr/local/bin/model-usage-json on CT 104 crashed on every
run (TypeError, allowances()); litellm-usage-push ran it as `pct exec 104 -- ... model-usage-json
>/dev/null 2>&1` and carried the OLD /etc/litellm/usage.json forward as if nothing had happened.
rig-autodispatch then refused every dispatch tick for 2h20m on a 139-minute-old snapshot, with no
notice anywhere but its own systemd journal.

Patches /usr/local/bin/litellm-usage-push in place (exact anchors, exit non-zero on a miss):
  - the generator's stderr is captured instead of discarded; a crash, or usage.json's own `written`
    field being 30+ minutes old, now calls a new notify_gen_problem() (rig-notify --severity warning,
    CT 104 first, this host's own rig-notify as a fallback - same convention as rig-backup-notify's
    notify()) naming the generator's last stderr line and/or the snapshot's age;
  - the script still carries every other file below (those transports are independent of the
    generator) but now exits 1 at the very end when either condition fired.
Patches /etc/systemd/system/litellm-usage-push.service: adds OnFailure=rig-notify@%n.service - the
unit had NONE before this, so a non-zero exit here never reached a human at all (rig-host-memory.
service already wires the identical pattern).

Idempotent: a marker string (notify_gen_problem) already present means both files are already patched.
"""
import ast
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

USAGE_PUSH = "/usr/local/bin/litellm-usage-push"
SERVICE = "/etc/systemd/system/litellm-usage-push.service"
SLUG = "a-crashing-usage-generator-stops-every-room-without-a-word"

A_GEN = '''if ! pct exec "$SRC_CT" -- bash -lc 'set -a; . /etc/litellm/.env; set +a; /usr/local/bin/model-usage-json' >/dev/null 2>&1; then
  # Not fatal on its own - the previous file (older `written`) is still on disk, and
  # budget_ok()'s 60-minute age check is what actually protects the dispatcher from it.
  # This line exists so the failure is visible instead of silently discarded.
  echo "  [!!] usage-snapshot generator failed on $SRC_CT - pushing whatever is already there"
fi
if ! pct pull "$SRC_CT" /etc/litellm/usage.json "$TMP" >/dev/null 2>&1; then
  echo "  [!!] no snapshot on $SRC_CT"
  exit 1
fi
if ! pct push "$DST_CT" "$TMP" "$DEST" >/dev/null 2>&1; then
  echo "  [!!] could not place the snapshot on $DST_CT"
  exit 1
fi
'''

B_GEN = '''# rig-host-2026-09-29-a-crashing-usage-generator-stops-every-room-without-a-word: the generator's
# failure used to be swallowed here (`>/dev/null 2>&1`) while this unit kept "succeeding" by carrying
# the same stale usage.json forward - rig-autodispatch then refused every tick on a snapshot 139 min
# old for 2h20m, with no notice anywhere but its own journal. notify_gen_problem() is the one new
# warn notice (CT 104 first - it has the Telegram leg and records host `hypervisor`; this host's own
# rig-notify as a fallback, same convention as rig-backup-notify's notify()); usage_age_min() reads
# the snapshot's own `written` field the same way json_version() reads `version`, above.
notify_gen_problem() {   # <text>
  if pct exec "$SRC_CT" -- /usr/local/bin/rig-notify --severity warning --source litellm-usage-push \\
       --kind usage-generator-problem "$1" >/dev/null 2>&1; then
    return 0
  fi
  [ -x /usr/local/bin/rig-notify ] && /usr/local/bin/rig-notify --severity warning \\
    --source litellm-usage-push --kind usage-generator-problem \\
    "$1 [recorded on the hypervisor: CT $SRC_CT rig-notify unreachable]" >/dev/null 2>&1
  return 0
}

usage_age_min() {   # <local json file> -> minutes since "written" on stdout, or nothing (unknown)
  if command -v jq >/dev/null 2>&1; then
    written=$(jq -r '.written // empty' "$1" 2>/dev/null)
  else
    written=$(python3 -c 'import json,sys
try:
    w = json.load(open(sys.argv[1])).get("written")
    print(w if w else "")
except Exception:
    print("")' "$1" 2>/dev/null)
  fi
  [ -n "$written" ] || return 1
  python3 -c 'import sys,time
try:
    print(int((time.time() - float(sys.argv[1])) / 60))
except Exception:
    sys.exit(1)' "$written" 2>/dev/null
}

GEN_PROBLEM=0
GEN_ERR=""
GEN_LOG=$(mktemp)
if ! pct exec "$SRC_CT" -- bash -lc 'set -a; . /etc/litellm/.env; set +a; /usr/local/bin/model-usage-json' >"$GEN_LOG" 2>&1; then
  # Not fatal to the REST of this run - the previous file (older `written`) is still on disk, and the
  # freshness check below is what actually protects the dispatcher - but it must be said, and this
  # unit must end non-zero so its own OnFailure= alarm (rig-notify-unit-failed) fires too.
  GEN_ERR="$(tail -n 1 "$GEN_LOG" | tr -d '\\r')"
  echo "  [!!] usage-snapshot generator failed on $SRC_CT - pushing whatever is already there ($GEN_ERR)"
fi
rm -f "$GEN_LOG"
if ! pct pull "$SRC_CT" /etc/litellm/usage.json "$TMP" >/dev/null 2>&1; then
  echo "  [!!] no snapshot on $SRC_CT"
  exit 1
fi
STALE_MIN=""
age=$(usage_age_min "$TMP")
if [ -n "$age" ] && [ "$age" -ge 30 ] 2>/dev/null; then
  STALE_MIN="$age"
  echo "  [!!] usage.json is ${age} min old (limit 30)"
fi
if [ -n "$GEN_ERR" ] || [ -n "$STALE_MIN" ]; then
  MSG="usage.json generator problem on $SRC_CT"
  [ -n "$GEN_ERR" ] && MSG="$MSG: $GEN_ERR"
  [ -n "$STALE_MIN" ] && MSG="$MSG${GEN_ERR:+;} snapshot is ${STALE_MIN} min old (limit 30)"
  notify_gen_problem "$MSG"
  GEN_PROBLEM=1
fi
if ! pct push "$DST_CT" "$TMP" "$DEST" >/dev/null 2>&1; then
  echo "  [!!] could not place the snapshot on $DST_CT"
  exit 1
fi
'''

A_TAIL = '''else
  echo "  (no notices file from the app host, or it could not be read in 30 s)"
fi
'''

B_TAIL = '''else
  echo "  (no notices file from the app host, or it could not be read in 30 s)"
fi

# rig-host-2026-09-29-a-crashing-usage-generator-stops-every-room-without-a-word: everything above
# still ran (the transports are independent of the generator), but a generator crash or a stale
# snapshot is this unit's own failure to report - fail last, non-zero, so OnFailure= actually fires.
if [ "$GEN_PROBLEM" = "1" ]; then
  exit 1
fi
'''

A_UNIT = '''[Unit]
Description=Carry the gateway's usage snapshot to the dashboard's mirror
After=network-online.target
'''

B_UNIT = '''[Unit]
Description=Carry the gateway's usage snapshot to the dashboard's mirror
After=network-online.target
# rig-host-2026-09-29-a-crashing-usage-generator-stops-every-room-without-a-word: this unit now ends
# non-zero when the generator crashed or usage.json is stale (>30 min) - wired the same way
# rig-host-memory.service already is, so that failure reaches a human via rig-notify-unit-failed too.
OnFailure=rig-notify@%n.service
'''

MARKER = "notify_gen_problem"


def die(msg):
    sys.exit("FAIL: " + msg)


def md5(path):
    with open(path, "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


def write_atomic(dst, data, mode):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(dst), prefix="." + os.path.basename(dst) + ".")
    with os.fdopen(fd, "wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, dst)


def backup(dst):
    bak = dst + ".bak-" + SLUG
    if os.path.exists(dst) and not os.path.exists(bak):
        shutil.copy2(dst, bak)
        print("  backup %s" % bak)


def patch_usage_push():
    if not os.path.isfile(USAGE_PUSH):
        die("%s does not exist - is this serv1?" % USAGE_PUSH)
    text = open(USAGE_PUSH, encoding="utf-8").read()
    if MARKER in text:
        print("  = %s already patched" % USAGE_PUSH)
        return
    for name, anchor in (("generator block", A_GEN), ("tail", A_TAIL)):
        if text.count(anchor) != 1:
            die("anchor %r found %d times in %s (want exactly 1)" % (name, text.count(anchor), USAGE_PUSH))
    new = text.replace(A_GEN, B_GEN).replace(A_TAIL, B_TAIL)
    subprocess.run(["bash", "-n", "-c", "cat"], input=new.encode("utf-8"), check=True)
    mode = os.stat(USAGE_PUSH).st_mode & 0o7777
    backup(USAGE_PUSH)
    write_atomic(USAGE_PUSH, new.encode("utf-8"), mode)
    print("  + %s patched, md5 %s, mode %o" % (USAGE_PUSH, md5(USAGE_PUSH), mode))


def patch_service():
    if not os.path.isfile(SERVICE):
        die("%s does not exist - is this serv1?" % SERVICE)
    text = open(SERVICE, encoding="utf-8").read()
    if "OnFailure=rig-notify@%n.service" in text:
        print("  = %s already patched" % SERVICE)
        return
    if text.count(A_UNIT) != 1:
        die("anchor 'unit header' found %d times in %s (want exactly 1)" % (text.count(A_UNIT), SERVICE))
    new = text.replace(A_UNIT, B_UNIT)
    if "[Unit]" not in new:
        die("%s lost its [Unit] section" % SERVICE)
    mode = os.stat(SERVICE).st_mode & 0o7777
    backup(SERVICE)
    write_atomic(SERVICE, new.encode("utf-8"), mode)
    print("  + %s patched, md5 %s" % (SERVICE, md5(SERVICE)))


def main():
    if not os.path.isfile("/etc/systemd/system/rig-notify@.service"):
        die("anchor miss: serv1's rig-notify@.service template is missing")
    patch_usage_push()
    patch_service()
    subprocess.run(["systemctl", "daemon-reload"], check=True)
    # post-install assertions
    text = open(USAGE_PUSH, encoding="utf-8").read()
    if MARKER not in text or "GEN_PROBLEM=1" not in text:
        die("post-install: %s missing its new logic" % USAGE_PUSH)
    unit_text = open(SERVICE, encoding="utf-8").read()
    if "OnFailure=rig-notify@%n.service" not in unit_text:
        die("post-install: %s missing OnFailure=" % SERVICE)
    check = subprocess.run(["bash", "-n", USAGE_PUSH], capture_output=True, text=True)
    if check.returncode != 0:
        die("bash -n %s failed:\n%s" % (USAGE_PUSH, check.stderr))
    print("ok: %s md5 %s; %s md5 %s" % (USAGE_PUSH, md5(USAGE_PUSH), SERVICE, md5(SERVICE)))


if __name__ == "__main__":
    main()
