"""`rigcore.common.checkpointref` - a room's checkpoint commits are kept by a ref (rig-bridge-2026-10-27-a-rooms-checkpoint-commits-are-kept-by-no-ref).

A checkpoint the rig records (`git.checkpoint_commit`) and the head a round reset throws away (`gate.rounds.round_regression_check`) are commits
only a goal record names: `git gc` may delete them and nothing tells the next room they exist. Each is kept as `refs/rig/checkpoint/<cid>/<n>`
(the room's full id, a running number from 1; the same commit is never kept twice), next to the room's `refs/rig/best/<cid>`.

Removal: the refs of a room go when its task is done - `drop` is called by the merge once the branch head is archived as `refs/rig/merged/...`
(`merge.finish`, and the resolver's patch in `merge.conflicts`), so they do not pile up. A room whose task is never merged keeps them: that is
the point.

Every function takes `run(args) -> (exit code, stdout)` for git in the project's repository (`basebranch.subprocess_runner`, or `canvas_runner`)."""
import re
import shlex

PREFIX = "refs/rig/checkpoint"
_SHA = re.compile(r"^[0-9a-f]{40}$")
_CID = re.compile(r"^[0-9A-Za-z][0-9A-Za-z-]{7,63}$")


def _ref_dir(cid):
    cid = str(cid or "")
    return "%s/%s" % (PREFIX, cid) if _CID.match(cid) else ""


def checkpoints_held(run, cid):
    """The room's checkpoint refs as `[(n, sha)]`, lowest number first; [] for none or when git cannot say."""
    base = _ref_dir(cid)
    if not base:
        return []
    code, out = run(["for-each-ref", "--format=%(refname) %(objectname)", base + "/"])
    found = []
    for line in (out or "").splitlines() if code == 0 else []:
        name, _, sha = line.partition(" ")
        tail = name[len(base) + 1:]
        if tail.isdigit() and _SHA.match(sha.strip()):
            found.append((int(tail), sha.strip()))
    return sorted(found)


def keep_head(run, cid, sha):
    """Keep `sha` under the room's next checkpoint ref. Returns the ref name, "" when it could not be made; a commit already held answers its ref."""
    base = _ref_dir(cid)
    if not base or not re.fullmatch(r"[0-9a-f]{7,40}", str(sha or "")):
        return ""
    code, full = run(["rev-parse", "--verify", "--quiet", str(sha) + "^{commit}"])
    full = (full or "").strip()
    if code != 0 or not _SHA.match(full):
        return ""
    have = checkpoints_held(run, cid)
    for n, held_sha in have:
        if held_sha == full:
            return "%s/%d" % (base, n)
    ref = "%s/%d" % (base, (have[-1][0] if have else 0) + 1)
    code, _out = run(["update-ref", ref, full])
    return ref if code == 0 else ""


def newest(run, cid):
    """The commit of the room's highest-numbered checkpoint ref, "" for none."""
    have = checkpoints_held(run, cid)
    return have[-1][1] if have else ""


def off_branch(run, cid, branch):
    """The newest checkpoint head the branch does not contain (work a burned room did that its branch lost), "" for none."""
    for _n, sha in reversed(checkpoints_held(run, cid)):
        code, _out = run(["merge-base", "--is-ancestor", sha, str(branch)])
        if code == 1:
            return sha
    return ""


def drop_checkpoints(run, cid):
    """Remove all of the room's checkpoint refs (its task is done). Returns how many went."""
    gone = 0
    base = _ref_dir(cid)
    for n, _sha in checkpoints_held(run, cid):
        code, _out = run(["update-ref", "-d", "%s/%d" % (base, n)])
        gone += 1 if code == 0 else 0
    return gone


def canvas_runner(root, post, timeout=60):
    """`run(args)` for git in `root` through the canvas container's shell (`post` is `canvas.oh_post`); the exit code is read from a marker line."""
    def run(args):
        out = post("/bash/execute_bash_command",
                   {"command": "git -C %s %s 2>/dev/null; echo \"RIGRC:$?\"" % (shlex.quote(root), " ".join(shlex.quote(a) for a in args)),
                    "timeout": timeout}) or {}
        text = str(out.get("stdout") or "")
        body, _, tail = text.rpartition("RIGRC:")
        return (int(tail.strip()) if tail.strip().isdigit() else None), body
    return run


__all__ = ["PREFIX", "canvas_runner", "checkpoints_held", "drop_checkpoints", "keep_head", "newest", "off_branch"]
