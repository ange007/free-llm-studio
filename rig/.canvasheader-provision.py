#!/usr/bin/env python3
"""Pin `LOCAL_BACKEND_API_KEY` in `oh-provision` step 5b, and hand it to the one caller in a container.

The owner's decision: one static, well-permissioned secret in the same 0600 `.env` `OH_SECRET_KEY`
already lives in, rather than six callers learning to fetch a rotating key.

What it does, stated the way the mechanism actually works rather than the way it reads: pinning this
variable **turns the canvas's session-key enforcement off**, it does not satisfy it.
`entrypoint.sh:198` mints a key and exports `OH_SESSION_API_KEYS_0` *only* when
`LOCAL_BACKEND_API_KEY` is blank; setting it skips that block, `config.session_api_keys` stays empty,
and every route answers without a credential. That is the live rig's posture today, reproduced here on
purpose — the canvas is bound to `127.0.0.1:8000` (`agent-canvas/compose.yaml`), so this is loopback
only, and it is why every host tool has always been able to call it.

Same idempotency rule as `OH_SECRET_KEY`, and for a related reason: if the canvas has already minted a
key into `api-key.txt`, that value is adopted rather than replaced, so the pinned value and the one
already in play are the same string.

`conversation-mcp` is the sixth caller and runs inside docker, so it cannot read the host's `.env` at
call time the way the three host scripts do. It gets the value through its own stack `.env` as
`CANVAS_SESSION_KEY`, which is how every other secret reaches a stack here.

    python3 .canvasheader-provision.py            check the anchor, change nothing
    python3 .canvasheader-provision.py --apply    write, .bak-canvasheader beside the file changed
"""
import os
import subprocess
import sys

SLUG = "canvasheader"
ROOT = os.environ.get("RIG_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = os.path.join(ROOT, "devtools-stacks", "host-scripts", "oh-provision")
APPLY = "--apply" in sys.argv[1:]
GUARD = "LOCAL_BACKEND_API_KEY"

ANCHOR = '''  ' _ "$CANVAS_ENV" "$CANVAS_SECRET_FILE"
fi

'''

ADDITION = '''  ' _ "$CANVAS_ENV" "$CANVAS_SECRET_FILE"
fi

# The session key, in the same file and by the same rule. This is what stops a fresh host answering
# `401 {"detail":"Unauthorized"}` to every host tool — and it stops it by *pinning* the value rather
# than by distributing it: `entrypoint.sh:198` only mints a key and enforces it when this variable is
# blank, which is why the live rig, where it is set, has always answered unauthenticated. The canvas is
# published on 127.0.0.1:8000 only, so that is a loopback-local posture and not an open one.
#
# Adopted from the key the canvas already minted if there is one, so the pinned value and the value
# already in play are never two different strings.
CANVAS_API_KEY_FILE=/root/.openhands-canvas/agent-canvas/api-key.txt
if [ ! -d "$STACKS_DIR/agent-canvas" ]; then
  :
elif [ -f "$CANVAS_ENV" ] && grep -qE '^LOCAL_BACKEND_API_KEY=..*' "$CANVAS_ENV"; then
  echo "  [ok] LOCAL_BACKEND_API_KEY is already set — left alone"
else
  act "LOCAL_BACKEND_API_KEY into $CANVAS_ENV" bash -c '
    set -eu
    umask 077
    env_file=$1
    from_image=$2
    if [ -s "$from_image" ]; then
      key=$(tr -d "\\r\\n" < "$from_image")
    else
      key=$(openssl rand -hex 32 2>/dev/null) || key=$(head -c 32 /dev/urandom | od -An -tx1 | tr -d " \\n")
    fi
    [ -n "$key" ] || { echo "no source of randomness on this host"; exit 1; }
    [ -f "$env_file" ] || : > "$env_file"
    chmod 600 "$env_file"
    if grep -qE "^LOCAL_BACKEND_API_KEY=" "$env_file"; then
      tmp=$(mktemp) && grep -vE "^LOCAL_BACKEND_API_KEY=" "$env_file" > "$tmp" \\
        && cat "$tmp" > "$env_file" && rm -f "$tmp"
    fi
    printf "LOCAL_BACKEND_API_KEY=%s\\n" "$key" >> "$env_file"
  ' _ "$CANVAS_ENV" "$CANVAS_API_KEY_FILE"
fi

# `conversation-mcp` calls the canvas from inside docker and cannot read the file above at call time,
# so the same value is mirrored into its own stack `.env` — the route every other secret takes to a
# stack here. Written from the canvas's `.env` rather than generated again, so there is one key and not
# two, and only when the stack exists and does not already carry it.
MCP_ENV=$STACKS_DIR/conversation-mcp/.env
if [ -d "$STACKS_DIR/conversation-mcp" ] && [ -f "$CANVAS_ENV" ]; then
  if [ -f "$MCP_ENV" ] && grep -qE '^CANVAS_SESSION_KEY=..*' "$MCP_ENV"; then
    echo "  [ok] conversation-mcp already carries CANVAS_SESSION_KEY — left alone"
  else
    act "CANVAS_SESSION_KEY into $MCP_ENV" bash -c '
      set -eu
      umask 077
      canvas_env=$1
      mcp_env=$2
      key=$(sed -n "s/^LOCAL_BACKEND_API_KEY=//p" "$canvas_env" | head -1)
      [ -n "$key" ] || { echo "no LOCAL_BACKEND_API_KEY to mirror"; exit 1; }
      [ -f "$mcp_env" ] || : > "$mcp_env"
      chmod 600 "$mcp_env"
      if grep -qE "^CANVAS_SESSION_KEY=" "$mcp_env"; then
        tmp=$(mktemp) && grep -vE "^CANVAS_SESSION_KEY=" "$mcp_env" > "$tmp" \\
          && cat "$tmp" > "$mcp_env" && rm -f "$tmp"
      fi
      printf "CANVAS_SESSION_KEY=%s\\n" "$key" >> "$mcp_env"
    ' _ "$CANVAS_ENV" "$MCP_ENV"
  fi
fi

'''


def main():
    with open(TARGET, encoding="utf-8", newline="") as fh:
        before = fh.read()
    if GUARD in before:
        print("  oh-provision: already patched (%r present) — skipped" % GUARD)
        return 0
    found = before.count(ANCHOR)
    if found != 1:
        print("  [!!] anchor appears %d times, expected 1" % found)
        return 1
    line = before[:before.index(ANCHOR)].count("\n") + 1
    text = before.replace(ANCHOR, ADDITION, 1)
    print("  oh-provision: line %d, %d -> %d lines" % (line, ANCHOR.count("\n"),
                                                       ADDITION.count("\n")))
    proc = subprocess.run(["bash", "-n", "-"], input=text.encode(),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    if proc.returncode:
        print("  [!!] bash -n: %s" % proc.stdout.decode()[:400])
        return 1
    print("       bash -n ok")
    if not APPLY:
        print("       [ ? ] would write (%d -> %d bytes)" % (len(before), len(text)))
        return 0
    bak = TARGET + ".bak-" + SLUG
    if not os.path.exists(bak):
        with open(bak, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(before)
            fh.flush()
            os.fsync(fh.fileno())
    tmp = TARGET + ".tmp-" + SLUG
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, TARGET)
    print("       [ -> ] written, oh-provision.bak-%s kept" % SLUG)
    return 0


if __name__ == "__main__":
    sys.exit(main())
