# -*- coding: utf-8 -*-
"""Give bridge.py a real uk/en language switch, and carry the live Ukrainian text into it as the `uk`
side instead of leaving it stranded on disk with no route back into git.

Why (rig-bridge-2026-09-15-the-live-bridge-is-localized-and-the-repository-is-not.md)
---------------------------------------------------------------------------------------
Roughly 140 of this bridge's own nudge/warning/hand-off messages had been translated to Ukrainian
directly on this host (192.168.1.232, oh-telegram's bind-mounted `/opt/stacks/oh-telegram/bridge.py`)
and never carried back to git - real, deliberate translation work, just never committed. The owner's
decision: the repo's English stays the base language, but that Ukrainian work becomes the `uk` side of
a real language switch rather than being discarded. Every one of the 35 diverging call sites this pass
found (excluding one unrelated hunk - see below) is now wired through two dictionaries (MSG_EN/MSG_UK)
and a `tr(key, *args)` lookup, following the shape of `review-server`'s own uk/en system
(devtools-stacks/host-scripts/review-server) without touching or duplicating it - see bridge.py's own
"language" section for the full reasoning, including why the lookup is named `tr()` and not `t()`
(this file already uses the bare name `t` as an ordinary loop variable in a couple dozen places).

One hunk in the original 2026-09-15 diff was *not* folded in here: `unbind()`. Live's copy there is an
older, buggier version (a bare STATE pop) than what commit 651ec3b already carries in this repo (the
`forget_key()` fix for rig-bridge-40/64's tombstone race) - the opposite direction from every other
hunk, and not a translation difference at all. This install leaves that function exactly as it already
is on both sides; the repo's newer logic reaches live simply because this script replaces the whole
file with this repo's HEAD (which already has the fix).

Selection mechanism
--------------------
One global language (`STATE["lang"]`, set by the new `/lang uk`/`/lang en` command - no argument
reports the current choice, same shape as the existing `/backend` command), falling back to
`DEFAULT_LANG` when nobody has run `/lang` yet. `bridge.py` runs inside a container with no mount of
`/etc/rig.conf`, so `DEFAULT_LANG` reaches it the same indirect way every other rig.conf-derived value
already does for this file (`OH_BASE_URL`, `SK_MCP_URL`, ...): `rig-stack-env` fills it into
`oh-telegram/.env` from `/etc/rig.conf` (defaulting to "en" itself when rig.conf has no such key), and
`compose.yaml` passes it into the container as an environment variable. One lookup, no per-rig branch:
a fresh rig with nothing in its rig.conf gets "en"; this rig, whose rig.conf already carries
`DEFAULT_LANG=uk`, gets "uk" - through the exact same code path.

Deploy shape
------------
Three files on this host, LXC 109 / 192.168.1.232:

  bridge.py     bind-mounted (`./bridge.py:/app/bridge.py:ro` in compose.yaml, on purpose, so an edit
                does not need an image rebuild) - but `CMD ["python", "-u", "bridge.py"]` runs the file
                once at container start with no reload/watch of any kind, so the mount alone is not
                enough: the running process has to be told to reread it, which is what the
                `docker compose up -d` below is for.
  compose.yaml  gains one new environment line, `DEFAULT_LANG=${DEFAULT_LANG:-en}` - a compose-file
                change needs `docker compose up -d` (recreate), not just a restart, to take effect at
                all, which is the other reason this deploy ends in `up -d` rather than `restart`.
  .env          gains one new line, `DEFAULT_LANG=<value>`, derived here from this host's own
                `/etc/rig.conf` the same way `rig-stack-env`'s `rigconf.get("DEFAULT_LANG", "en")`
                would (that script is not installed on this host, so this duplicates just that one
                lookup rather than depending on it) - never hardcoded to "uk", so this same script
                would write "en" unchanged on a rig whose rig.conf has no such key.

Each file is staged next to this script and installed only after an expected-md5 check against what is
actually on disk (read now, not assumed), following `rig/.a-room-key-is-not-swept-in-its-first-minutes.py`
and `rig/.deploy-refuses-a-no-op.py`: a mismatch refuses rather than overwriting somebody else's
concurrent edit, and installing a staged file byte-identical to what is already live is reported as
already-installed, not re-applied.

Stage before running
---------------------
On 192.168.1.232, as root:
    /root/bridge.py.bridge-gets-a-real-language-switch       <- this repo's devtools-stacks/oh-telegram/bridge.py
    /root/compose.yaml.bridge-gets-a-real-language-switch    <- this repo's devtools-stacks/oh-telegram/compose.yaml
then:
    cd /opt/stacks/oh-telegram && python3 /root/<this script>.py
    docker compose up -d oh-telegram
"""
import ast
import hashlib
import io
import os
import shutil
import subprocess

SLUG = "bridge-gets-a-real-language-switch"
STACK_DIR = "/opt/stacks/oh-telegram"
RIG_CONF = "/etc/rig.conf"

FILE_TARGETS = (
    # (live path, staged path, expected pre-change md5, markers proving the staged file is this change)
    (os.path.join(STACK_DIR, "bridge.py"),
     "/root/bridge.py." + SLUG,
     "0a2ce9bd9f6bf855f3658daa74d20489",
     ("def tr(key, *args, **kwargs):",
      "MSG_EN = {",
      "MSG_UK = {",
      "def lang():",
      "def set_lang(value):",
      'if cmd == "/lang":',
      'DEFAULT_LANG = (os.environ.get("DEFAULT_LANG", "en") or "en").strip().lower()')),
    (os.path.join(STACK_DIR, "compose.yaml"),
     "/root/compose.yaml." + SLUG,
     "75dd17a4a9896302a4112a3337acb1ac",
     ("DEFAULT_LANG=${DEFAULT_LANG:-en}",)),
)


def rigconf_get(name, fallback=""):
    """The same precedence rig-stack-env's own fallback rigconf.get() uses: env first, then
    /etc/rig.conf, then the caller's fallback. Duplicated narrowly (one lookup) rather than importing
    rig-stack-env, which is not installed on this host (checked 2026-09-15: no
    /usr/local/bin/rig-stack-env, no /usr/local/lib/rigconf.py here)."""
    if os.environ.get(name):
        return os.environ[name]
    try:
        with io.open(RIG_CONF, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.split("#", 1)[0].strip()
                if line.startswith(name + "=") or line.startswith("export " + name + "="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return fallback


def install_file(path, staged, expected_md5, markers):
    text = io.open(staged, encoding="utf-8").read()
    if path.endswith(".py"):
        ast.parse(text)                            # refuse before touching anything, if it's Python

    missing = [m for m in markers if m not in text]
    if missing:
        raise SystemExit("REFUSING: staged %s is missing %r - wrong source" % (staged, missing))

    current = io.open(path, "rb").read()
    live_md5 = hashlib.md5(current).hexdigest()
    fresh = text.encode("utf-8")

    if hashlib.sha256(current).digest() == hashlib.sha256(fresh).digest():
        print("already installed: %s is byte-identical to the staged file (md5 %s)" % (path, live_md5))
        return False
    if live_md5 != expected_md5:
        raise SystemExit("REFUSING: live md5 of %s is %s, expected %s, and it is not the staged "
                         "content either - something else changed this file first"
                         % (path, live_md5, expected_md5))

    mode = os.stat(path).st_mode
    bak = path + ".bak-" + SLUG
    if not os.path.exists(bak):
        shutil.copyfile(path, bak)

    tmp = path + ".tmp-" + SLUG
    with io.open(tmp, "wb") as fh:
        fh.write(fresh)
    os.chmod(tmp, mode)
    os.replace(tmp, path)

    installed = io.open(path, "rb").read()
    if hashlib.sha256(installed).digest() != hashlib.sha256(fresh).digest():
        raise SystemExit("REFUSING to claim success: what is on disk is not what was staged")
    for marker in markers:
        if marker not in installed.decode("utf-8", "replace"):
            raise SystemExit("REFUSING to claim success: %r is not in the installed %s" % (marker, path))
    print("deployed %s (%d -> %d bytes), md5 %s -> %s, backup %s"
          % (path, len(current), len(installed), live_md5, hashlib.md5(installed).hexdigest(), bak))
    return True


def install_env_default_lang():
    """Add `DEFAULT_LANG=<value>` to oh-telegram/.env if it is not already there - never overwrite an
    operator's own value, the same "fill, don't replace" rule rig-stack-env's env_set() follows for
    every variable of this shape. `.env` carries live secrets, so this edits in place with the same
    atomic-tmp-file-plus-chmod discipline as install_file() rather than doing a full content/md5
    compare against a staged copy (a staged copy of a secrets file is not something this script should
    ever be handed)."""
    path = os.path.join(STACK_DIR, ".env")
    with io.open(path, encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()
    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("#") and stripped.split("=", 1)[0].strip() == "DEFAULT_LANG":
            print("already set: %s already has a DEFAULT_LANG line - leaving it alone" % path)
            return False

    value = rigconf_get("DEFAULT_LANG", "en")
    lines.append("# rig-bridge-2026-09-15: bridge.py's fallback language until an operator runs /lang "
                 "- from /etc/rig.conf's own DEFAULT_LANG, or \"en\" when rig.conf has none")
    lines.append("DEFAULT_LANG=%s" % value)

    mode = os.stat(path).st_mode
    tmp = path + ".tmp-" + SLUG
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    print("appended DEFAULT_LANG=%s to %s (from /etc/rig.conf)" % (value, path))
    return True


def main():
    changed = False
    for target in FILE_TARGETS:
        changed = install_file(*target) or changed
    changed = install_env_default_lang() or changed

    if not changed:
        print("nothing to do - all three targets already match what this script would install")
        return

    print("recreating oh-telegram so the new code and the new .env variable both take effect "
          "(a bind-mounted file does not reload itself; a new compose environment line needs "
          "`up -d`, not just a restart) ...")
    result = subprocess.run(["docker", "compose", "up", "-d", "oh-telegram"],
                            cwd=STACK_DIR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    print(result.stdout.decode("utf-8", "replace"))
    if result.returncode != 0:
        raise SystemExit("REFUSING to claim success: `docker compose up -d oh-telegram` exited %d"
                         % result.returncode)


if __name__ == "__main__":
    main()
