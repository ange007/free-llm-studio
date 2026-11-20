"""The nightly carry (`host-scripts/rig-nightly-carry` on the app host) and CT 109's side of it (`rig-nightly-tests carry-recv`): the bundle step's command, the
unfiled -> proposal mapping, the clear only after a push, the tip the nightly prefers. Offline: real git on throw-away repositories, no ssh (the transport is
a stub that answers like CT 109's forced command), no host."""
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess

import conftest
import pytest

import rigcore.common.i18n  # noqa: F401 - rigcore comes from the repo, never (first) from a clone the carry imports it from and deletes
import rigcore.common.taskfile  # noqa: F401

HOST_SCRIPTS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts")
CARRY = os.path.join(HOST_SCRIPTS, "rig-nightly-carry")
TESTS = os.path.join(HOST_SCRIPTS, "rig-nightly-tests")
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=future", "-c", "safe.directory=*"]
ENTRY = {"project": "free-llm-studio", "night": "2026-11-21", "commit": "b" * 40,
         "fields": {"title": "a test that passed before fails: tests/test_a.py::test_one", "acceptance": "the id passes", "severity": "major",
                    "goal": "body\n\n<!-- nightly-file:free-llm-studio:tests/test_a.py -->",
                    "fields": {"priority": "high", "source": "agent", "files": ["tests/test_a.py"], "check": "rig/slot-test <slot> tests/test_a.py",
                               "evidence": ["nightly full run 2026-11-21 on bbbbbbbbb: 1 test failed"]}}}
OTHER = json.loads(json.dumps(ENTRY))
OTHER["fields"]["title"] = "a test that passed before fails: tests/test_b.py::test_two"
OTHER["fields"]["goal"] = "body\n\n<!-- nightly-file:free-llm-studio:tests/test_b.py -->"


def load(path, name):
    loader = importlib.machinery.SourceFileLoader(name, path)
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(mod)
    return mod


RECV = load(TESTS, "rig_nightly_tests_carry_t")
SEND = load(CARRY, "rig_nightly_carry_t")


def git(*args, cwd=None):
    return subprocess.run(GIT + list(args), cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def server(tmp_path):
    """A bare repository with a `future` (the filing tool, rigcore, an empty proposals folder) and an `installed` one commit behind it."""
    seed = tmp_path / "seed"
    os.makedirs(seed / "rig")
    shutil.copy(os.path.join(conftest.REPO_ROOT, "rig", "nightly-file-unfiled"), seed / "rig" / "nightly-file-unfiled")
    shutil.copytree(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core"), seed / "devtools-stacks" / "rig-core", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    os.makedirs(seed / "docs" / "TASKS" / "proposed")
    (seed / "docs" / "TASKS" / "proposed" / ".keep").write_text("")
    git("init", "-q", cwd=seed)
    git("add", "-A", cwd=seed)
    git("commit", "-q", "-m", "seed", cwd=seed)
    (seed / "later.txt").write_text("x")
    git("add", "-A", cwd=seed)
    git("commit", "-q", "-m", "later", cwd=seed)
    bare = tmp_path / "server.git"
    git("clone", "-q", "--bare", str(seed), str(bare))
    git("--git-dir", str(bare), "branch", "-f", "installed", "future~1")
    return str(bare)


@pytest.fixture
def kit(tmp_path, server):
    """CT 109's kit checkout: it holds `installed` (what a ship carried) and nothing of the carry yet."""
    path = tmp_path / "kit"
    git("init", "-q", str(path))
    git("fetch", "-q", server, "+refs/heads/installed:refs/heads/installed", cwd=path)
    return str(path)


class Door:
    """CT 109's forced command as the sender sees it, over a fake ssh: answers the four verbs through the real receiver functions and records the verbs."""

    def __init__(self, kit, unfiled, server=None):
        self.kit, self.unfiled, self.server, self.verbs, self.at_clear = kit, list(unfiled), server, [], None

    def __call__(self, argv, cwd=None, stdin=None, timeout=300):
        if argv[0] != "ssh":
            return subprocess.run(argv, cwd=cwd, stdin=stdin if stdin is not None else subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
        verb = argv[-1]
        self.verbs.append(verb.split()[0])
        out, code = "", 0
        if verb == "unfiled":
            out = json.dumps(self.unfiled)
        elif verb == "tips":
            out = json.dumps(RECV.carry_tips(self.kit))
        elif verb == "bundle":
            ok, out = RECV.carry_store(self.kit, io.BytesIO(stdin.read()))
            code = 0 if ok else 1
        elif verb.startswith("clear "):
            self.at_clear = git("--git-dir", self.server, "rev-parse", "future") if self.server else None
            gone = set(verb.split()[1:])
            self.unfiled = [one for one in self.unfiled if SEND.entry_digest(one) not in gone]
            out = "cleared"
        return subprocess.CompletedProcess(argv, code, out, "")


@pytest.fixture(autouse=True)
def _bundle_file(monkeypatch, tmp_path):
    monkeypatch.setattr(RECV, "CARRY_BUNDLE", str(tmp_path / "carry.bundle"))


@pytest.fixture
def empty_kit(tmp_path):
    path = tmp_path / "empty-kit"
    git("init", "-q", str(path))
    return str(path)


def carry_of(server, door, dry_run=False, popen=subprocess.Popen):
    return SEND.Carry("root@ct109", "/k", server, dry_run, runner=door, popen=popen)


def future_of(server):
    return git("--git-dir", server, "rev-parse", "future")


# ---------------------------------------------------------------- the commands

def test_the_bundle_is_cut_from_the_server_repository_without_what_ct109_has_and_whole_when_it_has_nothing():
    argv = SEND.bundle_argv("/srv/git/x.git", {"b" * 40, "a" * 40})
    assert argv[:7] == ["git", "-c", "safe.directory=*", "--git-dir", "/srv/git/x.git", "bundle", "create"] and argv[7] == "-"
    assert argv[8:10] == ["refs/heads/future", "refs/heads/installed"] and argv[10:] == ["--not", "a" * 40, "b" * 40]
    assert "--not" not in SEND.bundle_argv("/srv/git/x.git", set())


def test_the_ssh_call_is_batch_mode_with_the_one_key_and_the_verb_last():
    argv = SEND.ssh_argv("root@ct", "/root/.ssh/rig-carry", "tips")
    assert argv[0] == "ssh" and argv[-2:] == ["root@ct", "tips"] and "BatchMode=yes" in argv and "IdentitiesOnly=yes" in argv
    assert argv[argv.index("-i") + 1] == "/root/.ssh/rig-carry"


def test_both_sides_name_an_unfiled_entry_by_the_same_digest():
    assert SEND.entry_digest(ENTRY) == RECV.entry_digest(ENTRY) != SEND.entry_digest(OTHER)
    assert SEND.clear_verb([ENTRY, OTHER]) == "clear %s %s" % (SEND.entry_digest(ENTRY), SEND.entry_digest(OTHER))
    assert SEND.usable([ENTRY, {"project": "p"}, {"fields": {"title": "t"}}, "x"]) == [ENTRY]


# ---------------------------------------------------------------- unfiled -> proposal, clear only after the push

def test_an_unfiled_task_becomes_one_proposal_commit_on_future_and_is_cleared_only_after_the_push(server, kit):
    before = future_of(server)
    door = Door(kit, [ENTRY, OTHER], server)
    assert carry_of(server, door).file() is True
    after = future_of(server)
    assert git("--git-dir", server, "rev-list", "--count", before + ".." + after) == "1", "one commit for the batch"
    assert git("--git-dir", server, "rev-parse", after + "^") == before, "fast-forward on top of future, no merge"
    files = git("--git-dir", server, "diff", "--name-only", before, after).splitlines()
    assert sorted(files) == ["docs/TASKS/proposed/tests-2026-11-21-a-test-that-passed-before-fails-tests-test-a-py-test-one.md",
                             "docs/TASKS/proposed/tests-2026-11-21-a-test-that-passed-before-fails-tests-test-b-py-test-two.md"]
    text = git("--git-dir", server, "show", "%s:%s" % (after, files[0]))
    assert "source: agent" in text and "generated_by: agent" in text and "a test that passed before fails" in text
    assert door.verbs == ["unfiled", "clear"] and door.at_clear == after, "the list was cleared when future already held the proposals"
    assert door.unfiled == []


def test_a_refused_push_clears_nothing(server, kit):
    hook = os.path.join(server, "hooks", "pre-receive")
    with open(hook, "w") as handle:
        handle.write("#!/bin/sh\necho 'rig: refused' >&2\nexit 1\n")
    os.chmod(hook, 0o755)
    before = future_of(server)
    door = Door(kit, [ENTRY], server)
    assert carry_of(server, door).file() is False
    assert future_of(server) == before and door.verbs == ["unfiled"] and door.unfiled == [ENTRY], "no clear, the entry waits for the next run"


def test_a_second_run_files_only_what_is_new_and_clears_the_entries_that_are_already_proposals(server, kit):
    assert carry_of(server, Door(kit, [ENTRY], server)).file() is True
    pushed = future_of(server)
    assert carry_of(server, Door(kit, [ENTRY, OTHER], server)).file() is True
    top = future_of(server)
    assert git("--git-dir", server, "rev-list", "--count", pushed + ".." + top) == "1", "only the new entry is filed"
    third = Door(kit, [ENTRY, OTHER], server)
    assert carry_of(server, third).file() is True and future_of(server) == top, "everything is already there: no commit"
    assert third.verbs == ["unfiled", "clear"] and third.unfiled == []


def test_nothing_unfiled_pushes_nothing_and_a_dry_run_changes_nothing_anywhere(server, kit):
    before = future_of(server)
    door = Door(kit, [], server)
    assert carry_of(server, door).file() is True and door.verbs == ["unfiled"] and future_of(server) == before
    door = Door(kit, [ENTRY], server)
    assert carry_of(server, door, dry_run=True).file() is True
    assert door.verbs == ["unfiled"] and future_of(server) == before and door.unfiled == [ENTRY]


# ---------------------------------------------------------------- the bundle reaches CT 109 as a ref the nightly tests

def test_the_bundle_carries_the_server_future_into_the_kit_checkout_as_the_carried_ref(server, kit, empty_kit):
    door = Door(empty_kit, [], server)
    assert carry_of(server, door).bundle() is True
    assert git("rev-parse", RECV.CARRY_REF, cwd=empty_kit) == future_of(server)
    assert git("rev-parse", "refs/carry/installed", cwd=empty_kit) == git("--git-dir", server, "rev-parse", "installed"), "a whole bundle carries installed too"
    door = Door(kit, [], server)
    assert carry_of(server, door).bundle() is True
    assert door.verbs == ["tips", "bundle"]
    assert git("rev-parse", RECV.CARRY_REF, cwd=kit) == future_of(server)
    assert not os.path.exists(RECV.CARRY_BUNDLE), "the bundle file is removed"
    again = Door(kit, [], server)
    assert carry_of(server, again).bundle() is True and again.verbs == ["tips"], "CT 109 is current: no second bundle"


def test_a_future_ct109_got_with_a_ship_but_holds_no_carried_ref_for_is_still_delivered_as_the_carried_ref(server, kit):
    git("fetch", "-q", server, "refs/heads/future", cwd=kit)
    git("update-ref", "refs/heads/future", "FETCH_HEAD", cwd=kit)                                    # a ship put the very tip there
    assert git("rev-parse", "refs/heads/future", cwd=kit) == future_of(server)
    assert carry_of(server, Door(kit, [], server)).bundle() is True, "an empty bundle would fail: the tip is not what the bundle is cut without"
    assert git("rev-parse", RECV.CARRY_REF, cwd=kit) == future_of(server)


def test_a_moved_future_is_carried_as_a_small_bundle_on_top_of_the_carried_one(server, kit, tmp_path):
    carry_of(server, Door(kit, [], server)).bundle()
    first = git("rev-parse", RECV.CARRY_REF, cwd=kit)
    work = str(tmp_path / "work")
    git("clone", "-q", server, work)
    with open(os.path.join(work, "new.txt"), "w") as handle:
        handle.write("n")
    git("add", "-A", cwd=work)
    git("commit", "-q", "-m", "new", cwd=work)
    git("push", "-q", "origin", "HEAD:refs/heads/future", cwd=work)
    made = []

    def spy(argv, **kw):
        made.append(argv)
        return subprocess.Popen(argv, **kw)
    assert carry_of(server, Door(kit, [], server), popen=spy).bundle() is True
    assert git("rev-parse", RECV.CARRY_REF, cwd=kit) == future_of(server) != first
    assert made and "--not" in made[0] and first in made[0], "what CT 109 holds is left out"


def test_a_bundle_that_carries_no_future_or_does_not_verify_is_refused_and_leaves_the_refs_alone(kit, tmp_path):
    other = str(tmp_path / "other")
    git("init", "-q", other)
    for text in ("1", "2"):
        with open(os.path.join(other, "f"), "w") as handle:
            handle.write(text)
        git("add", "-A", cwd=other)
        git("commit", "-q", "-m", text, cwd=other)
    git("branch", "-f", "side", "future~1", cwd=other)
    only_side = subprocess.run(GIT + ["bundle", "create", "-", "refs/heads/side"], cwd=other, capture_output=True, check=True).stdout
    ok, line = RECV.carry_store(kit, io.BytesIO(only_side))
    assert ok is False and "no future" in line
    no_base = subprocess.run(GIT + ["bundle", "create", "-", "refs/heads/future", "--not", "refs/heads/side"], cwd=other, capture_output=True, check=True).stdout
    ok, line = RECV.carry_store(kit, io.BytesIO(no_base))
    assert ok is False and "verify" in line
    assert subprocess.run(GIT + ["rev-parse", "--verify", "-q", RECV.CARRY_REF], cwd=kit).returncode != 0


# ---------------------------------------------------------------- CT 109's door and the tip the nightly prefers

def test_the_forced_command_clears_by_digest_and_refuses_anything_else(monkeypatch, tmp_path):
    monkeypatch.setattr(RECV, "STATE", str(tmp_path / "state.json"))
    RECV.save_state({"unfiled": [ENTRY, OTHER], "projects": {}, "runs": []})

    def run(verb):
        monkeypatch.setenv("SSH_ORIGINAL_COMMAND", verb)
        return RECV.cmd_carry_recv(None)
    assert run("clear " + RECV.entry_digest(ENTRY)) == 0
    assert RECV.load_state()["unfiled"] == [OTHER], "only the digest named goes; an entry that arrived since stays"
    for bad in ("", "clear", "clear zz", "bundle extra", "unfiled; id", "rm -rf /", "tips x"):
        assert run(bad) == 2, bad
    assert RECV.load_state()["unfiled"] == [OTHER]


def test_refspecs_take_future_and_installed_only():
    heads = "%s refs/heads/future\n%s refs/heads/installed\n%s refs/heads/evil\n%s refs/remotes/origin/future\n" % ("a" * 40, "b" * 40, "c" * 40, "d" * 40)
    assert RECV.carry_refspecs(heads) == ["+refs/heads/future:refs/carry/future", "+refs/heads/installed:refs/carry/installed"]


def test_the_nightly_tests_the_carried_future_unless_installed_is_ahead_of_it_then_the_old_choices():
    pick = RECV.pick_tip
    behind = lambda old, new: (old, new) in (("i", "c"), ("i", "f"))                # noqa: E731
    assert pick("f", "i", behind, "c") == ("c", "carried future"), "the delivered tip beats the one a ship left"
    assert pick("f", "i", lambda *_: False, "c") == ("i", "installed"), "installed ahead of it (or apart): as before"
    assert pick("", "i", behind, "c") == ("c", "carried future")
    assert pick("f", "i", behind) == ("f", "origin/future") and pick("", "i", behind) == ("i", "installed")
    assert pick("", "i", behind, "i") == ("i", "carried future"), "equal to installed: the same commit either way"


def test_the_nightly_fetches_the_carried_ref_into_the_test_repository_when_that_is_the_commit(monkeypatch):
    monkeypatch.setattr(RECV, "git", lambda root, *a, **k: (0, "c" * 40) if a[-1].startswith(RECV.CARRY_REF) else (1, ""))
    assert RECV.source_ref_of("c" * 40, "/kit") == "refs/carry/future" and RECV.source_ref_of("d" * 40, "/kit") == "refs/remotes/origin/future"
    calls = []
    monkeypatch.setattr(RECV.subprocess, "run", lambda argv, **kw: calls.append(argv) or subprocess.CompletedProcess(argv, 1 if "cat-file" in argv and len(calls) == 1 else 0, "", ""))
    monkeypatch.setattr(RECV, "projects_root", lambda: "/p")
    RECV.fetch_into_repo("c" * 40)
    fetch = [c for c in calls if "fetch" in c]
    assert fetch and "+refs/carry/future:refs/heads/nightly-tip" in fetch[0]


# ---------------------------------------------------------------- the units and the ship row

def test_the_service_the_twice_a_night_timer_and_the_app_host_row_in_the_ship_table():
    timer = open(os.path.join(HOST_SCRIPTS, "rig-nightly-carry.timer"), encoding="utf-8").read()
    service = open(os.path.join(HOST_SCRIPTS, "rig-nightly-carry.service"), encoding="utf-8").read()
    assert timer.count("OnCalendar=") == 2 and "03:20:00 Europe/Kyiv" in timer and "07:30:00 Europe/Kyiv" in timer and "WantedBy=timers.target" in timer
    assert "Type=oneshot" in service and "ExecStart=/usr/local/bin/rig-nightly-carry run" in service
    assert open(CARRY, encoding="utf-8").readline().startswith("#!/usr/bin/env python3")
    from test_rig_ship import rs
    assert {"rig-nightly-carry", "rig-nightly-carry.service", "rig-nightly-carry.timer", "rigconf.py"} <= set(rs.TARGET_LISTS["host-scripts"]["105"].split())
    assert "rig-nightly-carry" not in rs.TARGET_LISTS["host-scripts"]["109"].split()
