#!/usr/bin/env python3
"""Teach `bootstrap.sh` to write `APPHOST` into /etc/rig.conf, the last of rig-host-29's five.

`rig-host-29-a-fresh-rig-inherits-this-rigs-addresses.md` found `oh-verify-infra` sourcing
/etc/rig.conf correctly and then falling back to a literal:

    [ -r /etc/rig.conf ] && . /etc/rig.conf
    APPHOST=${APPHOST:-192.168.1.247}

`SK_MCP_URL` beside it is safe because `bootstrap.sh` *derives* it, so the fallback is dead code.
`APPHOST` was not one of the nine variables `rig_conf_stanza()` knows, so on any rig but this one the
fallback was live and the verification step SSH'd at somebody else's VM. `e0e9fe5` fixed the reading
half — the literal is gone and the check skips with a message when `APPHOST` is unset. This is the
writing half, which that pass could not make because `bootstrap.sh` was mid-edit by another agent.

`APPHOST` is the one variable in that file that names **another machine**, so unlike every other one it
cannot be computed from `hostname -I`. It is derived from whichever of this host's own facts already
names it, in order, and is **not written at all** when none does:

 1. `$APPHOST` exported before this run — the operator's own answer, like every other value here.
 2. `SK_SSH_HOST` in /opt/stacks/serverkit-mcp/.env. That is the same fact under the name the stack
    itself reads it by (`serverkit-mcp/compose.yaml:16`, `sk_tools.py:12`, `server.py:138`), and
    `oh-verify-infra`'s first check is literally `ssh -i /opt/stacks/serverkit-mcp/id_sk root@$APPHOST`
    — the host that key is authorised on. Confirmed present on the live rig (LXC 109) 2026-09-13.
 3. the server of a network-mounted projects root. On a rig where the application host exports the tree
    — which is the whole reason `APP_HOST_PROJECTS_ROOT` exists — the NFS/CIFS source names it. A local
    or bind-mounted root names nothing and falls through. (On this rig's own 109 it does fall through:
    /mnt/mega is a bind of the hypervisor's mount, not an NFS client mount.)

When all three are silent the line is **not written and the reason is printed**, rather than written
empty. An empty `APPHOST=` would satisfy the "variable is absent" test for ever, so the next run that
*did* find an answer would append a second assignment of the same name — and sh takes the last one.
That is exactly the defect `rig-stack-env` records as its own ("a variable that is present but empty is
a fill case, so an emptied value got a second line rather than a replaced one"), and this file's rule is
append-only. Not writing it costs nothing: `oh-verify-infra` already skips its first check, out loud,
when `APPHOST` is unset.

Idempotent: guarded on `RIG_APPHOST=`, which exists only after the patch. `bash -n` on the patched text
before anything is written; `bootstrap.sh.bak-apphost` kept beside the file.

    python3 rig/.apphost-stanza.py            # dry run
    python3 rig/.apphost-stanza.py --apply
"""

import os
import subprocess
import sys

SLUG = "apphost"
ROOT = os.environ.get("RIG_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = os.path.join(ROOT, "bootstrap.sh")
APPLY = "--apply" in sys.argv[1:]
GUARD = "RIG_APPHOST="

# --- edit 1: the stanza itself, inserted ahead of DEFAULT_LANG ------------------------------------
A1 = '''    DEFAULT_LANG)
'''
B1 = '''    APPHOST)
        echo "# The application host: the second machine, the one the code this rig works on actually runs"
        echo "# on. It is the only address here that names a machine other than this one, so it is the only"
        echo "# one that cannot be computed from \\`hostname -I\\` — it is read from whatever on this host"
        echo "# already names it (an exported APPHOST, then SK_SSH_HOST in serverkit-mcp's .env, then the"
        echo "# server of a network-mounted projects root) and left out entirely when nothing does."
        echo "#"
        echo "# \\`oh-verify-infra\\`'s first check is the only thing that reads it: \\`ssh -i"
        echo "# /opt/stacks/serverkit-mcp/id_sk root@\\$APPHOST\\` — the host that forced-command key is"
        echo "# authorised on, which is why SK_SSH_HOST is the same fact under another name. With no value"
        echo "# here that check skips and says so; with a *guessed* value it silently tests another rig's"
        echo "# machine, which is what rig-host-29 was filed for."
        echo "APPHOST=$RIG_APPHOST" ;;
    DEFAULT_LANG)
'''

# --- edit 2: the derivation, beside the other RIG_* values ----------------------------------------
A2 = '''RIG_WEBSEARCH_MCP_URL="${WEBSEARCH_MCP_URL:-http://$RIG_HOST_ADDR:8937/mcp}"
'''
B2 = '''RIG_WEBSEARCH_MCP_URL="${WEBSEARCH_MCP_URL:-http://$RIG_HOST_ADDR:8937/mcp}"
# The application host is another machine, so there is nothing on this one to compute it from. Each
# source below is a fact this host already holds; none of them is another rig's address, and when they
# are all silent the answer is empty rather than a guess. See the APPHOST stanza above for why.
rig_apphost_derive() {
    [ -n "${APPHOST:-}" ] && { printf '%s' "$APPHOST"; return 0; }
    # serverkit-mcp's own .env: SK_SSH_HOST is the host its forced-command key is authorised on, which
    # is precisely what oh-verify-infra dials. Present on a provisioned host (oh-provision step 5c).
    if [ -r /opt/stacks/serverkit-mcp/.env ]; then
        _sk="$(sed -n 's/^[[:space:]]*SK_SSH_HOST=//p' /opt/stacks/serverkit-mcp/.env \\
               | tail -1 | tr -d '\\042\\047\\r')"
        [ -n "$_sk" ] && { printf '%s' "$_sk"; return 0; }
    fi
    # A projects root served over the network names its server in the mount source. That server is the
    # application host on any rig where the application host exports the tree, which is the case
    # APP_HOST_PROJECTS_ROOT exists for. A local or bind mount names nothing.
    _src="$(findmnt -nro SOURCE,FSTYPE -T "$RIG_ROOT" 2>/dev/null | tail -1)"
    case "$_src" in
        *\\ nfs|*\\ nfs4|*\\ cifs)
            _h="${_src%% *}"; _h="${_h#//}"; _h="${_h%%:*}"; _h="${_h%%/*}"
            [ -n "$_h" ] && { printf '%s' "$_h"; return 0; } ;;
    esac
    printf ''
}
RIG_APPHOST="$(rig_apphost_derive)"
'''

# --- edit 3: the variable list, and the one case that is not written ------------------------------
A3 = '''for v in PROJECTS_ROOT KIT_DIR WORKSPACE_ROOT APP_HOST_PROJECTS_ROOT LITELLM_URL CANVAS_LANES SK_MCP_URL WEBSEARCH_MCP_URL DEFAULT_LANG; do
    if [ -f /etc/rig.conf ] && grep -qE "^[[:space:]]*(export[[:space:]]+)?$v=" /etc/rig.conf; then
        continue
    fi
'''
B3 = '''for v in PROJECTS_ROOT KIT_DIR WORKSPACE_ROOT APP_HOST_PROJECTS_ROOT LITELLM_URL CANVAS_LANES SK_MCP_URL WEBSEARCH_MCP_URL APPHOST DEFAULT_LANG; do
    if [ -f /etc/rig.conf ] && grep -qE "^[[:space:]]*(export[[:space:]]+)?$v=" /etc/rig.conf; then
        continue
    fi
    # The one variable that names another machine, when nothing on this host names it. Writing an empty
    # line here would satisfy the "absent" test above for ever, so the next run that *did* find an
    # answer would append a second assignment of the same name and sh would take the last — the exact
    # duplicate-line defect rig-stack-env records against itself. Say it instead.
    if [ "$v" = APPHOST ] && [ -z "$RIG_APPHOST" ]; then
        say "/etc/rig.conf: APPHOST not written — nothing on this host names the application host yet."
        say "  it is the machine serverkit-mcp's id_sk is authorised on, and oh-verify-infra skips its"
        say "  first check until it is set. Export APPHOST=<ip> before this run, or put SK_SSH_HOST in"
        say "  /opt/stacks/serverkit-mcp/.env (oh-provision step 5c names it) and run this again."
        continue
    fi
'''

EDITS = [("the APPHOST stanza", A1, B1),
         ("the derivation", A2, B2),
         ("the variable list", A3, B3)]


def main():
    with open(TARGET, encoding="utf-8", newline="") as fh:
        before = fh.read()
    if GUARD in before:
        print("  bootstrap.sh: already patched (%r present) -- skipped" % GUARD)
        return 0

    text = before
    for what, anchor, addition in EDITS:
        found = text.count(anchor)
        if found != 1:
            print("  [!!] anchor for %s appears %d times, expected 1" % (what, found))
            return 1
        line = text[:text.index(anchor)].count("\n") + 1
        text = text.replace(anchor, addition, 1)
        print("  bootstrap.sh: %s at line %d, +%d lines"
              % (what, line, addition.count("\n") - anchor.count("\n")))

    proc = subprocess.run(["bash", "-n", "-"], input=text.encode(),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    if proc.returncode:
        print("  [!!] bash -n: %s" % proc.stdout.decode()[:600])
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
    print("       [ -> ] written, bootstrap.sh.bak-%s kept" % SLUG)
    return 0


if __name__ == "__main__":
    sys.exit(main())
