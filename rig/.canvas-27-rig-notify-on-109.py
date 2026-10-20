#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rig-canvas-27, item "rig-notify on 109": give oh-provision a step that installs the real tool.

rig-canvas-27 measured that `stack-update.sh` on the devtools host (LXC 109) cannot call `rig-notify`
because it is not installed there - it lives on LXC 104 (the LiteLLM gateway) and reads
`/etc/litellm/.env`, which 109 does not have. `stack-update.sh` already accounts for this
(`if [ -x /usr/local/bin/rig-notify ] ... LITELLM_ENV="$BRIDGE_ENV"`), falling back to the bridge's own
Telegram bot token plus ntfy when the binary is absent. That fallback is what is live today.

The tool itself is not owner-provisioned material the mirror refuses (it carries no secret - it reads
`TG_BOT_TOKEN` from whatever `LITELLM_ENV` names at call time) and it is already mirrored into this repo
at `devtools-stacks/litellm/rig-notify`, a plain copy of what runs on LXC 104
(`stacks-backup`'s equivalent on the gateway host writes it there; confirmed byte-identical to the live
104 binary on 2026-09-13). So the fix is to have `oh-provision` install it from that path on every run,
the same way step 2 installs every other host script from its own mirror - `oh-provision` just has never
looked in the *litellm* mirror before, only its own `host-scripts/` one.

Idempotent: re-running this patch against an already-patched file is a no-op (checked by the marker
string). Verified with `bash -n` before install. `.bak-canvas-27-rig-notify-on-109` kept beside the
changed file.
"""
import os
import subprocess
import sys

TARGET = "/usr/local/bin/oh-provision"
REPO_MIRROR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "devtools-stacks", "host-scripts", "oh-provision",
)
MARKER = "2b. rig-notify"

ANCHOR = '''step "2. host scripts"
for f in "$MIRROR"/host-scripts/*; do
  [ -f "$f" ] || continue
  base=$(basename "$f")
  case "$base" in
    *.py) dest=/usr/local/lib/$base ;;
    *)    dest=/usr/local/bin/$base ;;
  esac
  act "$base -> $dest" install -m 0755 "$f" "$dest"
done
'''

INSERT = '''
step "2b. rig-notify - a real alerting channel instead of stack-update's ntfy/telegram fallback"
# rig-canvas-27: stack-update.sh already prefers rig-notify when it is executable, pointing
# LITELLM_ENV at the bridge's own .env (TG_ALLOWED_CHATS is empty on this host, so every caller here
# has to pass --to). The tool itself lives on LXC 104 today; this installs the same file from the
# litellm mirror rather than the devtools one, since stacks-backup on 109 never collected it.
RIG_NOTIFY_SRC="${PROJECTS_ROOT:-/mnt/mega}/${KIT_DIR:-free-llm}/devtools-stacks/litellm/rig-notify"
if [ ! -f "$RIG_NOTIFY_SRC" ]; then
  echo "  [note] no rig-notify at $RIG_NOTIFY_SRC - stack-update keeps using its ntfy/telegram fallback"
elif [ -x /usr/local/bin/rig-notify ] && cmp -s "$RIG_NOTIFY_SRC" /usr/local/bin/rig-notify; then
  echo "  [ok] rig-notify is already here and unchanged"
else
  act "rig-notify (from LXC 104's tool; pass LITELLM_ENV=... --to ... on this host)" \\
    install -m 0755 "$RIG_NOTIFY_SRC" /usr/local/bin/rig-notify
fi
'''


def patched(text):
    if MARKER in text:
        return text
    if ANCHOR not in text:
        raise SystemExit("anchor not found - oh-provision has moved since this patch was written")
    return text.replace(ANCHOR, ANCHOR + INSERT, 1)


def install_one(path):
    if not os.path.isfile(path):
        print("missing, skipped: %s" % path)
        return
    with open(path, "r", encoding="utf-8", newline="") as fh:
        before = fh.read()
    after = patched(before)
    if after == before:
        print("already installed: %s" % path)
        return
    check = subprocess.run(["bash", "-n"], input=after.encode("utf-8"),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if check.returncode != 0:
        raise SystemExit("bash -n rejected the patched script for %s:\n%s"
                          % (path, check.stderr.decode("utf-8", "replace")))
    bak = path + ".bak-canvas-27-rig-notify-on-109"
    if not os.path.exists(bak):
        with open(bak, "w", encoding="utf-8", newline="") as fh:
            fh.write(before)
    tmp = path + ".tmp-canvas-27-rig-notify-on-109"
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(after)
        fh.flush()
        os.fsync(fh.fileno())
    mode = os.stat(path).st_mode
    os.replace(tmp, path)
    os.chmod(path, mode)
    print("patched: %s" % path)


if __name__ == "__main__":
    targets = sys.argv[1:] or [TARGET, REPO_MIRROR]
    for t in targets:
        install_one(t)
