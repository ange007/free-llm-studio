# ---- shared installer: identical in every rig/state-backup-<host>.py (assembled by rig/state-backup/build.sh; a test compares them)
import argparse
import ast
import hashlib
import io
import json
import os
import secrets
import shutil
import subprocess
import sys
import urllib.request


def md5_text(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def read_text(path):
    with io.open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def say(line=""):
    print(line)


class Ctx:
    """root is "" on a real host and a temp directory in tests: steps that need the real system skip themselves."""
    def __init__(self, root, apply):
        self.root, self.apply = root, apply

    @property
    def real_host(self):
        return self.root == ""

    def path(self, live):
        return self.root + live

    def run(self, argv, **kw):
        return subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, **kw)


def check_syntax(repo, text):
    if text.startswith("#!") and "python" in text.split("\n", 1)[0]:
        ast.parse(text)
    elif text.startswith("#!"):
        done = subprocess.run(["bash", "-n"], input=text, universal_newlines=True, stderr=subprocess.PIPE)
        if done.returncode != 0:
            sys.exit("%s: bash -n: %s" % (repo, done.stderr.strip()))
    elif repo.endswith(".toml"):
        try:
            import tomllib
        except ImportError:
            return
        tomllib.loads(text)


def write_file(real, text, mode):
    """One step: a temp file beside it, the FIRST backup kept, then replace. A new file has no backup."""
    os.makedirs(os.path.dirname(real), exist_ok=True)
    tmp = real + ".tmp-" + SLUG
    with io.open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    os.chmod(tmp, mode)
    backup = real + ".bak-" + SLUG
    if os.path.exists(real) and not os.path.exists(backup):
        shutil.copy2(real, backup)
    os.replace(tmp, real)


def file_state(ctx, repo, live, before, create_only):
    """("new"|"replace"|"already"|"drift", detail)"""
    real = ctx.path(live)
    want = md5_text(CONTENT[repo])
    if not os.path.exists(real):
        return "new", ""
    if create_only:
        return "already", "exists, kept as it is"
    have = md5_text(read_text(real))
    if have == want:
        return "already", "md5 " + have
    if before is not None and have == before:
        return "replace", "md5 %s as expected" % have
    return "drift", "md5 %s is neither the file this was written against (%s) nor the installed file (%s)" % (
        have, before or "absent", want)


def systemd(ctx, *cmds):
    if not ctx.real_host:
        return
    for cmd in cmds:
        done = ctx.run(cmd)
        say("%s: %s" % (" ".join(cmd), "ok" if done.returncode == 0 else "FAILED " + done.stdout.strip()))


def ensure_dirs(ctx):
    todo = [(d, m) for d, m in DIRS if not os.path.isdir(ctx.path(d))]
    return todo


def make_dirs(ctx, todo):
    for d, mode in todo:
        os.makedirs(ctx.path(d), exist_ok=True)
        os.chmod(ctx.path(d), mode)


def missing_packages(ctx):
    return [binary for binary, _pkg in PACKAGES if ctx.real_host and shutil.which(binary) is None]


def install_packages(ctx):
    pkgs = [pkg for binary, pkg in PACKAGES if shutil.which(binary) is None]
    if pkgs:
        say("apt-get install -y %s" % " ".join(pkgs))
        done = subprocess.run(["apt-get", "install", "-y"] + pkgs)
        if done.returncode != 0:
            sys.exit("apt-get failed: nothing else was changed after this point")


def python_ok(ctx):
    if sys.version_info < (3, 11):
        sys.exit("Python 3.11+ is required (tomllib); this host has %d.%d" % sys.version_info[:2])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default="", help="operate under this directory (tests); system steps are skipped")
    ap.add_argument("--apply", action="store_true", help="write (without it: only say what would happen)")
    ap.add_argument("--rollback", action="store_true", help="undo this install (with --apply)")
    args = ap.parse_args()
    ctx = Ctx(args.root, args.apply)
    python_ok(ctx)
    for live, md5 in REQUIRE:
        real = ctx.path(live)
        if ctx.real_host and (not os.path.exists(real) or md5_text(read_text(real)) != md5):
            sys.exit("precondition: %s must have md5 %s (the repo's, with --severity critical); nothing written" % (live, md5))
    if args.rollback:
        return rollback(ctx)
    for repo, expect in TO_MD5.items():
        if md5_text(CONTENT[repo]) != expect:
            sys.exit("%s: the embedded copy has md5 %s, not the repo's %s: rebuild this script" % (repo, md5_text(CONTENT[repo]), expect))
    pending, drift = [], []
    for repo, live, before, mode, create_only in FILES:
        state, detail = file_state(ctx, repo, live, before, create_only)
        say("%s: %s %s" % (ctx.path(live), {"new": "a new file", "replace": "will be replaced,", "already": "already installed,",
                                            "drift": "DRIFT"}[state], detail))
        if state == "drift":
            drift.append(ctx.path(live) + ": " + detail)
        elif state != "already":
            check_syntax(repo, CONTENT[repo])
            pending.append(("file", (repo, live, mode)))
    if drift:
        for line in drift:
            say("DRIFT " + line)
        say("nothing written: a drifted file belongs to someone else's unfinished change")
        return 1
    todo_dirs = ensure_dirs(ctx)
    if todo_dirs:
        pending.insert(0, ("dirs", todo_dirs))              # before any file, so a key directory is born 0700
    for step in STEPS:
        if ctx.real_host or not step.get("real_only"):
            if not step["done"](ctx):
                pending.append(("step", step))
    if ctx.real_host and missing_packages(ctx):
        pending.insert(0, ("packages", None))
    if not pending:
        say("already installed: every file, directory and step is in place, nothing to do")
        return 0
    if not args.apply:
        for kind, what in pending:
            say("would: " + {"step": lambda: what["label"], "file": lambda: "write " + what[1],
                             "dirs": lambda: "create " + ", ".join(d for d, _m in what),
                             "packages": lambda: "apt-get install " + ", ".join(p for b, p in PACKAGES)}[kind]())
        say("\n(nothing was written: add --apply)")
        return 0
    wrote_units = False
    for kind, what in pending:
        if kind == "packages":
            install_packages(ctx)
        elif kind == "dirs":
            make_dirs(ctx, what)
        elif kind == "file":
            repo, live, mode = what
            write_file(ctx.path(live), CONTENT[repo], mode)
            say("%s: written (first backup %s.bak-%s, if it existed)" % (ctx.path(live), ctx.path(live), SLUG))
            wrote_units = wrote_units or live.endswith((".service", ".timer"))
        elif kind == "step":
            if wrote_units and what.get("needs_units"):
                systemd(ctx, ("systemctl", "daemon-reload"))
                wrote_units = False
            say("step: " + what["label"])
            what["do"](ctx)
    if wrote_units:
        systemd(ctx, ("systemctl", "daemon-reload"))
    say(AFTER)
    return 0


def rollback(ctx):
    # the step undos run FIRST: `systemctl disable --now` needs the unit file it stops, and a deleted unit would stay loaded and running
    for step in reversed(STEPS):
        if step.get("undo") and (ctx.real_host or not step.get("real_only")):
            say("%s: %s" % ("undo" if ctx.apply else "would undo", step["label"]))
            if ctx.apply:
                step["undo"](ctx)
    for repo, live, before, _mode, create_only in FILES:
        real = ctx.path(live)
        backup = real + ".bak-" + SLUG
        if create_only:
            what = "kept (it may hold this host's credentials)"
        elif os.path.exists(backup):
            what = "restore the backup"
        elif os.path.exists(real) and md5_text(read_text(real)) == md5_text(CONTENT[repo]):
            what = "remove the file this script created"          # no backup: it was a new file (a replaced one always has a backup)
        else:
            what = "not this script's file: nothing to undo"
        say("%s: %s" % (real, what if ctx.apply else "would " + what))
        if ctx.apply and not create_only:
            if what == "restore the backup":
                shutil.copy2(backup, real)
            elif what.startswith("remove"):
                os.unlink(real)
    if ctx.apply:
        systemd(ctx, ("systemctl", "daemon-reload"))
        say("\nRolled back. Packages, directories, keys and repositories were left in place (they hold data); remove them by hand.")
    else:
        say("\n(nothing was changed: add --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
