"""`gitstore` - a git store a crash left broken is moved back to its last whole commit by the tool that writes it, never by a person.

2026-11-02: serv1 stopped uncleanly while the gateway's `litellm-snapshot` was committing (/etc/litellm/.git on LXC 104, 19:15:40 EET): five object
files were left empty and HEAD named a commit whose object was one of them. Every later snapshot died on `fatal: could not parse HEAD` until the
operator moved master back to the reflog's last whole commit by hand. A store the rig writes on a host repairs itself instead, the same way:

    damaged(repo)   -> why the store cannot be written ("" when it can): HEAD unreadable, its commit or tree unreadable, or an empty object file
    repair(repo)    -> keeps a tarball of `.git`, removes the empty object files (they hold nothing), moves the branch HEAD names back to the newest
                       commit of its reflog that is whole (the commit, its tree and every blob read back: `git archive`), rebuilds the index from it
                       and says so in one line. The working files are never touched: the next commit of the writer records them as they are.

Standard library only and no import-time side effects, so the same file is imported by bare name on a host without rigcore (the gateway:
/usr/local/lib/free-llm/gitstore.py, beside the core's notify.py) and run before its writer as `python3 gitstore.py repair <repo>`
(`litellm-snapshot.service`'s drop-in `20-git-store-repair.conf`). Exit 0: whole or repaired; 1: damaged and no whole commit found (the unit fails
and its failure hook tells a person); 2: usage.
"""
import os
import subprocess
import sys
import tarfile
import time

try:                                                              # rigcore on the devtools host; the same single file by name on the gateway
    import rigcore.common.filestore as _fs
except ImportError:                                               # pragma: no cover - a host with only the bare-name helpers
    import filestore as _fs

KEEP_DIR = "/var/backups/git-store-repair"     # where the tarball of a repaired `.git` is kept (`GIT_STORE_KEEP` overrides)


def _store_git(repo, *args, run=subprocess.run):
    done = run(["git", "-C", repo] + list(args), capture_output=True, text=True, timeout=120)
    return done.returncode, (done.stdout or "").strip(), (done.stderr or "").strip()


def empty_objects(repo):
    """Loose object files of zero bytes: what a crash in the middle of a write leaves. They hold nothing to keep."""
    root = os.path.join(repo, ".git", "objects")
    out = []
    for folder in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        if len(folder) != 2:
            continue
        for name in sorted(os.listdir(os.path.join(root, folder))):
            path = os.path.join(root, folder, name)
            if os.path.isfile(path) and os.path.getsize(path) == 0:
                out.append(path)
    return out


def damaged(repo, run=subprocess.run):
    """Why the store at `repo` cannot take its writer's next commit, "" when it can (or when `repo` is no git store: nothing to say)."""
    if not os.path.isdir(os.path.join(repo, ".git")):
        return ""
    empty = empty_objects(repo)
    if empty:
        return "%d empty object file(s), e.g. %s" % (len(empty), os.path.relpath(empty[0], repo))
    code, _out, err = _store_git(repo, "rev-parse", "--verify", "-q", "HEAD^{commit}", run=run)
    if code:
        return "HEAD does not name a readable commit (%s)" % (err.splitlines() or ["no answer"])[-1][:160]
    code, _out, err = _store_git(repo, "cat-file", "-e", "HEAD^{tree}", run=run)
    if code:
        return "the tree of HEAD is unreadable (%s)" % (err.splitlines() or ["no answer"])[-1][:160]
    return ""


def head_ref(repo):
    """The branch `.git/HEAD` names (`refs/heads/master`); a HEAD the crash emptied names the only branch the reflog knows, else `refs/heads/master`."""
    try:
        with open(os.path.join(repo, ".git", "HEAD"), encoding="utf-8", errors="replace") as handle:
            text = handle.read().strip()
    except OSError:
        text = ""
    if text.startswith("ref: "):
        return text[5:].strip()
    heads = os.path.join(repo, ".git", "logs", "refs", "heads")
    names = sorted(os.listdir(heads)) if os.path.isdir(heads) else []
    return "refs/heads/" + (names[0] if len(names) == 1 else "master")


def reflog_commits(repo, ref):
    """The commits the reflogs of `ref` and of HEAD name, newest first, each once. Read from the files: git itself may not parse a broken store."""
    seen, out = set(), []
    for log in (os.path.join(repo, ".git", "logs", *ref.split("/")), os.path.join(repo, ".git", "logs", "HEAD")):
        try:
            with open(log, encoding="utf-8", errors="replace") as handle:
                lines = handle.read().splitlines()
        except OSError:
            continue
        for line in reversed(lines):
            parts = line.split(" ")
            for sha in parts[1:2] + parts[0:1]:                 # the entry's new value, then the one it replaced
                if len(sha) == 40 and sha.strip("0") and sha not in seen:
                    seen.add(sha)
                    out.append(sha)
    return out


def whole(repo, sha, run=subprocess.run):
    """True when commit `sha`, its tree and every blob of it read back (`git archive` reads them all)."""
    code, _out, _err = _store_git(repo, "cat-file", "commit", sha, run=run)
    if code:
        return False
    done = run(["git", "-C", repo, "archive", "--format=tar", sha], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
    return done.returncode == 0


def keep_tarball(repo, keep_dir=None, now=None):
    """A tarball of `repo/.git` in `keep_dir`; its path."""
    keep_dir = keep_dir or os.environ.get("GIT_STORE_KEEP") or KEEP_DIR
    os.makedirs(keep_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(time.time() if now is None else now))
    name = os.path.basename(os.path.abspath(repo).rstrip("/")) or "repo"
    path = os.path.join(keep_dir, "%s-git-before-repair-%s.tgz" % (name, stamp))
    with tarfile.open(path, "w:gz") as tar:
        tar.add(os.path.join(repo, ".git"), arcname=".git")
    return path


def repair(repo, keep_dir=None, log=print, run=subprocess.run):
    """`(ok, line)`: the store at `repo` whole (nothing done), or repaired to its last whole commit, or not repairable (`ok` False). One line is
    logged for anything but a whole store."""
    why = damaged(repo, run=run)
    if not why:
        return True, ""
    kept = keep_tarball(repo, keep_dir)
    for path in empty_objects(repo):
        os.remove(path)
    ref = head_ref(repo)
    _fs.atomic_write(os.path.join(repo, ".git", "HEAD"), "ref: %s\n" % ref)              # a HEAD the crash emptied names its branch again (git reads nothing without it)
    good = next((sha for sha in reflog_commits(repo, ref) if whole(repo, sha, run=run)), "")
    if not good:
        line = "gitstore: %s is broken (%s) and its reflog names no whole commit - no ref moved (empty objects removed); .git kept in %s" % (repo, why, kept)
        log(line)
        return False, line
    for step in (("update-ref", ref, good), ("reset", "-q")):                            # `reset` (mixed): the index from the commit, the files as they are
        code, _out, err = _store_git(repo, *step, run=run)
        if code:
            line = "gitstore: %s: `git %s` failed while moving %s back to %s: %s; .git kept in %s" % (repo, step[0], ref, good[:12], err[-200:], kept)
            log(line)
            return False, line
    line = "gitstore: %s was broken (%s): %s moved back to its last whole commit %s, the working files untouched; .git kept in %s" % (
        repo, why, ref, good[:12], kept)
    log(line)
    return True, line


def gitstore_cli(argv):
    if len(argv) != 2 or argv[0] != "repair":
        print("usage: gitstore.py repair <repo>", file=sys.stderr)
        return 2
    ok, _line = repair(argv[1])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(gitstore_cli(sys.argv[1:]))
