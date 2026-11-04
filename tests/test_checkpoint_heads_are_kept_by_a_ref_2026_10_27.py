"""rig-bridge-2026-10-27-a-rooms-checkpoint-commits-are-kept-by-no-ref.

A checkpoint head the rig records, and the head a round reset throws away, were named only by a goal record: `git gc` could delete them (three rooms
on 2026-10-27, one with a whole implementation). Now each is kept as `refs/rig/checkpoint/<cid>/<n>`; the burned-stage notes name the newest one the
branch does not hold; the refs go when the room's task is merged. Real git in a scratch repository; the canvas shell is a local `sh`."""
import os
import subprocess

from rigcore.common import checkpointref as C
from rigcore.common import handover_note
from rigcore.common.basebranch import subprocess_runner
from rigcore.gate import rounds

CID = "3c978745-aaaa-bbbb-cccc-0123456789ab"
HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.join(HERE, "..", "devtools-stacks", "rig-core", "rigcore")


def git(root, *args):
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@l", "-C", str(root)] + list(args), capture_output=True, text=True, check=True)
    return done.stdout.strip()


def commit(root, name):
    (root / name).write_text(name, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", name)
    return git(root, "rev-parse", "HEAD")


def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    return commit(tmp_path, "base.txt")


def refs(root):
    return git(root, "for-each-ref", "--format=%(refname) %(objectname)", "refs/rig/checkpoint/").splitlines()


def test_a_head_is_kept_under_a_numbered_ref_once(tmp_path):
    repo(tmp_path)
    run = subprocess_runner(str(tmp_path))
    first = commit(tmp_path, "a.txt")
    second = commit(tmp_path, "b.txt")
    assert C.keep_head(run, CID, first) == "refs/rig/checkpoint/%s/1" % CID
    assert C.keep_head(run, CID, second[:12]) == "refs/rig/checkpoint/%s/2" % CID, "a short sha is resolved"
    assert C.keep_head(run, CID, first) == "refs/rig/checkpoint/%s/1" % CID, "the same commit is never kept twice"
    assert refs(tmp_path) == ["refs/rig/checkpoint/%s/1 %s" % (CID, first), "refs/rig/checkpoint/%s/2 %s" % (CID, second)]
    assert C.newest(run, CID) == second
    assert C.keep_head(run, CID, "not-a-sha") == "" and C.keep_head(run, "../x", first) == "", "a bad sha or room id makes no ref"


def test_a_kept_commit_survives_gc_when_nothing_else_names_it(tmp_path):
    base = repo(tmp_path)
    run = subprocess_runner(str(tmp_path))
    lost = commit(tmp_path, "work.txt")
    C.keep_head(run, CID, lost)
    git(tmp_path, "reset", "-q", "--hard", base)
    git(tmp_path, "reflog", "expire", "--expire=now", "--all")
    git(tmp_path, "gc", "-q", "--prune=now")
    assert git(tmp_path, "cat-file", "-t", lost) == "commit"


def test_the_round_guard_keeps_the_head_it_throws_away(tmp_path, monkeypatch):
    repo(tmp_path)
    head = commit(tmp_path, "round2.txt")

    def shell(path, body):
        done = subprocess.run(["sh", "-c", body["command"]], capture_output=True, text=True)
        return {"stdout": done.stdout}
    monkeypatch.setattr(rounds._canvas, "oh_post", shell)
    monkeypatch.setattr(rounds._config, "CANVAS_PROJECT_ROOT", str(tmp_path.parent))
    assert rounds._keep_checkpoint(CID, tmp_path.name, head) == "refs/rig/checkpoint/%s/1" % CID
    assert refs(tmp_path) == ["refs/rig/checkpoint/%s/1 %s" % (CID, head)]


def test_burned_sections_name_the_newest_head_the_branch_does_not_hold(tmp_path):
    base = repo(tmp_path)
    run = subprocess_runner(str(tmp_path))
    git(tmp_path, "checkout", "-q", "-b", "task/burned")
    on_branch = commit(tmp_path, "plan.txt")
    git(tmp_path, "checkout", "-q", "-b", "scratch", base)
    off = commit(tmp_path, "implementation.txt")
    git(tmp_path, "checkout", "-q", "main")
    C.keep_head(run, CID, off)
    C.keep_head(run, CID, on_branch)
    assert C.off_branch(run, CID, "task/burned") == off, "the head on the branch is skipped, the lost one is named"
    note = handover_note.burned_sections("t-1-s2", "task/burned", {"ahead": 1}, [], CID, off)
    assert off[:12] in note and "refs/rig/checkpoint/%s/" % CID in note and "git show" in note
    only = handover_note.burned_sections("t-1-s2", "", None, [], CID, off)
    assert off[:12] in only, "even a room with no branch left its head"
    assert handover_note.burned_sections("t-1-s2", "", None, [], "", "") == ""


def test_the_refs_of_a_room_go_when_its_task_is_merged(tmp_path):
    repo(tmp_path)
    run = subprocess_runner(str(tmp_path))
    other = "9d9d9d9d-aaaa-bbbb-cccc-0123456789ab"
    C.keep_head(run, CID, commit(tmp_path, "a.txt"))
    C.keep_head(run, CID, commit(tmp_path, "b.txt"))
    C.keep_head(run, other, commit(tmp_path, "c.txt"))
    assert C.drop_checkpoints(run, CID) == 2
    assert C.checkpoints_held(run, CID) == [] and len(C.checkpoints_held(run, other)) == 1, "only the merged room's refs go"
    for name in ("merge/finish.py", "merge/conflicts.py"):                  # both merge paths call it, after the branch head is archived
        text = open(os.path.join(CORE, name), encoding="utf-8").read()
        assert "_checkpointref.drop_checkpoints(" in text, name
    assert "_checkpointref.keep_head(" in open(os.path.join(CORE, "git.py"), encoding="utf-8").read(), "a recorded checkpoint is kept"
