#!/usr/bin/env python3
"""Stop `bootstrap.sh` from writing `DEFAULT_LANG=uk` into `/etc/rig.conf` unconditionally.

`rig-i18n-28` closed the read side of this setting on 2026-09-12/13: `DEFAULT_LANG` now has real
readers (`system-suffix.md`'s rendering via `oh-suffix-patch.py`, the panel-dispatch brief, the
settings panel). The write side was left alone on purpose while `bootstrap.sh` was held by another
agent (`rig-host-29`) - this patch is that write side, now that the file is free.

`rig_conf_stanza()`'s `DEFAULT_LANG` case (`bootstrap.sh:248-251`) is the one variable in the whole
function with no override path - every other case reads an already-computed `RIG_*` value that itself
honours an environment override (`RIG_LITELLM_URL="${LITELLM_URL:-...}"`, `RIG_SK_MCP_URL=...`, and so
on), while `DEFAULT_LANG` was a bare literal, `echo "DEFAULT_LANG=uk"`. A fresh rig therefore always
inherited Ukrainian regardless of who was provisioning it or in what language - measured live on LXC 122,
a genuinely fresh rig on a different network, still writing `DEFAULT_LANG=uk` to `/etc/rig.conf` with
nobody having chosen it.

This patch does two things, idempotently:

1. Adds `RIG_DEFAULT_LANG="${DEFAULT_LANG:-}"` next to the other `RIG_*` derivations, same shape as
   every sibling variable: an environment override first, and a fallback - here, empty rather than a
   specific language, because there is nothing on a bare host to derive a language from the way an IP
   address can derive a URL.
2. Changes the stanza's `echo "DEFAULT_LANG=uk"` to `echo "DEFAULT_LANG=$RIG_DEFAULT_LANG"`, so a
   provisioner who exports `DEFAULT_LANG=uk` (or any other value) before running `bootstrap.sh` still
   gets that value written, and a provisioner who exports nothing gets an empty line - which every
   downstream reader fixed this task already treats as "mirror the user's language only", not as an
   error.

Anchored on exact text, not line numbers - each anchor must occur exactly once in the target or nothing
is written. `bash -n` validates the result before it replaces the file. `.bak-<slug>` sits beside the
changed file, and the write is `os.replace` after `fsync`.

    python3 rig/bootstrap-default-lang-empty.py [bootstrap.sh-path]

Defaults to `bootstrap.sh` at the repository root (this file's own parent's parent), since bootstrap.sh
is not copied anywhere else - the mirror's own copy is what a fresh host runs.
"""
import io
import os
import subprocess
import sys

SLUG = "bootstrap-default-lang-empty"

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_BOOTSTRAP = os.path.join(os.path.dirname(HERE), "bootstrap.sh")

# --------------------------------------------------------------------------- 1. RIG_DEFAULT_LANG derivation

DERIVE_ANCHOR = (
    'RIG_WEBSEARCH_MCP_URL="${WEBSEARCH_MCP_URL:-http://$RIG_HOST_ADDR:8937/mcp}"\n'
    "# The application host is another machine, so there is nothing on this one to compute it from. Each"
)
DERIVE_NEW = (
    'RIG_WEBSEARCH_MCP_URL="${WEBSEARCH_MCP_URL:-http://$RIG_HOST_ADDR:8937/mcp}"\n'
    "# The one setting here with nothing to derive from the host itself - an operator's own language\n"
    '# choice. Empty by default (rig-i18n-28): a fresh rig mirrors the requester\'s language rather than\n'
    "# inheriting whoever happened to write this script. Export DEFAULT_LANG before this run to pin one.\n"
    'RIG_DEFAULT_LANG="${DEFAULT_LANG:-}"\n'
    "# The application host is another machine, so there is nothing on this one to compute it from. Each"
)
DERIVE_MARK = 'RIG_DEFAULT_LANG="${DEFAULT_LANG:-}"'

# --------------------------------------------------------------------------- 2. the stanza's write

STANZA_OLD = '        echo "DEFAULT_LANG=uk" ;;'
STANZA_NEW = '        echo "DEFAULT_LANG=$RIG_DEFAULT_LANG" ;;'
STANZA_MARK = 'echo "DEFAULT_LANG=$RIG_DEFAULT_LANG"'


def validate_syntax(path_for_message, body):
    """`bash -n` only - each of the two edits is checked independently, and neither one alone is
    expected to reach the fully-patched end state (the derivation line and the stanza's use of it
    are two separate anchors), so this does not also assert the final text here."""
    proc = subprocess.run(
        ["bash", "-n", "/dev/stdin"],
        input=body.encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if proc.returncode != 0:
        return "bash -n on the patched body failed: %s" % proc.stdout.decode("utf-8", "replace").strip()
    return ""


def validate_final(path_for_message, body):
    """Run after both edits: `bash -n` plus the actual claim of this patch - no bare `uk` literal and
    the derivation the stanza now depends on is present."""
    problem = validate_syntax(path_for_message, body)
    if problem:
        return problem
    if 'DEFAULT_LANG=uk"' in body:
        return "the unconditional uk literal survived the edit"
    if DERIVE_MARK not in body:
        return "stanza uses $RIG_DEFAULT_LANG but the derivation line is missing"
    return ""


def install_text(path, old, new, mark, validate=None):
    """One anchored replacement in a text file. `mark` present already means "nothing to do"."""
    try:
        body = io.open(path, encoding="utf-8").read()
    except OSError as error:
        print("  [!!] %s: %s" % (path, error))
        return False
    if mark in body:
        print("  [ok] %s: already installed (%s)" % (path, mark.splitlines()[0][:60]))
        return True
    found = body.count(old)
    if found != 1:
        print("  [!!] %s: %d places matching the anchor, wanted exactly 1" % (path, found))
        print("       anchor: %s" % old.splitlines()[0][:80])
        return False
    new_body = body.replace(old, new, 1)
    if validate:
        problem = validate(path, new_body)
        if problem:
            print("  [!!] %s: refused - %s" % (path, problem))
            return False
    keep = path + ".bak-" + SLUG
    if not os.path.exists(keep):
        with io.open(keep, "w", encoding="utf-8", newline="") as handle:
            handle.write(body)
    temporary = path + ".tmp-" + SLUG
    with io.open(temporary, "w", encoding="utf-8", newline="") as handle:
        handle.write(new_body)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        mode = os.stat(path).st_mode & 0o7777
    except OSError:
        mode = None
    os.replace(temporary, path)
    if mode is not None:
        try:
            os.chmod(path, mode)
        except OSError:
            pass
    print("  [->] %s: patched, backup at %s" % (path, keep))
    return True


def patch_bootstrap(path):
    ok1 = install_text(path, DERIVE_ANCHOR, DERIVE_NEW, DERIVE_MARK, validate=validate_syntax)
    if not ok1:
        return False
    ok2 = install_text(path, STANZA_OLD, STANZA_NEW, STANZA_MARK, validate=validate_final)
    return ok2


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_BOOTSTRAP
    print("bootstrap.sh: %s" % path)
    ok = patch_bootstrap(path)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
