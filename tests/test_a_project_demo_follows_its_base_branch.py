"""A project's demo stack follows its base branch (sk-run follow-demos / rebuild-demo).

Measured 2026-10-11: pie-js-demo was 10 h old after 8 merges into the project's base branch; nothing but a
person's `up` ever rebuilt a compose demo. The shell functions are cut out of sk-run and run under bash against
a scratch /opt/stacks-shaped tree with a stub `docker` and a real git repository.
"""
import json
import os
import re
import subprocess
import sys
import textwrap

import pytest

import skrun_src

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SK_RUN = os.path.join(REPO_ROOT, "devtools-stacks", "app-host-scripts", "sk-run")

pytestmark = pytest.mark.skipif(sys.platform.startswith("win"), reason="runs the sk-run shell functions under bash on Linux")


def _functions():
    text = skrun_src.lib("stacks")
    start = text.index('DEMO_FOLLOW_MIN="${DEMO_FOLLOW_MIN:-10}"')
    return text[start:]


@pytest.fixture
def host(tmp_path):
    stacks, projects, bindir = tmp_path / "stacks", tmp_path / "projects", tmp_path / "bin"
    for d in (stacks, projects, bindir):
        d.mkdir()
    log = tmp_path / "docker.log"
    (bindir / "docker").write_text('#!/bin/sh\necho "docker $PWD $*" >> %s\n[ -f %s ] && exit 1\nexit 0\n'
                                   % (log, tmp_path / "docker-fails"))
    (bindir / "docker").chmod(0o755)
    # sk-demo.py render and rig-notify, both accepted; what each was called with is logged
    (bindir / "python3").write_text('#!/bin/sh\necho "python3 ctx=${SK_DEMO_CONTEXT:-} $*" >> %s\nexit 0\n' % (tmp_path / "python3.log"))
    (bindir / "rig-notify").write_text("")
    (bindir / "python3").chmod(0o755)
    return tmp_path


def _git(cwd, *args):
    subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", *args], cwd=cwd, check=True,
                   capture_output=True)


def _project(host, name, commit=True):
    proj = host / "projects" / name
    proj.mkdir()
    _git(proj, "init", "-q", "-b", "main")
    if commit:
        (proj / "f").write_text("1")
        _git(proj, "add", "f")
        _git(proj, "commit", "-q", "-m", "one")
    return proj


def _stack(host, name, proj, *, expires=False):
    d = host / "stacks" / name
    d.mkdir()
    (d / ".sk-demo").write_text("%s/compose.demo.yaml\n%s\n" % (proj, proj))
    (d / ".sk-port").write_text("8400\n")
    if expires:
        (d / ".sk-expires").write_text("1\n")
    return d


def _run(host, body, minutes=10):
    script = textwrap.dedent("""
        set -u
        STACKS=%s; PROJECTS=%s; MAX_SECONDS=60; DEMO_FOLLOW_MIN=%d
        PATH=%s:$PATH; RIG_NOTIFY=%s/rig-notify
        log() { :; }
        deny() { echo "DENIED: $1" >&2; exit 2; }
        heavy_guard() { [ ! -f %s ] || deny "busy"; }
        %s
        %s
    """) % (host / "stacks", host / "projects", minutes, host / "bin", host / "bin", host / "busy", _functions(), body)
    out = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)
    return out.returncode, out.stdout + out.stderr


def _builds(host):
    p = host / "docker.log"
    return len([l for l in p.read_text().splitlines() if " up -d --build" in l]) if p.exists() else 0


def test_a_moved_base_branch_rebuilds_once_and_records_the_head(host):
    proj = _project(host, "pie-js")
    d = _stack(host, "pie-js-demo", proj)
    rc, out = _run(host, "demo_follow_one pie-js-demo")
    assert rc == 0 and "rebuild=pie-js-demo" in out and "result=pie-js-demo rc=0" in out, out
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=proj, capture_output=True, text=True).stdout.strip()
    assert (d / ".sk-built-head").read_text().strip() == head
    assert _builds(host) == 1
    # nothing moved: cheap, no build
    rc, out = _run(host, "demo_follow_one pie-js-demo")
    assert "current=pie-js-demo" in out and _builds(host) == 1, out


def test_a_second_merge_inside_the_window_is_coalesced(host):
    proj = _project(host, "pie-js")
    _stack(host, "pie-js-demo", proj)
    _run(host, "demo_follow_one pie-js-demo")
    (proj / "f").write_text("2")
    _git(proj, "commit", "-q", "-am", "two")
    rc, out = _run(host, "demo_follow_one pie-js-demo")
    assert "coalesced=pie-js-demo" in out and _builds(host) == 1, out
    # the window is over: the next tick follows the newer head
    rc, out = _run(host, "demo_follow_one pie-js-demo", minutes=0)
    assert "result=pie-js-demo rc=0" in out and _builds(host) == 2, out


def test_a_failed_build_is_not_retried_for_the_same_head(host):
    proj = _project(host, "pie-js")
    d = _stack(host, "pie-js-demo", proj)
    (host / "docker-fails").write_text("")
    rc, out = _run(host, "demo_follow_one pie-js-demo", minutes=0)
    assert "rc=1" in out and not (d / ".sk-built-head").exists(), out
    rc, out = _run(host, "demo_follow_one pie-js-demo", minutes=0)
    assert "build-failed-for-head" in out and _builds(host) == 1, out


def test_a_busy_host_defers_without_marking_the_head_failed(host):
    proj = _project(host, "pie-js")
    d = _stack(host, "pie-js-demo", proj)
    (host / "busy").write_text("")
    rc, out = _run(host, "demo_follow_one pie-js-demo")
    assert "rc=2" in out and not (d / ".sk-follow-failed").exists() and not (d / ".sk-follow-at").exists(), out


def test_only_a_project_demo_stack_is_ever_followed(host):
    proj = _project(host, "pie-js")
    _stack(host, "pie-js-pv-abc12345", proj, expires=True)          # a preview: has a lifetime
    _stack(host, "kontrl", proj)                                      # not named <project>-demo
    wt = host / "projects" / ".worktrees" / "k"
    wt.mkdir(parents=True)
    _stack(host, "room-demo", wt)                                     # built from a room's tree
    (host / "stacks" / "vicus").mkdir()                               # an app stack: no .sk-demo
    rc, out = _run(host, 'for s in pie-js-pv-abc12345 kontrl room-demo vicus; do demo_followable "$s" && echo "FOLLOWED $s"; done; true')
    assert "FOLLOWED" not in out, out
    assert _builds(host) == 0


# --- the build context is the committed head, and a failed build is told once (2026-10-12) -----------------
# pie-js-demo failed for hours: `npm ci` on a stale, git-ignored package-lock.json from the main tree.

def _dirty_project(host, name):
    proj = _project(host, name)
    (proj / ".gitignore").write_text("package-lock.json\nbuild/\n")
    _git(proj, "add", ".gitignore")
    _git(proj, "commit", "-q", "-m", "ignore")
    (proj / "package-lock.json").write_text("{stale}")        # ignored
    (proj / "untracked.txt").write_text("x")                   # untracked
    (proj / "f").write_text("edited, not committed")           # modified
    return proj


def _head(proj):
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=proj, capture_output=True, text=True).stdout.strip()


def test_the_build_context_holds_only_committed_files(host):
    proj = _dirty_project(host, "pie-js")
    _stack(host, "pie-js-demo", proj)
    rc, out = _run(host, 'demo_make_context pie-js-demo %s %s' % (proj, _head(proj)))
    assert rc == 0, out
    ctx = host / "stacks" / "pie-js-demo" / "context"
    files = sorted(p.name for p in ctx.rglob("*") if p.is_file())
    assert files == [".gitignore", "f"], files
    assert (ctx / "f").read_text() == "1"                      # the commit, not the edited working file


def test_a_rebuild_renders_against_the_clean_context_and_builds_from_it(host):
    proj = _dirty_project(host, "pie-js")
    d = _stack(host, "pie-js-demo", proj)
    rc, out = _run(host, "demo_follow_one pie-js-demo")
    assert "result=pie-js-demo rc=0" in out, out
    log = (host / "python3.log").read_text()
    assert "ctx=%s/context " % d in log and " render pie-js-demo " in log, log
    assert not (d / "context" / "package-lock.json").exists()
    assert (d / ".sk-built-head").read_text().strip() == _head(proj)


def test_a_failed_build_sends_one_notice_and_folds_repeats(host):
    proj = _project(host, "pie-js")
    d = _stack(host, "pie-js-demo", proj)
    (host / "docker-fails").write_text("")

    def notices():
        p = host / "python3.log"
        return len([l for l in p.read_text().splitlines() if "rig-notify" in l]) if p.exists() else 0

    rc, out = _run(host, "demo_follow_one pie-js-demo", minutes=0)
    assert "rc=1" in out and notices() == 1, out
    line = [l for l in (host / "python3.log").read_text().splitlines() if "rig-notify" in l][0]
    assert "demo-build-failed:pie-js-demo:" in line and _head(proj)[:12] in line, line
    # the person's explicit retry for the same failed head builds again, and says nothing more
    rc, out = _run(host, "demo_follow_one pie-js-demo retry")
    assert "rc=1" in out and _builds(host) == 2 and notices() == 1, out
    # a new head that fails too is a new notice
    (proj / "f").write_text("2")
    _git(proj, "commit", "-q", "-am", "two")
    rc, out = _run(host, "demo_follow_one pie-js-demo", minutes=0)
    assert "rc=1" in out and notices() == 2, out
    # a build that works clears it: the next failure is told again
    (host / "docker-fails").unlink()
    _run(host, "demo_follow_one pie-js-demo retry")
    assert not (d / ".sk-notified-head").exists()


def test_rebuild_demo_retries_a_failed_head_the_timer_skips(host):
    proj = _project(host, "pie-js")
    _stack(host, "pie-js-demo", proj)
    (host / "docker-fails").write_text("")
    _run(host, "demo_follow_one pie-js-demo", minutes=0)
    rc, out = _run(host, "demo_follow_one pie-js-demo", minutes=0)
    assert "build-failed-for-head" in out and _builds(host) == 1, out
    (host / "docker-fails").unlink()
    rc, out = _run(host, "demo_follow_one pie-js-demo retry")        # what `rebuild-demo <stack>` passes
    assert "result=pie-js-demo rc=0" in out and _builds(host) == 2, out


def test_sk_demo_render_points_compose_at_the_clean_context(tmp_path, monkeypatch):
    import importlib.machinery
    import importlib.util
    path = os.path.join(REPO_ROOT, "devtools-stacks", "app-host-scripts", "sk-demo.py")
    spec = importlib.util.spec_from_loader("sk_demo_ctx", importlib.machinery.SourceFileLoader("sk_demo_ctx", path))
    skdemo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(skdemo)
    proj, ctx, stacks = tmp_path / "proj", tmp_path / "ctx", tmp_path / "stacks"
    for d in (proj, ctx, stacks / "p-demo"):
        d.mkdir(parents=True)
    demo = "services:\n  web:\n    build:\n      context: .\n    ports:\n      - '8080:80'\n"
    (proj / "compose.demo.yaml").write_text(demo)
    monkeypatch.setattr(skdemo, "STACKS", str(stacks))
    monkeypatch.setattr(skdemo, "PROJECTS", str(tmp_path))
    monkeypatch.setenv("SK_DEMO_CONTEXT", str(ctx))
    with pytest.raises(skdemo.Refused):                        # not committed in the head: refused, not built from the tree
        skdemo.cmd_render("p-demo", str(proj), 8400)
    (ctx / "compose.demo.yaml").write_text(demo)
    skdemo.cmd_render("p-demo", str(proj), 8400)
    inc = (stacks / "p-demo" / "docker-compose.yml").read_text()
    assert "project_directory: %s" % json.dumps(str(ctx)) in inc and str(ctx / "compose.demo.yaml") in inc, inc
