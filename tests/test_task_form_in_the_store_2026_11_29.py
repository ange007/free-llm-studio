"""The owner's edit door in a project cut over to the task store (design C1, step 7).

Measured on the pilot project 2026-11-29: with the bookkeeping on the base, the edit door committed through a
scratch worktree (`split.commit_files`), and two owners editing the same draft from two open tabs overwrote
each other's write silently - the second commit was built on the first one's text with the second form's
fields, so one owner's acceptance simply disappeared. Here, in a cut-over project, `read_form` carries the
`blob` its form was built from, `apply` sends it back as the store commit's EXPECTED blob, and a form that
went stale is refused by name (`409 stale`, "changed meanwhile") with nothing written. A project that is not
cut over keeps the old path exactly: no blob in the form, the commit on the working branch. Real git
repositories and the panel bound as it is bound in production; no host.
"""
import conftest  # noqa: F401  (puts this checkout's rigcore first on sys.path)
import pytest
import rigcore.common.taskreplay as rp
import rigcore.common.taskstore as ts
from rigcore.panel import taskedit
from rigcore.panel import taskwrite

TASK = "demo-7-widget"
DRAFT = ("---\nid: %s\nproject: demo\nseverity: minor\nacceptance: \"the widget counts every item twice\"\n"
         "---\n\n# The widget counts twice\n\nMake `count` count twice.\n") % TASK


def _git(root, *args):
    import subprocess
    done = subprocess.run(["git", "-c", "safe.directory=" + str(root), "-C", str(root)] + list(args),
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, "git %s: %s" % (" ".join(args), done.stderr)
    return done.stdout.strip()


@pytest.fixture
def world(tmp_path, monkeypatch):
    """The `demo` project under a scratch projects root, cut over to the task store: bound as the panel is bound."""
    root = tmp_path / "projects" / "demo"
    root.mkdir(parents=True)
    (root / "docs" / "TASKS" / "proposed").mkdir(parents=True)
    (root / "src").mkdir(parents=True)
    (root / "src" / "widget.py").write_text("x = 0\n", encoding="utf-8", newline="\n")
    (root / "docs" / "TASKS" / "proposed" / (TASK + ".md")).write_text(DRAFT, encoding="utf-8", newline="\n")
    for args in (("init", "-q", "-b", "master"), ("config", "user.email", "t@example.com"), ("config", "user.name", "t")):
        _git(root, *args)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "the task file on the base")

    done = rp.replay(str(root))
    assert done["commits"] == 1 and not done["why"], done
    _git(root, "rm", "-r", "-q", "--cached", "docs/TASKS")                       # the cut-over itself
    (root / ".gitignore").write_text("/docs/TASKS/\n", encoding="utf-8", newline="\n")
    _git(root, "add", ".gitignore")
    _git(root, "-c", "user.name=rig", "-c", "user.email=rig@localhost", "commit", "-q", "-m", "tasks leave the branch")
    laid = ts.sync(str(root))                                                        # the cutover's own step: the copy is level and stamped
    assert not laid["restored"] and not laid["outside"], laid
    assert ts.store_read(str(root), "docs/TASKS/proposed/%s.md" % TASK)[0] == \
        ts._disk_blob(str(root), "docs/TASKS/proposed/%s.md" % TASK), "the copy is what the store holds"

    monkeypatch.setenv("RIG_TASKS_STORE_PROJECTS", str(root))                    # the project reads its tasks from the store
    monkeypatch.setattr(taskedit._legacy_panel, "_BOUND",
                        {"PROJECTS_ROOT": str(tmp_path / "projects"), "known_projects": lambda: ["demo"], "_CACHE": {}})
    return root


def test_a_form_of_a_cut_over_project_carries_the_blob_it_was_built_from(world):
    form, status = taskedit.read_form("demo", TASK)
    assert status == 200, form
    blob = form["blob"]
    assert len(blob) == 40 and blob == blob.lower(), form["blob"]
    assert blob == ts.store_read(str(world), "docs/TASKS/proposed/%s.md" % TASK)[0]
    assert form["state"] == "proposed" and form["path"] == "docs/TASKS/proposed/%s.md" % TASK, form
    assert form["title"] == "The widget counts twice", form


def test_an_edit_of_a_cut_over_task_lands_in_the_store_and_the_base_does_not_move(world):
    head = _git(world, "rev-parse", "HEAD")
    form, _status = taskedit.read_form("demo", TASK)
    body, status = taskedit.apply({"project": "demo", "task": TASK, "blob": form["blob"],
                                   "acceptance": "tests/test_widget.py::test_twice fails before and passes after",
                                   "evidence": ["src/widget.py:1"]})
    assert status == 200 and body["ok"], body
    assert body["changed"] == ["acceptance", "evidence"], body
    assert body["state"] == "proposed", body

    assert _git(world, "rev-parse", "HEAD") == head, "the base branch did not move"
    written = ts.store_read(str(world), "docs/TASKS/proposed/%s.md" % TASK)[1]
    assert "tests/test_widget.py::test_twice fails before" in written, written
    assert _git(world, "log", "-1", "--format=%an|%s", ts.REF) == "owner|task: %s edited by the owner" % TASK
    on_disk = (world / "docs" / "TASKS" / "proposed" / (TASK + ".md")).read_text(encoding="utf-8")
    assert on_disk == written, "the copy on disk is laid down too"
    assert _git(world, "status", "--porcelain") == "", "the copy is ignored, not dirty"
    assert ts.store_read(str(world), "docs/TASKS/proposed/%s.md" % TASK)[0] != form["blob"], "the store moved on"


def test_a_move_of_a_cut_over_task_is_one_store_commit_of_the_two_paths(world):
    head = _git(world, "rev-parse", "HEAD")
    form, _status = taskedit.read_form("demo", TASK)
    assert form["state"] == "proposed", form
    body, status = taskedit.apply({"project": "demo", "task": TASK, "blob": form["blob"], "to": "queue",
                                   "evidence": ["src/widget.py:1"], "check": "pytest -q"})
    assert status == 200 and body["ok"] and body["moved"], body

    assert _git(world, "rev-parse", "HEAD") == head, "still nothing on the base"
    assert not (world / "docs" / "TASKS" / "proposed" / (TASK + ".md")).exists()
    assert (world / "docs" / "TASKS" / (TASK + ".md")).exists(), "the copy moved with it"
    rows = _git(world, "show", "--no-renames", "--name-status", "--format=", ts.REF).splitlines()
    assert sorted(rows) == ["A\tdocs/TASKS/%s.md" % TASK, "D\tdocs/TASKS/proposed/%s.md" % TASK], rows
    assert _git(world, "status", "--porcelain") == ""


def test_an_edit_made_on_a_form_that_went_stale_is_refused_by_name(world):
    form, _status = taskedit.read_form("demo", TASK)
    rel = "docs/TASKS/proposed/%s.md" % TASK
    sha, why = ts.commit_copy(str(world), {rel: (form["blob"], DRAFT + "\nchanged meanwhile\n")},
                              "task: %s edited by the owner" % TASK)
    assert sha and not why, why

    body, status = taskedit.apply({"project": "demo", "task": TASK, "blob": form["blob"],
                                   "acceptance": "an edit made on the stale form"})
    assert status == 409 and body["code"] == "stale", body
    assert "docs/TASKS" in body["error"], body
    assert "changed meanwhile" in body["error"], body
    assert body["error"] and "panel.taskedit" not in body["error"], "said in words from the catalogue"
    held = ts.store_read(str(world), rel)[1]
    assert held.endswith("changed meanwhile\n"), "the other owner's write is still there"
    assert "an edit made on the stale form" not in held
    assert (world / "docs" / "TASKS" / "proposed" / (TASK + ".md")).read_text(encoding="utf-8") == held


def test_a_form_that_carries_no_blob_is_expected_at_the_tip_and_still_writes(world):
    """The panel's own pages that post an edit without a blob (a rolled-back form, a scripted call): the tip is what
    it is expected at. 2026-11-29 the fallback named an unimported `NEW` and every such call died with a NameError."""
    form, _status = taskedit.read_form("demo", TASK)
    body, status = taskedit.apply({"project": "demo", "task": TASK, "blob": "",
                                   "acceptance": "an edit that carries no blob at all"})
    assert status == 200 and body["ok"], body
    held = ts.store_read(str(world), "docs/TASKS/proposed/%s.md" % TASK)[1]
    assert "an edit that carries no blob at all" in held, held
    assert ts.store_read(str(world), "docs/TASKS/proposed/%s.md" % TASK)[0] != form["blob"], "the store moved on"


def test_a_project_on_its_branch_carries_no_blob_and_commits_on_the_branch(tmp_path, monkeypatch):
    monkeypatch.delenv("RIG_TASKS_STORE_PROJECTS", raising=False)
    root = tmp_path / "projects" / "demo"
    root.mkdir(parents=True)
    (root / "docs" / "TASKS" / "proposed").mkdir(parents=True)
    (root / "src").mkdir(parents=True)
    (root / "src" / "widget.py").write_text("x = 0\n", encoding="utf-8", newline="\n")
    (root / "docs" / "TASKS" / "proposed" / (TASK + ".md")).write_text(DRAFT, encoding="utf-8", newline="\n")
    for args in (("init", "-q", "-b", "master"), ("config", "user.email", "t@example.com"), ("config", "user.name", "t")):
        _git(root, *args)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "the task file on the base")
    monkeypatch.setattr(taskedit._legacy_panel, "_BOUND",
                        {"PROJECTS_ROOT": str(tmp_path / "projects"), "known_projects": lambda: ["demo"], "_CACHE": {}})

    form, status = taskedit.read_form("demo", TASK)
    assert status == 200 and form["blob"] == "", "a project on its branch carries no blob"
    head = _git(root, "rev-parse", "HEAD")
    body, status = taskedit.apply({"project": "demo", "task": TASK, "acceptance": "tests/test_widget.py::test_twice",
                                   "evidence": ["src/widget.py:1"]})
    assert status == 200 and body["ok"], body
    assert _git(root, "rev-parse", "HEAD") != head, "the old path: a commit on the working branch"
    assert _git(root, "log", "-1", "--format=%an|%s") == "owner|task: %s edited by the owner" % TASK
    assert not ts.tip(str(root)), "and no store is made or written"

READY = {"check": "pytest tests/test_widget.py", "new_files": "tests/test_widget.py",
         "files": "tests/test_widget.py", "evidence": ["src/widget.py:1"]}      # what the readiness check asks of a task one room carries out alone


def _names(folder):
    return sorted(entry.name for entry in folder.iterdir())


def _file(world, **more):
    """The add-task door (`POST /api/dash/add-task`): a task the owner files, through the one readiness check."""
    data = {"project": "demo", "title": "Count the items twice more", "goal": "Make `count` count twice, and prove it.",
            "acceptance": "the widget counts every item twice", "severity": "minor", "strict": True}
    data.update(more)
    return taskwrite.add_task_write(data)


def test_a_new_task_of_a_cut_over_project_is_one_store_commit_and_the_base_does_not_move(world):
    """Design C1/W2, the add-task door in a cut-over project (2026-11-30, the owner's release blocker): the proposal is ONE
    commit on `refs/rig/tasks` and the canonical index is never touched. Measured before the fix: the door wrote the file and
    committed it in the base tree - the bookkeeping the project had just been cut over from, back in the branch it left."""
    root = str(world)
    head, dirt = _git(world, "rev-parse", "HEAD"), _git(world, "status", "--porcelain")
    before, log = ts.tip(root), ts.store_log(root)
    proposed = _names(world / "docs" / "TASKS" / "proposed")

    payload, status = _file(world, fields=READY)
    assert status == 200 and payload["ok"], payload
    rel = payload["path"]
    assert rel == "docs/TASKS/proposed/%s.md" % payload["id"], payload
    assert payload["id"].startswith("demo-8-"), payload                     # the project's own numbering, read off its files

    assert len(ts.store_log(root)) == len(log) + 1, ts.store_log(root)      # +1: one store commit, the proposal
    assert ts.tip(root) != before and rel in ts.paths(root, "", ts.tip(root)), "the new file is the store's own"
    assert _git(world, "rev-parse", "HEAD") == head, "the base branch did not move"
    assert _git(world, "status", "--porcelain") == dirt, "the index and the tree are as they were"
    assert set(_names(world / "docs" / "TASKS" / "proposed")) - set(proposed) == {payload["id"] + ".md"}, "+1 proposal"
    assert ts.store_read(root, rel)[1] == (world / rel).read_text(encoding="utf-8"), "the copy on disk is the store's"


def test_a_dry_run_of_a_new_task_in_a_cut_over_project_writes_nothing(world):
    root = str(world)
    before, log = ts.tip(root), ts.store_log(root)
    payload, status = _file(world, fields=READY, dry_run=True)
    assert status == 200 and payload["ok"] and payload["dry_run"] is True, payload
    assert not payload.get("commit"), "a dry run answers what would be written, and writes nothing"
    assert ts.tip(root) == before and ts.store_log(root) == log, "no store commit"
    assert not [name for name in _names(world / "docs" / "TASKS" / "proposed") if name.startswith("demo-8-")]


def test_a_not_ready_task_is_refused_and_nothing_is_written(world):
    root = str(world)
    before, log = ts.tip(root), ts.store_log(root)
    payload, status = _file(world)                     # no check, no evidence: the queue would refuse it, and `strict` says so
    assert payload["ok"] is False and payload["code"] == "not_ready", payload
    assert ts.tip(root) == before and ts.store_log(root) == log, "a refused add writes nothing"
    assert not [name for name in _names(world / "docs" / "TASKS" / "proposed") if name.startswith("demo-8-")]
