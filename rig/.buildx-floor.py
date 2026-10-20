#!/usr/bin/env python3
"""Pin a working `docker buildx` into `bootstrap.sh`'s prerequisites, because Debian trixie's own is 0.13.1.

Measured tonight on a throwaway LXC (120, `free-rig-proof-buildx`, destroyed after this was proven),
built the same way `oh-provision`'s own task file records for 110/113 — `pct create` from
`local:vztmpl/debian-13-standard_13.1-2_amd64.tar.zst`, unprivileged, `nesting=1,keyctl=1`, DHCP:

    apt-get install docker.io docker-buildx docker-compose      # the OS's own trio
    docker buildx version   ->  github.com/docker/buildx 0.13.1+ds1 0.13.1+ds1-3

Adding Docker's official apt repo *alongside* that (`docker-ce docker-ce-cli containerd.io
docker-buildx-plugin docker-compose-plugin` — the path this rig's other hosts were built by, per
`log.md`'s own mentions of `docker-ce`/`containerd.io`) does not silently upgrade the plugin. It fails at
the dpkg layer, verbatim:

    dpkg: error processing archive .../docker-buildx-plugin_0.37.1.deb (--unpack):
     trying to overwrite '/usr/libexec/docker/cli-plugins/docker-buildx', which is also in package
     docker-buildx (0.13.1+ds1-3)

Neither package declares `Conflicts:`/`Replaces:` against the other's name, so whichever one is already
on disk wins and the *other* one's unpack is simply refused — `apt-get install -f` leaves the engine
itself upgraded (docker-ce, containerd.io) but the plugin exactly where it was. Once any current `docker
compose` ends up the one actually answering (extracted the real `docker-compose-plugin` 5.5.1 out of its
cached `.deb` to force the question), it enforces its own floor and refuses to build, reproduced
character for character:

    compose build requires buildx 0.17.0 or later

Three (of this rig's eight) stacks build from a `Dockerfile` — `oh-telegram`, `serverkit-mcp`,
`websearch-mcp` — and none of them come up on a fresh host until this is fixed by hand, which is not a
fresh install "working out of the box".

The fix does not touch apt or dpkg, so there is nothing to purge, hold, or conflict a second time:
`docker`'s own plugin search order was checked directly rather than assumed (drop a marker plugin in each
candidate directory and see which one `docker buildx version` reports) —
`/usr/local/lib/docker/cli-plugins` outranks `/usr/libexec/docker/cli-plugins`, where both the OS
package and Docker's own `.deb` want to put their copy. A pinned, checksummed static binary
(`docker/buildx` release, not a distro package) goes into the directory that wins, and is left alone
entirely once a `docker buildx version` already clears the floor — including a future Debian point
release that ships one, or a host where the official `docker-buildx-plugin` did install cleanly because
the OS package was never on it to begin with.

Idempotent the same way this rig's other `rig/.*.py` scripts are: the guard (`BUILDX_MIN=`) is checked
before the anchor, so a second run against an already-patched `bootstrap.sh` is a no-op, and the step
`bootstrap.sh` gains is itself a no-op on a host that already clears the floor — no network call, no
file touched, on every run after the first fix.

    python3 .buildx-floor.py            check the anchor, change nothing
    python3 .buildx-floor.py --apply    write, bootstrap.sh.bak-buildxfloor kept beside the file changed
"""
import os
import subprocess
import sys

SLUG = "buildxfloor"
ROOT = os.environ.get("RIG_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = os.path.join(ROOT, "bootstrap.sh")
APPLY = "--apply" in sys.argv[1:]
GUARD = "BUILDX_MIN="

ANCHOR = '''[ "$missing" = 1 ] && exit 1

echo
echo "== 1. Host scripts -> $BIN"
'''

ADDITION = '''[ "$missing" = 1 ] && exit 1

echo
echo "== 0b. docker buildx >= 0.17.0"

# Debian 13 (trixie) ships its own `docker-buildx` package at 0.13.1, installed into
# /usr/libexec/docker/cli-plugins/docker-buildx -- the *last* directory the docker CLI searches for a
# plugin. Docker's own apt repo's `docker-compose-plugin` Recommends `docker-buildx-plugin`, and neither
# package declares Conflicts/Replaces against the Debian one with the same file path, so installing it
# on a host that already carries the OS packages fails the dpkg unpack ("trying to overwrite ... which
# is also in package docker-buildx") and the old 0.13.1 plugin is what `docker buildx` keeps resolving
# to, regardless of which repo docker itself came from. Once any current `docker compose` ends up the
# one actually running, it enforces its own floor, and three of this rig's eight stacks build from a
# Dockerfile: "compose build requires buildx 0.17.0 or later". Reproduced verbatim on a throwaway LXC,
# 2026-09-12.
#
# The fix does not touch apt/dpkg, so there is nothing to purge or hold: /usr/local/lib/docker/cli-plugins
# outranks /usr/libexec/docker/cli-plugins in the docker CLI's own plugin search order (checked directly,
# not assumed). A pinned, checksummed static binary goes there instead of a package.
BUILDX_MIN=0.17.0
BUILDX_PIN=0.37.1
BUILDX_DIR=/usr/local/lib/docker/cli-plugins
BUILDX_BIN="$BUILDX_DIR/docker-buildx"

buildx_ver() {   # the bare X.Y.Z docker buildx itself reports right now, or empty if none answers
    docker buildx version 2>/dev/null | grep -oE '[0-9]+\\.[0-9]+\\.[0-9]+' | head -1
}
ver_ge() {       # ver_ge A B -> true if A >= B, both plain X.Y.Z
    [ "$1" = "$2" ] && return 0
    [ "$(printf '%s\\n%s\\n' "$1" "$2" | sort -V | tail -1)" = "$1" ]
}

bx_current="$(buildx_ver)"
if [ -n "$bx_current" ] && ver_ge "$bx_current" "$BUILDX_MIN"; then
    say "buildx $bx_current >= $BUILDX_MIN -- fine as is"
else
    bad "buildx is ${bx_current:-absent}, need >= $BUILDX_MIN"
    todo "pin buildx $BUILDX_PIN into $BUILDX_BIN (outranks the OS package's plugin dir)"
    if [ "$APPLY" = 1 ]; then
        case "$(uname -m)" in
            x86_64)  bx_arch=amd64;  bx_sha=9447199cdb435f25880548343c128a4b6650e8891ee598905d8d29d39a8e359b ;;
            aarch64) bx_arch=arm64;  bx_sha=e5cc9fe3bbff5cbc91230981f7860e06076110730a2db997082652199042a1f2 ;;
            *) bx_arch="" ;;
        esac
        if [ -z "$bx_arch" ]; then
            bad "no pinned buildx build for $(uname -m) -- install docker-buildx-plugin >= $BUILDX_MIN by hand"
        else
            bx_url="https://github.com/docker/buildx/releases/download/v$BUILDX_PIN/buildx-v$BUILDX_PIN.linux-$bx_arch"
            bx_tmp="$(mktemp)"
            if curl -fsSL "$bx_url" -o "$bx_tmp"; then
                bx_got="$(sha256sum "$bx_tmp" | cut -d' ' -f1)"
                if [ "$bx_got" = "$bx_sha" ]; then
                    mkdir -p "$BUILDX_DIR"
                    install -m 0755 "$bx_tmp" "$BUILDX_BIN"
                    say "installed: buildx $(buildx_ver) at $BUILDX_BIN"
                else
                    bad "checksum mismatch for $bx_url ($bx_got) -- not installed"
                fi
            else
                bad "could not fetch $bx_url"
            fi
            rm -f "$bx_tmp"
        fi
    fi
fi

echo
echo "== 1. Host scripts -> $BIN"
'''


def main():
    with open(TARGET, encoding="utf-8", newline="") as fh:
        before = fh.read()
    if GUARD in before:
        print("  bootstrap.sh: already patched (%r present) -- skipped" % GUARD)
        return 0
    found = before.count(ANCHOR)
    if found != 1:
        print("  [!!] anchor appears %d times, expected 1" % found)
        return 1
    line = before[:before.index(ANCHOR)].count("\n") + 1
    text = before.replace(ANCHOR, ADDITION, 1)
    print("  bootstrap.sh: line %d, %d -> %d lines" % (line, ANCHOR.count("\n"),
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
    print("       [ -> ] written, bootstrap.sh.bak-%s kept" % SLUG)
    return 0


if __name__ == "__main__":
    sys.exit(main())
