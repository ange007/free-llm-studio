"""A room's preview does not depend on the room's worktree (rig 2026-10-18: 24bb6d41's tree was gone, sk-run said "worktree id
matches 0 trees", the preview stayed `refused` for good and auto-merge, which needs "the demo builds at this head", never ran).

sk-run: `preview <project> <40-hex sha>` checks the head out into a disposable detached tree (.worktrees/pv-<sha12>/<leaf>), serves
it, and removes it with the stack. The shell functions are cut out of sk-run and run under bash against a real git repository.
rigcore.preview: when serve_for refuses for a missing tree, the same build is asked again by head and the stack it names is kept.
"""
import os
import subprocess
import sys
import textwrap

import pytest

import conftest  # noqa: F401
import skrun_src

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SK_RUN = os.path.join(REPO_ROOT, "devtools-stacks", "app-host-scripts", "sk-run")
LINUX = pytest.mark.skipif(sys.platform.startswith("win"), reason="runs the sk-run shell functions under bash on Linux")


def _functions():
    text = skrun_src.lib("stacks")
    return text[text.index('PV_TREE_MARK=".sk-preview-tree"'):text.index("# Everything a stack created by `new-app`")]


def _git(cwd, *args):
    return subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def host(tmp_path):
    proj = tmp_path / "projects" / "pie-js"
    proj.mkdir(parents=True)
    _git(proj, "init", "-q", "-b", "main")
    (proj / "f").write_text("one")
    _git(proj, "add", "f")
    _git(proj, "commit", "-q", "-m", "one")
    _git(proj, "checkout", "-q", "-b", "task/x")
    (proj / "f").write_text("two")
    _git(proj, "commit", "-q", "-am", "two")
    sha = _git(proj, "rev-parse", "HEAD")
    _git(proj, "checkout", "-q", "main")
    (tmp_path / "stacks").mkdir()
    return tmp_path, proj, sha


def _run(tmp, body):
    script = textwrap.dedent("""
        set -u
        STACKS=%s; PROJECTS=%s; WT_ROOT=$PROJECTS/.worktrees
        log() { :; }
        %s
        %s
    """) % (tmp / "stacks", tmp / "projects", _functions(), body)
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True)


@LINUX
def test_the_branch_head_is_checked_out_into_a_disposable_tree_and_removed_again(host):
    tmp, proj, sha = host
    out = _run(tmp, 'preview_branch_tree "%s" %s' % (proj, sha))
    tree = out.stdout.strip()
    assert out.returncode == 0 and tree == "%s/projects/.worktrees/pv-%s/pie-js" % (tmp, sha[:12]), out.stderr
    assert open(os.path.join(tree, "f")).read() == "two", "the branch head's files, not main's"
    assert _run(tmp, 'preview_tree_remove "%s"' % tree).returncode == 0
    assert not os.path.exists(os.path.dirname(tree))
    assert "pv-%s" % sha[:12] not in _git(proj, "worktree", "list")


@LINUX
def test_only_a_full_sha_of_a_commit_that_exists_is_accepted(host):
    tmp, proj, sha = host
    for bad in (sha[:12], "task/x", "0" * 40, "../etc"):
        out = _run(tmp, 'preview_branch_tree "%s" "%s"' % (proj, bad))
        assert out.returncode == 1 and not out.stdout.strip(), bad


@LINUX
def test_removal_touches_nothing_but_a_disposable_tree(host):
    tmp, proj, _sha = host
    real = tmp / "projects" / ".worktrees" / "24bb6d41-7b60" / "pie-js"
    real.mkdir(parents=True)
    (real / "keep").write_text("x")
    assert _run(tmp, 'preview_tree_remove "%s"' % real).returncode == 0
    assert (real / "keep").exists(), "a room's own tree is never this function's to remove"


@LINUX
def test_the_sweep_removes_an_unclaimed_old_tree_and_keeps_one_a_stack_names(host):
    tmp, proj, sha = host
    other = _git(proj, "rev-parse", "main")
    for s in (sha, other):
        assert _run(tmp, 'preview_branch_tree "%s" %s' % (proj, s)).returncode == 0
    keep = tmp / "projects" / ".worktrees" / ("pv-" + sha[:12])
    drop = tmp / "projects" / ".worktrees" / ("pv-" + other[:12])
    stack = tmp / "stacks" / "pie-js-pv-pvabcdef"
    stack.mkdir()
    (stack / ".sk-preview-tree").write_text(str(keep / "pie-js") + "\n")
    # a tree younger than ten minutes is never swept (its stack may be about to be written)
    assert _run(tmp, "preview_trees_sweep").returncode == 0 and keep.exists() and drop.exists()
    old = 1_000_000_000
    for d in (keep, drop):
        os.utime(d, (old, old))
    assert _run(tmp, "preview_trees_sweep").returncode == 0
    assert keep.exists() and not drop.exists()


def test_the_preview_verb_uses_the_branch_tree_and_records_it_on_the_stack():
    text = skrun_src.text()
    assert 'preview_branch_tree "$PREVIEW_CANON" "$pv_sha"' in text and 'preview_branch_sha "$PREVIEW_CANON" "$pv_key"' in text
    assert 'echo "$PV_DISPOSABLE" > "$STACKS/$name/$PV_TREE_MARK"' in text
    assert 'preview_tree_remove "$(cat "$where/$PV_TREE_MARK"' in text and "preview_trees_sweep\n" in text


HEAD = "c16b71e216fa08aca7a5f7dc0c281e805476e758"


def _wire(bridge, replies):
    import rigcore.preview as m
    store = {"preview": {"project": "components/pie-js", "state": "wanted", "stack": "pie-js-pv-24bb6d41", "tree": "24bb6d41-7b60-4c04",
                         "head": HEAD}}
    calls = []
    m._records.card_load = lambda cid: store
    m._make_room = lambda cid, pv: False
    m.card_refresh = lambda cid: None
    m._notify.card_note = lambda *a, **k: None

    def fake_set(cid, state, extra=None, drop=()):
        for k in drop:
            store["preview"].pop(k, None)
        store["preview"].update(dict(extra or {}, state=state))

    def fake_call(tool, args, timeout=0):
        calls.append(dict(args))
        return replies.pop(0)

    m._preview_set = fake_set
    m._serverkit.sk_call = fake_call
    return store, calls


def test_a_gone_tree_is_built_again_from_the_head_and_the_new_stack_is_kept(bridge):
    denied = {"output": "DENIED: worktree id '24bb6d41-7b60-4c04' matches 0 trees - be exact", "exit_code": 2}
    built = {"output": "PREVIEW: components/pie-js from /x/.worktrees/pv-c16b71e216fa/pie-js, as the temporary stack pie-js-pv-pvc16b71\n"
                       "URL: http://10.0.0.5:8401\nEXPIRES: 2099-01-01T00:00:00Z\n", "exit_code": 0}
    store, calls = _wire(bridge, [denied, built])
    bridge.module.card_build_preview("cid")
    assert [c.get("ref") for c in calls] == ["24bb6d41-7b60-4c04", HEAD]
    assert store["preview"]["state"] == "up" and store["preview"]["stack"] == "pie-js-pv-pvc16b71"


def test_a_refusal_that_is_not_about_the_tree_is_not_retried_by_head(bridge):
    capped = {"output": "DENIED: some other reason", "exit_code": 2}
    store, calls = _wire(bridge, [capped])
    bridge.module.card_build_preview("cid")
    assert len(calls) == 1 and store["preview"]["state"] == "refused"


def test_a_stack_that_already_exists_for_this_head_is_replaced_not_refused(bridge):
    denied = {"output": "DENIED: worktree id 'x' matches 0 trees - be exact", "exit_code": 2}
    exists = {"output": "DENIED: stack 'pie-js-pv-pvc16b71' already exists", "exit_code": 2}
    built = {"output": "PREVIEW: p from /t, as the temporary stack pie-js-pv-pvc16b71\nURL: http://10.0.0.5:8408\nEXPIRES: 2099-01-01T00:00:00Z\n",
             "exit_code": 0}
    store, calls = _wire(bridge, [denied, exists, {"output": "removed"}, built])
    bridge.module.card_build_preview("cid")
    assert calls[2] == {"name": "pie-js-pv-pvc16b71"}, "the named stack is removed before the head is built again"
    assert store["preview"]["state"] == "up" and store["preview"]["stack"] == "pie-js-pv-pvc16b71"


def test_the_card_keeps_an_up_preview_of_the_same_head_whatever_its_stack_is_called(bridge):
    m = bridge.module
    cid = "24bb6d41-7b60-4c04-a247-03216dad8387"
    store = {"preview": {"state": "up", "stack": "pie-js-pv-pvc16b71", "head": HEAD, "urls": ["http://x"], "expires": "2099-01-01T00:00:00Z"}}
    m.save_goal(cid, {"branch": "task/x", "projects": ["components/pie-js"]})
    m.branch_head = lambda c, p: HEAD
    m.preview_plan = lambda row, projects, head: {"project": "components/pie-js", "head": head, "state": "wanted", "stack": "pie-js-pv-24bb6d41"}
    m.card_load = lambda c: store
    m.conv_target = lambda c: (m.ROOM_CHAT, 1)
    m.say_kb = lambda *a, **k: {}
    m.card_facts = lambda *a, **k: {}
    m.card_actions = lambda *a, **k: []
    m.card_update = lambda c, change: change(store)
    m.send_card(cid, "automerge", "x", None)
    assert store["preview"]["state"] == "up" and store["preview"]["stack"] == "pie-js-pv-pvc16b71"


def test_a_head_that_is_not_a_full_sha_is_never_sent_as_a_ref(bridge):
    denied = {"output": "DENIED: worktree id 'x' matches 0 trees - be exact", "exit_code": 2}
    store, calls = _wire(bridge, [denied])
    store["preview"]["head"] = "c16b71e"
    bridge.module.card_build_preview("cid")
    assert len(calls) == 1 and store["preview"]["state"] == "refused"


@LINUX
def test_a_branch_name_resolves_to_its_head_so_any_branch_can_be_previewed(host):
    # 2026-11-08: with no preview by branch name, an agent replaced pie-js-demo with a stack serving its spike tree.
    tmp, proj, sha = host
    out = _run(tmp, 'preview_branch_sha "%s" task/x' % proj)
    assert out.returncode == 0 and out.stdout.strip() == sha, out.stderr
    for bad in ("nope", "../etc", "-x", "task/../main", ""):
        out = _run(tmp, 'preview_branch_sha "%s" "%s"' % (proj, bad))
        assert out.returncode != 0 and not out.stdout.strip(), bad
