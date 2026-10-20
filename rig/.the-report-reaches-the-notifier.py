# -*- coding: utf-8 -*-
"""The measurement belongs on the gateway host; this is how its report reaches the host that tells.

`rig-repo-05`'s last item asks, among other things, how `report.json` gets from the host that measures
to the host that notifies "if those are different hosts (a third transport beside
`litellm-usage-push`, or the notifier moving)". Measured rather than chosen:

* the notifier cannot move. `model-watch-notify` reads the bridge's `.env` for a bot token, the
  bridge's `data/state.json` for a learned chat, the panel's `settings.json` for whether the operator
  wants model notices at all, and ntfy on `localhost:8934`. All four are on 109 and none of them is
  the core's business - which is the seam's whole argument.
* it is not a third transport either. `docs/contract.md` §5 already names one: "Files are written
  locally; carrying them anywhere is the consumer's transport (in this rig, `litellm-usage-push`)".
  So `litellm-usage-push` carries one more file, and the sentence stays true.

The report goes to `/var/lib/model-watch/report.json` on the devtools host - the path the notifier
already reads - and deliberately **not** into the MEGA mirror beside `usage.json` and `guard.json`.
Those are read by agents and by the panel; this one is an input to a single tool on a single host, and
the mirror is a cloud sync.

Three edits and two new files:

* `litellm-usage-push` gains the carry, and a `json_version` helper, because two of the files it moves
  now name a contract version and the version-reading idiom was already written out once inline. It
  warns and carries for the report exactly as it does for `usage.json`: a transport that refuses only
  makes the thing it carries stale in silence, and the refusal belongs in `model-watch-notify`, which
  reads the shape.
* `oh-provision` enables `model-watch-notify.timer`, in the loop that was given `canvas-lane-follow`
  and `room-outcome-audit` earlier tonight for the same reason: a tool installed and never run.
* `stacks-backup` collects its two units, so a fresh host gets them at all - the defect this file has
  now recorded seven times.
* `devtools-stacks/systemd/model-watch-notify.{service,timer}` are written beside the others.

Why a timer when `rig-dropins/model-watch-notify.conf` exists: the drop-in is right where the gateway
and the messenger are the same host, and it stays. It is wrong here, where they are not - there is no
`model-watch.service` on the devtools host to hang an `ExecStartPost` on once the pre-split copy is
retired. Both are safe to install together: the notifier records the report's `written` stamp when it
acts, so one measurement is told once however it is invoked.

Idempotent, `bash -n` before install, mode preserved, `.bak-report-reaches-notifier` beside each
changed file.

    python rig/.the-report-reaches-the-notifier.py \\
        --push devtools-stacks/host-scripts/litellm-usage-push \\
        --provision devtools-stacks/host-scripts/oh-provision \\
        --backup devtools-stacks/host-scripts/stacks-backup
"""
import argparse
import os
import subprocess
import sys


# --------------------------------------------------------------------------- litellm-usage-push

PUSH_HELPER_OLD = '''TMP=$(mktemp)
trap 'rm -f "$TMP"' EXIT
'''
PUSH_HELPER_NEW = '''TMP=$(mktemp)
trap 'rm -f "$TMP"' EXIT

# One reader for a `version` field, because two of the files carried below name a contract version
# now. jq where it is installed, python where it is not, and a word rather than an empty string when
# the file cannot be read at all: "absent" and "unreadable" are different problems and a transport
# that prints neither is how a snapshot goes stale without anybody noticing.
json_version() {
  if command -v jq >/dev/null 2>&1; then
    jq -r '.version // "absent"' "$1" 2>/dev/null || echo unreadable
  else
    python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("version","absent"))' \\
      "$1" 2>/dev/null || echo unreadable
  fi
}
'''

PUSH_VER_OLD = '''CONTRACT_VERSION=1
if command -v jq >/dev/null 2>&1; then
  ver=$(jq -r '.version // "absent"' "$TMP" 2>/dev/null || echo unreadable)
else
  ver=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("version","absent"))' \\
        "$TMP" 2>/dev/null || echo unreadable)
fi
if [ "$ver" != "$CONTRACT_VERSION" ]; then'''
PUSH_VER_NEW = '''CONTRACT_VERSION=1
ver=$(json_version "$TMP")
if [ "$ver" != "$CONTRACT_VERSION" ]; then'''

PUSH_REPORT_OLD = '''for f in config.yaml providers.yaml guard.json; do
  T=$(mktemp)
  if pct pull "$SRC_CT" "/etc/litellm/$f" "$T" >/dev/null 2>&1      && pct push "$DST_CT" "$T" "/mnt/mega/free-llm/devtools-stacks/litellm/$f" >/dev/null 2>&1; then
    echo "  $f refreshed ($(wc -c < "$T") bytes)"
  else
    echo "  [!!] $f not refreshed"
  fi
  rm -f "$T"
done'''
PUSH_REPORT_NEW = '''for f in config.yaml providers.yaml guard.json; do
  T=$(mktemp)
  if pct pull "$SRC_CT" "/etc/litellm/$f" "$T" >/dev/null 2>&1      && pct push "$DST_CT" "$T" "/mnt/mega/free-llm/devtools-stacks/litellm/$f" >/dev/null 2>&1; then
    echo "  $f refreshed ($(wc -c < "$T") bytes)"
  else
    echo "  [!!] $f not refreshed"
  fi
  rm -f "$T"
done

# And `model-watch`'s daily measurement, from the host that measures to the host that decides who to
# tell. docs/contract.md §5 names this tool as the rig's transport for core files, so this is that
# transport rather than a third one. The report is about two kilobytes and is written once a day;
# carrying it every quarter of an hour costs nothing and means the notifier never waits on a push.
#
# The destination is the path `model-watch-notify` reads, not the MEGA mirror the three files above
# go to. Those are read by agents and by the panel; this one is an input to a single tool on a single
# host, and the mirror is a cloud sync.
REPORT_CONTRACT_VERSION=2
T=$(mktemp)
if pct pull "$SRC_CT" /var/lib/model-watch/report.json "$T" >/dev/null 2>&1; then
  rver=$(json_version "$T")
  if [ "$rver" != "$REPORT_CONTRACT_VERSION" ]; then
    echo "  [!!] the model-watch report says version $rver; this carries version $REPORT_CONTRACT_VERSION (docs/contract.md 3c)"
    echo "       carried anyway - the refusal belongs in model-watch-notify, which reads the shape"
  fi
  pct exec "$DST_CT" -- mkdir -p /var/lib/model-watch >/dev/null 2>&1
  if pct push "$DST_CT" "$T" /var/lib/model-watch/report.json >/dev/null 2>&1; then
    echo "  model-watch report carried: $(wc -c < "$T") bytes, version $rver -> $DST_CT"
  else
    echo "  [!!] the model-watch report was not placed on $DST_CT"
  fi
else
  echo "  (no model-watch report on $SRC_CT yet - the gateway has not measured)"
fi
rm -f "$T"'''


# --------------------------------------------------------------------------- oh-provision

PROV_OLD = '''#   room-outcome-audit  the third tool this task's own acceptance names.
#'''
PROV_NEW = '''#   room-outcome-audit  the third tool this task's own acceptance names.
#   model-watch-notify  the rig half of `model-watch`. Where the gateway and the messenger are the
#                       same host this is an `ExecStartPost=` drop-in on the core's unit, installed by
#                       step 5 above, and the timer has nothing to add. Where the gateway is its own
#                       container - this rig - the core measures there, `litellm-usage-push` carries
#                       the report, and without this timer nothing ever reads it. Enabling it is safe
#                       either way: the notifier acts on a measurement once, by its `written` stamp.
#'''

PROV_LOOP_OLD = '''for t in shadow-snap shadow-mirror env-backup shared-map canvas-watch canvas-lane-follow \\
         room-outcome-audit; do'''
PROV_LOOP_NEW = '''for t in shadow-snap shadow-mirror env-backup shared-map canvas-watch canvas-lane-follow \\
         room-outcome-audit model-watch-notify; do'''


# --------------------------------------------------------------------------- stacks-backup

BACKUP_OLD = '''         /etc/systemd/system/room-outcome-audit.{service,timer}; do'''
BACKUP_NEW = '''         /etc/systemd/system/room-outcome-audit.{service,timer} \\
         /etc/systemd/system/model-watch-notify.{service,timer}; do'''


SLUG = ".bak-report-reaches-notifier"


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def check_bash(text):
    """`bash -n` over the result, never over the file about to be replaced.

    The candidate is written beside the target rather than into the system temporary directory: this
    script is run from a Windows working copy as often as from a host, and Git Bash cannot open a
    `C:\\Users\\...` path handed to it as an argument.
    """
    name = "candidate-%d.sh" % os.getpid()
    with open(name, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    try:
        done = subprocess.run(["bash", "-n", "./" + name], capture_output=True, text=True,
                              check=False)
        if done.returncode != 0:
            raise SystemExit("  [!!] bash -n refused the result:\n%s" % done.stderr.strip())
    finally:
        os.unlink(name)


def patch(path, guard, edits, validate):
    if not os.path.isfile(path):
        print("  [!!] %s: not here" % path)
        return 0
    text = read(path)
    if guard in text:
        print("  %s: already carries this change - skipped" % os.path.basename(path))
        return 0
    for old, new in edits:
        if old not in text:
            raise SystemExit("  [!!] %s: anchor not found, refusing to guess:\n      %s"
                             % (path, old.strip().splitlines()[0]))
        text = text.replace(old, new, 1)
    validate(text)
    mode = os.stat(path).st_mode
    with open(path + SLUG, "w", encoding="utf-8", newline="") as backup:
        backup.write(read(path))
    tmp = path + ".tmp-report-reaches-notifier"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    print("  %s: changed (previous text at %s)"
          % (os.path.basename(path), os.path.basename(path) + SLUG))
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--push", action="append", default=[])
    parser.add_argument("--provision", action="append", default=[])
    parser.add_argument("--backup", action="append", default=[])
    args = parser.parse_args()

    changed = 0
    for path in args.push:
        changed += patch(path, "REPORT_CONTRACT_VERSION",
                         [(PUSH_HELPER_OLD, PUSH_HELPER_NEW),
                          (PUSH_VER_OLD, PUSH_VER_NEW),
                          (PUSH_REPORT_OLD, PUSH_REPORT_NEW)], check_bash)
    for path in args.provision:
        changed += patch(path, "room-outcome-audit model-watch-notify",
                         [(PROV_OLD, PROV_NEW), (PROV_LOOP_OLD, PROV_LOOP_NEW)], check_bash)
    for path in args.backup:
        changed += patch(path, "model-watch-notify.{service,timer}",
                         [(BACKUP_OLD, BACKUP_NEW)], check_bash)
    print("  %d file(s) changed" % changed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
