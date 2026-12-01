"""Every git reader of a task's place asks `taskfile.place_rev` / `history_rev`, and a missing store is UNKNOWN, never DONE
(bookkeeping design 2026-10-23, C6 and risk R1: step 4).

The fixture is the shape R1 fears: a project CUT OVER, whose base branch has no `docs/TASKS` at all and whose store `refs/rig/tasks` holds one open task,
one done, one rejected and one re-opened. Each reader of the G2 list must say OPEN, DONE, REJECTED and OPEN for them; with the store ref removed each
must say UNKNOWN (or "could not be read") and none may say DONE. A reader that still asked the base would read every task as `gone`, that is DONE.
A ratchet then fails on a new reader that names `docs/TASKS` to git without going through the owner.
"""
# slot-test: reads every source file
import os
import re
import subprocess
import time

import pytest

import conftest
import rigcore.common.basebranch as basebranch
import rigcore.common.taskdone as td
import rigcore.common.taskfile as tf
import rigcore.common.taskstore as ts

CID = "abcdef12" + "0" * 24


def task(task_id, extra=""):
    return "---\nid: %s\nseverity: minor\nacceptance: \"works\"\n%s---\n\n# %s\n" % (task_id, extra, task_id)


def git(root, *args):
    done = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(root)] + list(args), capture_output=True, text=True)
    assert done.returncode == 0, (args, done.stderr)
    return done.stdout.strip()


def bash(script):
    return subprocess.run(conftest.bash_argv(script), capture_output=True, text=True, timeout=60).stdout


def move(root, old, new, text=None):
    """One store commit that moves `old` to `new` (its text, or `text`); a move into done/ is the rig's close commit, with the rig's subject."""
    blob, body = ts.store_read(root, old)
    slug = os.path.basename(new)[:-3]
    message = "file: %s merged, task moved to done/" % slug if "/done/" in new else "task: move %s" % old
    return ts.commit(root, {old: (blob, None), new: (ts.NEW, body if text is None else text)}, message)[0]


class Fixture:
    def __init__(self, tmp_path):
        self.projects = tmp_path / "projects"
        self.root = str(self.projects / "proj")
        os.makedirs(self.root)
        git(self.root, "init", "-q", "-b", "master")
        git(self.root, "config", "user.email", "t@example.com")
        git(self.root, "config", "user.name", "t")
        with open(os.path.join(self.root, "README.md"), "w") as handle:
            handle.write("hi\n")
        git(self.root, "add", "README.md")
        git(self.root, "commit", "-q", "-m", "init")
        assert not os.path.exists(os.path.join(self.root, "docs")), "the base has no docs/TASKS"
        ts.init(self.root)
        queue = {"docs/TASKS/%s.md" % name: (ts.NEW, task(name, extra)) for name, extra in (
            ("open-1", ""), ("stage-last", "carried_from: open-1\n"), ("done-1", ""), ("rej-1", ""), ("reopen-1", ""), ("deleted-1", ""))}
        assert ts.commit(self.root, queue, "task: filed")[0]
        move(self.root, "docs/TASKS/done-1.md", "docs/TASKS/done/done-1.md", task("done-1", "rooms: %s\n" % CID[:8]))
        move(self.root, "docs/TASKS/rej-1.md", "docs/TASKS/rejected/rej-1.md")
        move(self.root, "docs/TASKS/reopen-1.md", "docs/TASKS/done/reopen-1.md")
        assert ts.commit(self.root, {"docs/TASKS/reopen-1.md": (ts.NEW, task("reopen-1"))}, "task: reopen-1 reopened")[0]
        blob = ts.store_read(self.root, "docs/TASKS/deleted-1.md")[0]
        assert ts.commit(self.root, {"docs/TASKS/deleted-1.md": (blob, None)}, "task: deleted-1 dropped")[0]
        assert ts.commit(self.root, {"docs/TASKS/followup-1.md": (ts.NEW, task("followup-1"))}, "task: filed after the close")[0]
        ts.sync(self.root)                                              # the on-disk copy, which git ignores

    def base_cmd(self):
        return basebranch.RULE_SH.replace("@R@", self.root)

    def drop_store(self):
        git(self.root, "update-ref", "-d", ts.REF)


@pytest.fixture
def fx(tmp_path, monkeypatch):
    monkeypatch.setenv(tf.STORE_PROJECTS_KEY, "proj")
    monkeypatch.setenv(tf.HISTORY_PROJECTS_KEY, "proj")
    return Fixture(tmp_path)


EXPECTED = {"open-1": td.OPEN, "done-1": td.DONE, "rej-1": td.REJECTED, "reopen-1": td.OPEN}


# ------------------------------------------------------------------------------------------------ 1. taskdone (and leftovers, passfacts)


def test_taskdone_reads_the_store_of_a_cut_over_project_and_not_the_base(fx):
    seen = {slug: td.task_done_state(fx.root, slug, bash, fx.base_cmd())[0] for slug in EXPECTED}
    assert seen == EXPECTED
    assert td.task_done_state(fx.root, "deleted-1", bash, fx.base_cmd())[0] == td.DONE, "a file the store dropped after it existed is gone: done"
    assert td.task_done_state(fx.root, "never-existed", bash, fx.base_cmd())[0] == td.OPEN


def test_taskdone_with_the_store_removed_says_unknown_for_every_task_and_never_done(fx):
    fx.drop_store()
    seen = {slug: td.task_done_state(fx.root, slug, bash, fx.base_cmd())[0] for slug in list(EXPECTED) + ["deleted-1"]}
    assert set(seen.values()) == {td.UNKNOWN}, seen


def test_a_project_not_cut_over_still_reads_the_base(tmp_path, monkeypatch):
    monkeypatch.delenv(tf.STORE_PROJECTS_KEY, raising=False)
    monkeypatch.delenv(tf.HISTORY_PROJECTS_KEY, raising=False)
    root = str(tmp_path / "proj")
    os.makedirs(os.path.join(root, "docs", "TASKS", "done"))
    git(root, "init", "-q", "-b", "master")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")
    for rel, text in (("docs/TASKS/a.md", "a\n"), ("docs/TASKS/done/b.md", "b\n"), ("docs/TASKS/c.md", "c\n")):
        with open(os.path.join(root, rel), "w") as handle:
            handle.write(text)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "tasks")
    git(root, "rm", "-q", "docs/TASKS/c.md")
    git(root, "commit", "-q", "-m", "c deleted")
    base = basebranch.RULE_SH.replace("@R@", root)
    assert [td.task_done_state(root, slug, bash, base)[0] for slug in ("a", "b", "c", "zzz")] == [td.OPEN, td.DONE, td.DONE, td.OPEN]


def test_gone_from_the_base_while_the_store_holds_it_open_is_unknown_with_one_notice(tmp_path, monkeypatch):
    """The transition's failure mode: the project is cut over (the base lost the file) but a reader still asks the base."""
    monkeypatch.delenv(tf.STORE_PROJECTS_KEY, raising=False)
    monkeypatch.delenv(tf.HISTORY_PROJECTS_KEY, raising=False)
    root = str(tmp_path / "proj")
    os.makedirs(os.path.join(root, "docs", "TASKS"))
    git(root, "init", "-q", "-b", "master")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")
    with open(os.path.join(root, "docs", "TASKS", "open-1.md"), "w") as handle:
        handle.write(task("open-1"))
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "filed")
    git(root, "rm", "-q", "docs/TASKS/open-1.md")
    git(root, "commit", "-q", "-m", "tasks leave the branch")
    ts.init(root)
    assert ts.commit(root, {"docs/TASKS/open-1.md": (ts.NEW, task("open-1"))}, "task: filed")[0]
    base = basebranch.RULE_SH.replace("@R@", root)
    noticed = []
    state = td.task_done_state(root, "open-1", bash, base, notice=lambda where, slug: noticed.append((where, slug)))
    assert state == (td.UNKNOWN, "") and noticed == [(root, "open-1")]
    assert td.task_done_state(root, "never-filed", bash, base)[0] == td.OPEN, "no history and not in the store: as before"


def test_leftovers_and_the_pass_facts_ask_taskdone_so_they_follow_the_store(fx):
    import rigcore.merge.passfacts as passfacts
    script = passfacts.branches_probe(fx.root, [("open-1", ""), ("done-1", "")])
    said = bash(script)
    heads, dead = passfacts.parse_probe(said, [("open-1", ""), ("done-1", "")])
    assert heads is not None and list(dead) == [1], "done-1 is closed, open-1 is not"
    fx.drop_store()
    heads, dead = passfacts.parse_probe(bash(script), [("open-1", ""), ("done-1", "")])
    assert dead == {}, "no store: nothing is dead"


# ------------------------------------------------------------------------------------------------ 2. mergetruth


def _row():
    return {"created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600)), "branch": "", "task": "done-1"}


def test_mergetruth_finds_the_close_commit_in_the_store_history(fx):
    import rigcore.common.mergetruth as truth
    run = lambda script: bash(script)                      # noqa: E731
    assert truth.merged_in_git(_row(), fx.root, run, fx.base_cmd(), slug="done-1", cid=CID) == (True, "task")
    assert truth.merged_in_git(_row(), fx.root, run, fx.base_cmd(), slug="open-1", cid=CID) == (False, "no"), "an open task has no close commit"
    fx.drop_store()
    assert truth.merged_in_git(_row(), fx.root, run, fx.base_cmd(), slug="done-1", cid=CID) == (None, "unknown"), "no store: unknown, not 'not merged'"


# ------------------------------------------------------------------------------------------------ 3. taskfile.open_at_close, state.inputs


def test_open_at_close_reads_the_store_history(fx):
    tasks_dir = os.path.join(fx.root, "docs", "TASKS")
    assert tf.open_at_close(tasks_dir, "done-1", "open-1") is True
    assert tf.open_at_close(tasks_dir, "done-1", "followup-1") is False, "made after the parent closed"
    fx.drop_store()
    assert tf.open_at_close(tasks_dir, "done-1", "open-1") is None, "no store: cannot tell, which the callers read as the old reading"


class VcsEnv:
    def __init__(self, root):
        self.root = os.path.dirname(root)

    def git(self, root, args, timeout=30):
        done = subprocess.run(["git", "-c", "safe.directory=*", "-C", root] + list(args), capture_output=True, text=True, timeout=timeout)
        return done.returncode, done.stdout


def test_the_state_models_inputs_list_the_stores_tasks_and_say_unknown_without_it(fx):
    import rigcore.state.inputs as inputs
    env, cache = VcsEnv(fx.root), {}
    sha = git(fx.root, "rev-parse", "master")
    found = inputs._on_base(env, cache, fx.root, "master", sha)
    assert sorted(found["open"]) == ["followup-1", "open-1", "reopen-1", "stage-last"]
    assert sorted(found["done"]) == ["done-1", "reopen-1"] and found["rejected"] == ["rej-1"]
    reopened = inputs._reopened(env, cache, fx.root, sha)
    assert {"reopen-1", "open-1"} <= set(reopened) and reopened["reopen-1"] >= reopened["open-1"], "a task is re-opened when it re-enters the queue"
    assert inputs._project_dirs(types_ns(fx)) == ["proj"], "discovery: the ref makes a project of a tree"
    fx.drop_store()
    for call in (lambda: inputs._on_base(env, {}, fx.root, "master", sha), lambda: inputs._reopened(env, {}, fx.root, sha)):
        with pytest.raises(RuntimeError):
            call()


def types_ns(fx):
    import types
    return types.SimpleNamespace(root=str(fx.projects))


def test_a_project_whose_copy_is_missing_is_still_listed_while_the_ref_exists(fx):
    import shutil
    import rigcore.state.inputs as inputs
    shutil.rmtree(os.path.join(fx.root, "docs"))
    assert inputs._project_dirs(types_ns(fx)) == ["proj"]
    fx.drop_store()
    assert inputs._project_dirs(types_ns(fx)) == []


# ------------------------------------------------------------------------------------------------ 4. the readers that run in the bridge's shell


def _bridge(fx, tmp_path):
    module, _router = conftest.load_bridge(tmp_path, env={"CANVAS_PROJECT_ROOT": str(fx.projects), "RIG_GOAL_DIR": str(tmp_path / "snap")})
    module.oh_post = lambda path, body: {"stdout": bash(body.get("command", ""))}
    return module


def test_gate_and_static_review_read_a_task_file_from_the_store(fx, tmp_path):
    _bridge(fx, tmp_path)
    import rigcore.gate.check as check
    import rigcore.review.static as static
    got = {slug: bool(check._task_file_body("c1", "proj", slug).strip()) for slug in ("open-1", "reopen-1", "done-1", "rej-1")}
    assert got == {"open-1": True, "reopen-1": True, "done-1": False, "rej-1": False}, "the queue's own file, read from the store"
    static._finish._task_file_slug_for = lambda cid, project: "open-1"
    assert "# open-1" in static._bundle_task_file_text("c1", ["proj"])
    fx.drop_store()
    assert check._task_file_body("c1", "proj", "open-1").strip() == "", "no store: empty, which the gate reads as not known, never as no check"
    assert static._bundle_task_file_text("c1", ["proj"]) == ""


def test_the_merge_policy_reads_the_carry_from_the_store(fx, tmp_path):
    _bridge(fx, tmp_path)
    import rigcore.merge.policy as policy
    policy._canvas_say = lambda command, timeout=60: bash(command)
    policy._carry_names_seen.clear()
    assert policy._carry_names("proj") == {"open-1"}
    assert policy._carry_probe("proj", "open-1", "", "task/x") == {"open": True, "in": ""}
    assert policy._carry_probe("proj", "done-1", "", "task/x") == {"open": False, "in": ""}, "closed in the store: not open"
    fx.drop_store()
    policy._carry_names_seen.clear()
    assert policy._carry_names("proj") is None, "unread: the caller never merges a red test on a guess"
    assert policy._carry_probe("proj", "open-1", "", "task/x") is None


# ------------------------------------------------------------------------------------------------ 5. throughput, the audit, the overseer


def test_throughput_counts_the_store_close_commits_and_finds_the_merge_they_name(tmp_path, monkeypatch):
    monkeypatch.setenv(tf.STORE_PROJECTS_KEY, "demo-proj")
    monkeypatch.setenv(tf.HISTORY_PROJECTS_KEY, "demo-proj")
    rs = conftest.load_review_server(tmp_path)
    root = str(tmp_path / "projects" / "demo-proj")
    os.makedirs(root)
    git(root, "init", "-q", "-b", "master")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")
    with open(os.path.join(root, "a"), "w") as handle:
        handle.write("a")
    git(root, "add", "a")
    git(root, "commit", "-q", "-m", "the room's merge")
    merged = git(root, "rev-parse", "HEAD")
    ts.init(root)
    ts.commit(root, {"docs/TASKS/t-1.md": (ts.NEW, "x\n"), "docs/TASKS/t-2.md": (ts.NEW, "y\n")}, "task: filed")
    for slug, named in (("t-1", merged[:12]), ("t-2", "f" * 12)):
        blob = ts.store_read(root, "docs/TASKS/%s.md" % slug)[0]
        assert ts.commit(root, {"docs/TASKS/%s.md" % slug: (blob, None), "docs/TASKS/done/%s.md" % slug: (ts.NEW, "z\n")},
                         "file: %s merged (%s), task moved to done/" % (slug, named))[0]
    found = {item["slug"]: item["in_base"] for item in (rs.throughput_done_commits(30) or [])}
    assert found == {"t-1": True, "t-2": False}, "a close of the store counts once, in the base when the merge it names is"
    git(root, "update-ref", "-d", ts.REF)
    assert rs.throughput_done_commits(30) == [], "no store: no close is counted, none is invented"


def test_the_overseer_counts_task_commits_from_the_store_and_lists_a_project_that_has_only_the_ref(tmp_path, monkeypatch):
    import overseer_facts as of
    monkeypatch.setenv(tf.STORE_PROJECTS_KEY, "proj")
    monkeypatch.setenv(tf.HISTORY_PROJECTS_KEY, "proj")
    fx = Fixture(tmp_path)
    import shutil
    shutil.rmtree(os.path.join(fx.root, "docs"))
    repos = of.task_repos(str(tmp_path / "rig-nothing"), str(fx.projects))
    assert [name for name, _path in repos] == ["proj"]
    counts = of.task_commits(repos, time.time() - 3600)
    assert counts["proj"]["closed"] >= 1 and counts["proj"]["commits"] == 7
    fx.drop_store()
    assert of.task_repos(str(tmp_path / "rig-nothing"), str(fx.projects)) == []
    assert of.task_commits([("proj", fx.root)], time.time() - 3600) == {}, "an unreadable history is a gap, not a zero"


def test_the_audit_compares_a_rooms_task_file_with_the_stores_not_the_bases(fx, monkeypatch):
    import rigcore.audit.config as audit_config
    import rigcore.audit.taskfacts as facts
    monkeypatch.setattr(audit_config, "PROJECTS", str(fx.projects))
    git(fx.root, "checkout", "-q", "-b", "task/x")
    os.makedirs(os.path.join(fx.root, "docs", "TASKS"), exist_ok=True)
    path = os.path.join(fx.root, "docs", "TASKS", "open-1.md")
    with open(path, "w") as handle:
        handle.write(ts.store_read(fx.root, "docs/TASKS/open-1.md")[1])
    git(fx.root, "add", "-f", "docs/TASKS/open-1.md")
    git(fx.root, "commit", "-q", "-m", "the room's copy, as seeded")
    assert facts.branch_touched_task_file("proj", "task/x", "docs/TASKS/open-1.md") is False, "the room left its file as the store has it"
    with open(path, "a") as handle:
        handle.write("a note\n")
    git(fx.root, "commit", "-q", "-am", "the room wrote notes")
    assert facts.branch_touched_task_file("proj", "task/x", "docs/TASKS/open-1.md") is True
    fx.drop_store()
    assert facts.branch_touched_task_file("proj", "task/x", "docs/TASKS/open-1.md") is None


# ------------------------------------------------------------------------------------------------ 6. the ratchet


SOURCES = os.path.join(conftest.REPO_ROOT, "devtools-stacks")
# A line that names `docs/TASKS` to git (a verb, or a `$BASE:` revision, or a `:(glob)` pathspec).
GIT_READER = re.compile(r"""(?:\b(?:cat-file|ls-tree|show|log|grep|rev-list|diff-tree|diff|ls-files)\b[^\n]*docs/TASKS)|BASE"?\}?:docs/TASKS|:\(glob\)docs/TASKS|"--",\s*"docs/TASKS""")
# The files that OWN the store or ask it by design, and the revision words a reading line of a routed file must carry.
OWNERS = ("rig-core/rigcore/common/taskstore.py", "rig-core/rigcore/common/taskreplay.py")
ROUTED = {
    "rig-core/rigcore/common/taskdone.py": ("$TREV", "$HREV", "TASKS_REF"),
    "rig-core/rigcore/common/taskfile.py": ("$TREV",),
    "rig-core/rigcore/merge/policy.py": ("$TREV",),
    "rig-core/rigcore/gate/followups.py": ("$TREV",),
    "rig-core/rigcore/git.py": ("TASKS_REF",),          # the room's seed script: the ref name comes from `taskfile`
    "rig-core/rigcore/state/inputs.py": (", sha,",),
    "host-scripts/overseer_facts.py": ("rev,",),
}
# Mentions that are not a git read of a task place, each with its reason.
NOT_READERS = {
    ("rig-core/rigcore/merge/finish.py", "grep -q '^## Outcome (rig,'"): "greps a file of the merge's integration tree, which step 6 replaces",
    ("rig-core/rigcore/panel/taskwrite.py", "grep -c 'docs/TASKS'"): "prose of a docstring",
    ("rig-core/rigcore/common/mergetruth.py", '"$M" "$H" -- . ":(exclude)docs/TASKS"'): "an exclude pathspec: the diff of the code, no task file is read",
    ("rig-core/rigcore/common/mergetruth.py", '"$BASE" "$T" -- . ":(exclude)docs/TASKS"'): "an exclude pathspec: the diff of the code, no task file is read",
    ("rig-core/rigcore/common/parkclose.py", '"HEAD", "--", ".", ":(exclude)docs/TASKS"'):
        "an exclude pathspec: the base's code commits that name a task (`parked.park_over`), no task file is read",
    ("host-scripts/rig-overseer", "`git log` over `docs/TASKS`"): "prose of a docstring",
    ("host-scripts/overseer_facts.py", "TASK FILE COMMITS IN THE LAST"): "a printed heading",
    ("host-scripts/rig-mech-report", "the room's task file is in `docs/TASKS/done/`"): "prose of a docstring",
    ("rig-core/rigcore/merge/squash.py", "git ls-files -z -- docs/TASKS | git checkout-index"):
        "writes the task files of the merge's own scratch index out to move them, as the checkout it replaced did",
    ("host-scripts/shared-checkout-write-watch", '"--", "docs/TASKS"'):
        "the ignored-copy listing of a cut-over project (its own door, `tasks_copy_closed`, the design's own ignore question, step 8): files on "
        "disk, no revision asked and no task text read. Measured 2026-11-29 on a scratch repo: `--ignored=matching` collapsed the copy to one "
        "`!! docs/TASKS/` entry and never named the file a room edited in place, so the listing is `ls-files --others --ignored`",
    ("host-scripts/rig-taskstore", '"add", "-f", "--", "docs/TASKS"'):
        "the rollback's own force-add, which puts the store's copy back on the branch: a writer, the opposite of a reader",
    ("rig-core/rigcore/git.py", 'cat-file -e \\"HEAD:docs/TASKS/$rig_task.md\\"'):
        "the seed's idempotence test on the room's own branch: HEAD, not the store's revision - it asks whether the branch already tracks the file, never what the file holds",
}
# The readers of the design's G2 list, each of which must take its revision from the owner (the semantic tests above prove what they answer).
G2_READERS = {
    "taskdone.task_probe_script": ("rig-core/rigcore/common/taskdone.py", "rev_sh"),
    "mergetruth.closed": ("rig-core/rigcore/common/mergetruth.py", "rev_sh"),
    "taskfile._first_commit / open_at_close": ("rig-core/rigcore/common/taskfile.py", "history_rev"),
    "state.inputs._on_base / _reopened / _project_dirs": ("rig-core/rigcore/state/inputs.py", "place_rev"),
    "gate.check._task_file_body": ("rig-core/rigcore/gate/check.py", "show_script"),
    "review.static._bundle_task_file_text": ("rig-core/rigcore/review/static.py", "show_script"),
    "merge.policy._carry_names / _carry_probe": ("rig-core/rigcore/merge/policy.py", "rev_sh"),
    "panel.throughput.throughput_done_commits": ("rig-core/rigcore/panel/throughput.py", "history_rev"),
    "audit.taskfacts.branch_touched_task_file": ("rig-core/rigcore/audit/taskfacts.py", "place_rev"),
    "merge.leftovers (through taskdone)": ("rig-core/rigcore/merge/leftovers.py", "task_done_state"),
    "host-scripts/overseer_facts": ("host-scripts/overseer_facts.py", "history_rev"),
    "state.inputs project discovery": ("rig-core/rigcore/state/inputs.py", "is_task_project"),
}


def _sources():
    for base, dirs, names in os.walk(SOURCES):
        dirs[:] = [d for d in dirs if d not in ("node_modules", "__pycache__", ".git")]
        for name in names:
            if name.endswith((".py", ".sh")) or "." not in name:
                path = os.path.join(base, name)
                yield os.path.relpath(path, SOURCES).replace(os.sep, "/"), path


def test_no_new_git_reader_names_docs_tasks_without_going_through_the_owner():
    found, exempt_used = [], set()
    for rel, path in _sources():
        try:
            with open(path, encoding="utf-8") as handle:
                lines = handle.read().splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for number, line in enumerate(lines, 1):
            if not GIT_READER.search(line) or rel in OWNERS:
                continue
            named = [(file, mark) for (file, mark) in NOT_READERS if rel == file and mark in line]
            if named:
                exempt_used.update(named)
                continue
            if rel in ROUTED and any(word in line for word in ROUTED[rel]):
                continue
            found.append("%s:%d: %s" % (rel, number, line.strip()[:150]))
    assert not found, ("a git reader of a task place must take its revision from taskfile.place_rev / history_rev (rev_sh, show_script), or be named "
                       "here with its reason:\n" + "\n".join(found))
    assert exempt_used == set(NOT_READERS), "an exemption nobody needs any more is removed: %s" % (set(NOT_READERS) - exempt_used)


def test_the_g2_readers_each_route_through_the_owner():
    missing = []
    for name, (rel, word) in G2_READERS.items():
        with open(os.path.join(SOURCES, *rel.split("/")), encoding="utf-8") as handle:
            if word not in handle.read():
                missing.append("%s (%s lacks %s)" % (name, rel, word))
    assert not missing, missing
    assert len(G2_READERS) == 12


def test_no_reader_names_the_base_branch_and_docs_tasks_in_one_revision():
    """`$BASE:docs/TASKS` is the shape that reads every task as gone once the base lost its files: it exists nowhere in the sources."""
    hits = []
    for rel, path in _sources():
        with open(path, encoding="utf-8", errors="replace") as handle:
            for number, line in enumerate(handle, 1):
                if re.search(r'BASE"?\}?:docs/TASKS|"\$BASE" -- ":\(glob\)docs/TASKS', line):
                    hits.append("%s:%d" % (rel, number))
    assert not hits, hits


def test_a_sample_new_reader_would_be_caught():
    for line in ('git -C "$R" show "$BASE":docs/TASKS/x.md', 'git ls-tree -r --name-only HEAD -- docs/TASKS/',
                 '["log", "--name-only", sha, "--", ":(glob)docs/TASKS/*.md"]', 'git -C "$R" cat-file -e "$BASE:docs/TASKS/$1"'):
        assert GIT_READER.search(line), line
